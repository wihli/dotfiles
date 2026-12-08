#!/usr/bin/env python3
"""Search and inspect conversation history across Claude Code, Codex CLI, and Pi."""

from __future__ import annotations

import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
from typing import Iterable

ALL_TOOLS = ("claude", "codex", "pi")
CODEX_INTERACTIVE_SOURCES = {"cli", "vscode"}
CODEX_INJECTED_USER_PREFIXES = (
    "# AGENTS.md instructions for ",
    "<environment_context>",
    "<permissions instructions>",
    "<collaboration_mode>",
    "<turn_aborted>",
)


def _expand(path: str | Path) -> Path:
    return Path(os.path.expanduser(str(path)))


def _claude_dir(override: str | None = None) -> Path:
    return _expand(override or os.environ.get("CLAUDE_DIR", "~/.claude"))


def _codex_dir(override: str | None = None) -> Path:
    return _expand(override or os.environ.get("CODEX_DIR", "~/.codex"))


def _pi_dir(override: str | None = None) -> Path:
    return _expand(override or os.environ.get("PI_AGENT_DIR", "~/.pi/agent"))


def _parse_iso(ts: str | None) -> float:
    if not ts:
        return 0.0
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def _fmt_ts(ts: float) -> str:
    if not ts:
        return "---- -- -- --:--"
    try:
        return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M")
    except (OSError, OverflowError, ValueError):
        return "---- -- -- --:--"


def _clean(text: str, limit: int | None = None) -> str:
    collapsed = " ".join(str(text).split())
    if limit is not None and len(collapsed) > limit:
        return collapsed[: max(0, limit - 1)] + "…"
    return collapsed


def _extract_text(content: object) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict):
                btype = block.get("type")
                if btype in ("text", "input_text", "output_text"):
                    text = block.get("text")
                    if isinstance(text, str):
                        parts.append(text)
        return "\n".join(p for p in parts if p)
    return ""


def _project_label(cwd: str) -> str:
    if not cwd:
        return ""
    stripped = cwd.rstrip("/")
    return stripped.rsplit("/", 1)[-1] if "/" in stripped else stripped


def _parse_tools(raw: str | None) -> tuple[str, ...]:
    if not raw or raw == "all":
        return ALL_TOOLS
    tools = tuple(t.strip().lower() for t in raw.split(",") if t.strip())
    invalid = [t for t in tools if t not in ALL_TOOLS]
    if invalid:
        raise SystemExit(
            f"Unknown tool(s): {', '.join(invalid)}. Expected subset of {', '.join(ALL_TOOLS)}."
        )
    return tools


def _load_codex_cwd_map(codex_dir: Path) -> dict[str, tuple[str, str]]:
    """Return {thread_id: (cwd, name_or_title)} from Codex state_5.sqlite."""
    db = codex_dir / "state_5.sqlite"
    if not db.is_file():
        return {}
    mapping: dict[str, tuple[str, str]] = {}
    try:
        conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        try:
            for tid, cwd, name, title in conn.execute(
                "SELECT id, cwd, COALESCE(name, ''), COALESCE(title, '') FROM threads"
            ):
                mapping[tid] = (cwd or "", name or title or "")
        finally:
            conn.close()
    except sqlite3.Error:
        return {}
    return mapping


def _is_codex_injected_user(text: str) -> bool:
    stripped = text.lstrip()
    return any(stripped.startswith(prefix) for prefix in CODEX_INJECTED_USER_PREFIXES)


def _iter_pi_session_files(pi_dir: Path) -> list[Path]:
    sessions_root = pi_dir / "sessions"
    if not sessions_root.is_dir():
        return []
    return sorted(
        sessions_root.glob("*/*.jsonl"),
        key=lambda p: p.stat().st_mtime if p.exists() else 0.0,
        reverse=True,
    )


def _iter_claude_session_files(claude_dir: Path, include_subagents: bool = False) -> list[Path]:
    projects_root = claude_dir / "projects"
    if not projects_root.is_dir():
        return []
    if include_subagents:
        files = list(projects_root.rglob("*.jsonl"))
    else:
        files = list(projects_root.glob("*/*.jsonl"))
    return sorted(
        files,
        key=lambda p: p.stat().st_mtime if p.exists() else 0.0,
        reverse=True,
    )


def _pi_prompt_rows(
    pi_dir: Path,
    term_lower: str,
    include_all: bool,
) -> list[tuple[float, str, str, str, str, str]]:
    rows: list[tuple[float, str, str, str, str, str]] = []
    for path in _iter_pi_session_files(pi_dir):
        sid = ""
        cwd = ""
        name = ""
        matches: list[tuple[float, str]] = []
        try:
            with path.open(errors="replace") as fh:
                for line in fh:
                    if not sid and ('"type":"session"' in line or '"type": "session"' in line):
                        try:
                            d = json.loads(line)
                        except json.JSONDecodeError:
                            continue
                        if d.get("type") == "session":
                            sid = d.get("id", "")
                            cwd = d.get("cwd", "")
                        continue
                    if '"session_info"' in line:
                        try:
                            d = json.loads(line)
                        except json.JSONDecodeError:
                            continue
                        if d.get("type") == "session_info" and d.get("name"):
                            name = str(d["name"])
                        continue
                    if '"role":"user"' not in line and '"role": "user"' not in line:
                        continue
                    if term_lower and term_lower not in line.lower():
                        continue
                    try:
                        d = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if d.get("type") != "message":
                        continue
                    msg = d.get("message")
                    if not isinstance(msg, dict) or msg.get("role") != "user":
                        continue
                    text = _extract_text(msg.get("content", ""))
                    if term_lower and term_lower not in text.lower():
                        continue
                    ts = _parse_iso(d.get("timestamp"))
                    if not ts and isinstance(msg.get("timestamp"), (int, float)):
                        ts = float(msg["timestamp"]) / 1000.0
                    matches.append((ts, text))
        except OSError:
            continue
        if not include_all and name.startswith("background:"):
            continue
        proj = _project_label(cwd)
        short_sid = (sid or path.stem)[:8]
        for ts, text in matches:
            rows.append((ts, "pi", short_sid, proj, name, _clean(text, 110)))
    return rows


def cmd_prompts(args: argparse.Namespace) -> int:
    tools = _parse_tools(args.tool)
    term_lower = args.query.lower()
    claude_dir = _claude_dir(args.claude_dir)
    codex_dir = _codex_dir(args.codex_dir)
    pi_dir = _pi_dir(args.pi_dir)
    rows: list[tuple[float, str, str, str, str, str]] = []

    if "claude" in tools:
        hist = claude_dir / "history.jsonl"
        if hist.is_file():
            with hist.open(errors="replace") as fh:
                for line in fh:
                    if term_lower and term_lower not in line.lower():
                        continue
                    try:
                        d = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    disp = str(d.get("display", ""))
                    if term_lower and term_lower not in disp.lower():
                        continue
                    ts = float(d.get("timestamp", 0) or 0) / 1000.0
                    sid = str(d.get("sessionId", ""))[:8]
                    proj = _project_label(str(d.get("project", "")))
                    rows.append((ts, "claude", sid, proj, "", _clean(disp, 110)))

    if "codex" in tools:
        hist = codex_dir / "history.jsonl"
        cwd_map = _load_codex_cwd_map(codex_dir)
        if hist.is_file():
            with hist.open(errors="replace") as fh:
                for line in fh:
                    if term_lower and term_lower not in line.lower():
                        continue
                    try:
                        d = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    text = str(d.get("text", ""))
                    if term_lower and term_lower not in text.lower():
                        continue
                    ts = float(d.get("ts", 0) or 0)
                    full_sid = str(d.get("session_id", ""))
                    cwd, _ = cwd_map.get(full_sid, ("", ""))
                    rows.append(
                        (ts, "codex", full_sid[:8], _project_label(cwd), "", _clean(text, 110))
                    )

    if "pi" in tools:
        rows.extend(_pi_prompt_rows(pi_dir, term_lower, include_all=args.all))

    rows.sort(key=lambda r: r[0])
    selected = rows[-args.limit :] if args.limit > 0 else rows
    if not selected:
        print(f"No user prompts matched {args.query!r} across {', '.join(tools)}.")
        return 0

    for ts, tool, sid, proj, name, disp in selected:
        label = f"[{name}] {disp}" if name else disp
        print(f"{_fmt_ts(ts)} | [{tool:6}] | {sid:8} | {proj[:20]:20} | {label}")
    return 0


def _read_claude_session_summary(
    path: Path,
    include_all: bool,
) -> tuple[float, str, str, int, str, str, str] | None:
    sid = path.stem
    cwd = ""
    first_user = ""
    title = ""
    entrypoint = ""
    msg_count = 0
    last_ts = 0.0
    try:
        with path.open(errors="replace") as fh:
            for line in fh:
                try:
                    d = json.loads(line)
                except json.JSONDecodeError:
                    continue
                etype = d.get("type")
                if not entrypoint and d.get("entrypoint"):
                    entrypoint = str(d["entrypoint"])
                if not cwd and d.get("cwd"):
                    cwd = str(d["cwd"])
                if etype == "custom-title" and d.get("customTitle"):
                    title = str(d["customTitle"])
                elif etype == "ai-title" and d.get("aiTitle") and not title:
                    title = str(d["aiTitle"])
                elif etype in ("user", "assistant"):
                    msg_count += 1
                    ts = _parse_iso(d.get("timestamp"))
                    if ts > last_ts:
                        last_ts = ts
                    if etype == "user" and not first_user:
                        text = _extract_text(d.get("message", {}).get("content", ""))
                        if text.strip():
                            first_user = _clean(text, 80)
    except OSError:
        return None
    if msg_count == 0:
        return None
    if not include_all and entrypoint == "sdk-cli":
        return None
    if not last_ts:
        last_ts = path.stat().st_mtime
    return (last_ts, "claude", sid[:8], msg_count, cwd, title, first_user)


def _read_pi_session_summary(
    path: Path,
    include_all: bool,
) -> tuple[float, str, str, int, str, str, str] | None:
    sid = ""
    cwd = ""
    name = ""
    first_user = ""
    msg_count = 0
    last_ts = 0.0
    try:
        with path.open(errors="replace") as fh:
            for line in fh:
                try:
                    d = json.loads(line)
                except json.JSONDecodeError:
                    continue
                etype = d.get("type")
                if etype == "session":
                    sid = str(d.get("id", ""))
                    cwd = str(d.get("cwd", ""))
                    ts = _parse_iso(d.get("timestamp"))
                    if ts > last_ts:
                        last_ts = ts
                elif etype == "session_info" and d.get("name"):
                    name = str(d["name"])
                elif etype == "message":
                    msg = d.get("message")
                    if not isinstance(msg, dict):
                        continue
                    role = msg.get("role")
                    if role in ("user", "assistant"):
                        msg_count += 1
                        ts = _parse_iso(d.get("timestamp"))
                        if ts > last_ts:
                            last_ts = ts
                    if role == "user" and not first_user:
                        text = _extract_text(msg.get("content", ""))
                        if text.strip():
                            first_user = _clean(text, 80)
    except OSError:
        return None
    if msg_count == 0:
        return None
    if not include_all and name.startswith("background:"):
        return None
    if not last_ts:
        last_ts = path.stat().st_mtime
    return (last_ts, "pi", (sid or path.stem)[:8], msg_count, cwd, name, first_user)


def cmd_recent(args: argparse.Namespace) -> int:
    tools = _parse_tools(args.tool)
    claude_dir = _claude_dir(args.claude_dir)
    codex_dir = _codex_dir(args.codex_dir)
    pi_dir = _pi_dir(args.pi_dir)
    scan_cap = max(args.limit * 4, 60)
    rows: list[tuple[float, str, str, int, str, str, str]] = []

    if "claude" in tools:
        checked = 0
        for path in _iter_claude_session_files(claude_dir):
            summary = _read_claude_session_summary(path, include_all=args.all)
            if summary is not None:
                rows.append(summary)
                checked += 1
                if checked >= scan_cap:
                    break

    if "codex" in tools:
        db = codex_dir / "state_5.sqlite"
        if db.is_file():
            try:
                conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
                try:
                    where = "" if args.all else "WHERE source IN ('cli', 'vscode')"
                    query = f"""
                        SELECT id, updated_at, cwd, COALESCE(name, ''),
                               COALESCE(title, ''), COALESCE(first_user_message, '')
                        FROM threads
                        {where}
                        ORDER BY updated_at DESC
                        LIMIT ?
                    """
                    for tid, updated, cwd, name, title, first in conn.execute(
                        query, (scan_cap,)
                    ):
                        label = name or (title if title != first else "")
                        rows.append(
                            (
                                float(updated or 0),
                                "codex",
                                str(tid)[:8],
                                0,
                                str(cwd or ""),
                                _clean(label, 30),
                                _clean(first or title or "", 80),
                            )
                        )
                finally:
                    conn.close()
            except sqlite3.Error as exc:
                print(f"Warning: failed reading {db}: {exc}", file=sys.stderr)

    if "pi" in tools:
        checked = 0
        for path in _iter_pi_session_files(pi_dir):
            summary = _read_pi_session_summary(path, include_all=args.all)
            if summary is not None:
                rows.append(summary)
                checked += 1
                if checked >= scan_cap:
                    break

    rows.sort(key=lambda r: r[0], reverse=True)
    selected = rows[: args.limit]
    if not selected:
        print(f"No sessions found across {', '.join(tools)}.")
        return 0

    for ts, tool, sid, msgs, cwd, name, first in selected:
        proj = _project_label(cwd)
        msg_col = f"{msgs:4}m" if msgs else "  n/a"
        desc = f"[{name}] {first}" if name else first
        print(f"{_fmt_ts(ts)} | [{tool:6}] | {sid:8} | {msg_col} | {proj[:20]:20} | {desc[:80]}")
    return 0


def _rg_matching_files(
    term: str,
    root: Path,
    case_sensitive: bool = False,
    regex: bool = False,
) -> list[Path]:
    if not root.is_dir():
        return []
    cmd = ["rg", "-l", "--no-messages", "-g", "*.jsonl"]
    if not regex:
        cmd.append("-F")
    if not case_sensitive:
        cmd.append("-i")
    cmd.extend([term, str(root)])
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    except FileNotFoundError:
        return _python_matching_files(term, root, case_sensitive=case_sensitive, regex=regex)
    paths = [Path(p) for p in proc.stdout.splitlines() if p.strip()]
    paths.sort(key=lambda p: p.stat().st_mtime if p.exists() else 0.0, reverse=True)
    return paths


def _python_matching_files(
    term: str,
    root: Path,
    case_sensitive: bool = False,
    regex: bool = False,
) -> list[Path]:
    flags = 0 if case_sensitive else re.IGNORECASE
    pattern = re.compile(term if regex else re.escape(term), flags)
    matched: list[Path] = []
    for path in root.rglob("*.jsonl"):
        try:
            text = path.read_text(errors="replace")
        except OSError:
            continue
        if pattern.search(text):
            matched.append(path)
    matched.sort(key=lambda p: p.stat().st_mtime if p.exists() else 0.0, reverse=True)
    return matched


def _pi_header_meta(path: Path) -> tuple[str, str, str]:
    sid = ""
    cwd = ""
    name = ""
    try:
        with path.open(errors="replace") as fh:
            for i, line in enumerate(fh):
                if i == 0:
                    try:
                        d = json.loads(line)
                        if d.get("type") == "session":
                            sid = str(d.get("id", ""))
                            cwd = str(d.get("cwd", ""))
                    except json.JSONDecodeError:
                        pass
                elif '"session_info"' in line:
                    try:
                        d = json.loads(line)
                        if d.get("type") == "session_info" and d.get("name"):
                            name = str(d["name"])
                    except json.JSONDecodeError:
                        pass
    except OSError:
        pass
    return sid or path.stem, cwd, name


def _claude_file_meta(path: Path) -> tuple[str, str, str]:
    sid = path.stem
    cwd = ""
    entrypoint = ""
    try:
        with path.open(errors="replace") as fh:
            for i, line in enumerate(fh):
                if i > 40:
                    break
                if '"cwd"' not in line and '"entrypoint"' not in line:
                    continue
                try:
                    d = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not cwd and d.get("cwd"):
                    cwd = str(d["cwd"])
                if not entrypoint and d.get("entrypoint"):
                    entrypoint = str(d["entrypoint"])
                if cwd and entrypoint:
                    break
    except OSError:
        pass
    return sid, cwd, entrypoint


def _codex_rollout_meta(path: Path) -> tuple[str, str, str]:
    sid = ""
    cwd = ""
    source = ""
    try:
        with path.open(errors="replace") as fh:
            first = fh.readline()
            if first:
                d = json.loads(first)
                if d.get("type") == "session_meta":
                    pl = d.get("payload", {})
                    sid = str(pl.get("id") or pl.get("session_id") or "")
                    cwd = str(pl.get("cwd") or "")
                    raw_src = pl.get("source")
                    source = raw_src if isinstance(raw_src, str) else json.dumps(raw_src or "")
    except (OSError, json.JSONDecodeError):
        pass
    if not sid:
        m = re.search(r"([0-9a-f]{8}-[0-9a-f-]{27})\.jsonl$", path.name)
        sid = m.group(1) if m else path.stem
    return sid, cwd, source


def _pi_has_non_system_match(
    path: Path,
    term: str,
    case_sensitive: bool = False,
    regex: bool = False,
) -> bool:
    """Return True if a Pi transcript matches outside system prompt messages."""
    flags = 0 if case_sensitive else re.IGNORECASE
    pattern = re.compile(term if regex else re.escape(term), flags)
    try:
        with path.open(errors="replace") as fh:
            for line in fh:
                if not pattern.search(line):
                    continue
                try:
                    d = json.loads(line)
                except json.JSONDecodeError:
                    return True
                if d.get("type") == "message":
                    msg = d.get("message")
                    if isinstance(msg, dict) and msg.get("role") == "system":
                        continue
                if d.get("type") == "compaction":
                    # Check compaction summary/details without matching its embedded systemMessage
                    copy = {k: v for k, v in d.items() if k != "systemMessage"}
                    if not pattern.search(json.dumps(copy)):
                        continue
                return True
    except OSError:
        return False
    return False


def cmd_deep(args: argparse.Namespace) -> int:
    tools = _parse_tools(args.tool)
    claude_dir = _claude_dir(args.claude_dir)
    codex_dir = _codex_dir(args.codex_dir)
    pi_dir = _pi_dir(args.pi_dir)
    hits: list[tuple[float, str, str, str, str, Path]] = []

    if "claude" in tools:
        paths = _rg_matching_files(
            args.query,
            claude_dir / "projects",
            case_sensitive=args.case_sensitive,
            regex=args.regex,
        )
        if not args.all:
            paths = [p for p in paths if p.parent.name != "subagents"]
        added = 0
        for path in paths:
            sid, cwd, entrypoint = _claude_file_meta(path)
            if not args.all and entrypoint == "sdk-cli":
                continue
            mtime = path.stat().st_mtime if path.exists() else 0.0
            hits.append((mtime, "claude", sid[:8], _project_label(cwd), "", path))
            added += 1
            if added >= args.limit * 2:
                break

    if "codex" in tools:
        paths = _rg_matching_files(
            args.query,
            codex_dir / "sessions",
            case_sensitive=args.case_sensitive,
            regex=args.regex,
        )
        added = 0
        for path in paths:
            sid, cwd, source = _codex_rollout_meta(path)
            if not args.all and source and source not in CODEX_INTERACTIVE_SOURCES:
                continue
            mtime = path.stat().st_mtime if path.exists() else 0.0
            hits.append((mtime, "codex", sid[:8], _project_label(cwd), "", path))
            added += 1
            if added >= args.limit * 2:
                break

    if "pi" in tools:
        paths = _rg_matching_files(
            args.query,
            pi_dir / "sessions",
            case_sensitive=args.case_sensitive,
            regex=args.regex,
        )
        added = 0
        for path in paths:
            sid, cwd, name = _pi_header_meta(path)
            if not args.all and name.startswith("background:"):
                continue
            if not args.all and not _pi_has_non_system_match(
                path,
                args.query,
                case_sensitive=args.case_sensitive,
                regex=args.regex,
            ):
                continue
            mtime = path.stat().st_mtime if path.exists() else 0.0
            hits.append((mtime, "pi", sid[:8], _project_label(cwd), name, path))
            added += 1
            if added >= args.limit * 2:
                break

    hits.sort(key=lambda h: h[0], reverse=True)
    selected = hits[: args.limit]
    if not selected:
        print(f"No transcripts matched {args.query!r} across {', '.join(tools)}.")
        return 0

    for mtime, tool, sid, proj, name, path in selected:
        extra = f"[{name}] {path}" if name else str(path)
        print(f"{_fmt_ts(mtime)} | [{tool:6}] | {sid:8} | {proj[:20]:20} | {extra}")
    return 0


def _locate_session(
    prefix: str,
    tools: Iterable[str],
    claude_dir: Path,
    codex_dir: Path,
    pi_dir: Path,
) -> tuple[str, str, Path] | None:
    candidate = _expand(prefix)
    if candidate.is_file():
        s = str(candidate)
        if str(pi_dir) in s:
            sid, _, _ = _pi_header_meta(candidate)
            return ("pi", sid, candidate)
        if str(codex_dir) in s:
            sid, _, _ = _codex_rollout_meta(candidate)
            return ("codex", sid, candidate)
        return ("claude", candidate.stem, candidate)

    prefix_lower = prefix.lower()
    matches: list[tuple[float, str, str, Path]] = []

    if "pi" in tools:
        for path in _iter_pi_session_files(pi_dir):
            if prefix_lower in path.name.lower():
                sid, _, _ = _pi_header_meta(path)
                if sid.lower().startswith(prefix_lower) or prefix_lower in path.name.lower():
                    matches.append((path.stat().st_mtime, "pi", sid, path))

    if "claude" in tools:
        for path in _iter_claude_session_files(claude_dir, include_subagents=True):
            if path.stem.lower().startswith(prefix_lower):
                matches.append((path.stat().st_mtime, "claude", path.stem, path))

    if "codex" in tools:
        db = codex_dir / "state_5.sqlite"
        if db.is_file():
            try:
                conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
                try:
                    for tid, rpath, upd in conn.execute(
                        "SELECT id, rollout_path, updated_at FROM threads WHERE id LIKE ? ORDER BY updated_at DESC LIMIT 5",
                        (f"{prefix}%",),
                    ):
                        if rpath and Path(rpath).is_file():
                            matches.append((float(upd or 0), "codex", tid, Path(rpath)))
                finally:
                    conn.close()
            except sqlite3.Error:
                pass

    if not matches:
        return None
    matches.sort(key=lambda m: m[0], reverse=True)
    _, tool, sid, path = matches[0]
    return (tool, sid, path)


def _extract_session_messages(tool: str, path: Path) -> list[tuple[str, str, str]]:
    """Return list of (timestamp_str, role, text) for user and assistant turns."""
    out: list[tuple[str, str, str]] = []
    with path.open(errors="replace") as fh:
        for line in fh:
            try:
                d = json.loads(line)
            except json.JSONDecodeError:
                continue
            if tool == "claude":
                etype = d.get("type")
                if etype not in ("user", "assistant"):
                    continue
                text = _extract_text(d.get("message", {}).get("content", ""))
                if not text.strip():
                    continue
                out.append((_fmt_ts(_parse_iso(d.get("timestamp"))), etype, text.strip()))
            elif tool == "pi":
                if d.get("type") != "message":
                    continue
                msg = d.get("message")
                if not isinstance(msg, dict):
                    continue
                role = msg.get("role")
                if role not in ("user", "assistant"):
                    continue
                text = _extract_text(msg.get("content", ""))
                if not text.strip():
                    continue
                out.append((_fmt_ts(_parse_iso(d.get("timestamp"))), role, text.strip()))
            elif tool == "codex":
                if d.get("type") != "response_item":
                    continue
                pl = d.get("payload")
                if not isinstance(pl, dict) or pl.get("type") != "message":
                    continue
                role = pl.get("role")
                if role not in ("user", "assistant"):
                    continue
                text = _extract_text(pl.get("content", ""))
                if not text.strip():
                    continue
                if role == "user" and _is_codex_injected_user(text):
                    continue
                out.append((_fmt_ts(_parse_iso(d.get("timestamp"))), role, text.strip()))
    return out


def cmd_show(args: argparse.Namespace) -> int:
    tools = _parse_tools(args.tool)
    found = _locate_session(
        args.session,
        tools,
        _claude_dir(args.claude_dir),
        _codex_dir(args.codex_dir),
        _pi_dir(args.pi_dir),
    )
    if found is None:
        print(f"Session not found: {args.session}", file=sys.stderr)
        return 1
    tool, sid, path = found
    messages = _extract_session_messages(tool, path)
    if args.roles == "user":
        messages = [m for m in messages if m[1] == "user"]
    elif args.roles == "assistant":
        messages = [m for m in messages if m[1] == "assistant"]

    print(f"# [{tool}] {sid}")
    print(f"# file: {path}")
    print(f"# messages: {len(messages)}")
    if not messages:
        return 0
    shown = messages[-args.tail :] if args.tail > 0 else messages
    for ts, role, text in shown:
        snippet = text if args.max_chars <= 0 else text[: args.max_chars]
        if args.max_chars > 0 and len(text) > args.max_chars:
            snippet += "…"
        print(f"\n[{ts}] {role.upper()}:\n{snippet}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="prompt_search.py",
        description="Search and inspect Claude Code, Codex CLI, and Pi conversation history.",
    )
    parser.add_argument("--claude-dir", default=None, help="Override ~/.claude")
    parser.add_argument("--codex-dir", default=None, help="Override ~/.codex")
    parser.add_argument("--pi-dir", default=None, help="Override ~/.pi/agent")

    sub = parser.add_subparsers(dest="command", required=True)

    p_prompts = sub.add_parser("prompts", help="Search user prompts across tools")
    p_prompts.add_argument("query", help="Case-insensitive substring to search for")
    p_prompts.add_argument("--tool", default="all", help="Comma list: claude,codex,pi, or all")
    p_prompts.add_argument("--limit", type=int, default=25, help="Max results (default: 25)")
    p_prompts.add_argument(
        "--all",
        action="store_true",
        help="Include Pi background agent sessions",
    )
    p_prompts.set_defaults(func=cmd_prompts)

    p_recent = sub.add_parser("recent", help="List recent sessions across tools")
    p_recent.add_argument("--tool", default="all", help="Comma list: claude,codex,pi, or all")
    p_recent.add_argument("--limit", type=int, default=20, help="Max sessions (default: 20)")
    p_recent.add_argument(
        "--all",
        action="store_true",
        help="Include automated/background sessions (Claude sdk-cli, Codex exec/subagent, Pi background:)",
    )
    p_recent.set_defaults(func=cmd_recent)

    p_deep = sub.add_parser("deep", help="Full-transcript search (assistant replies, code, tool output)")
    p_deep.add_argument("query", help="Literal search string (or regex with --regex)")
    p_deep.add_argument("--tool", default="all", help="Comma list: claude,codex,pi, or all")
    p_deep.add_argument("--limit", type=int, default=20, help="Max matching files (default: 20)")
    p_deep.add_argument("--case-sensitive", action="store_true", help="Case-sensitive match")
    p_deep.add_argument("--regex", action="store_true", help="Interpret query as a regex")
    p_deep.add_argument(
        "--all",
        action="store_true",
        help="Include Claude subagent files and Pi background sessions",
    )
    p_deep.set_defaults(func=cmd_deep)

    p_show = sub.add_parser("show", help="Print conversation messages for a session ID prefix or path")
    p_show.add_argument("session", help="Session ID prefix (e.g. 01a2569f) or JSONL path")
    p_show.add_argument("--tool", default="all", help="Restrict lookup to claude,codex,pi")
    p_show.add_argument(
        "--roles",
        choices=("both", "user", "assistant"),
        default="both",
        help="Which roles to display (default: both)",
    )
    p_show.add_argument("--tail", type=int, default=20, help="Show last N messages (0 for all, default: 20)")
    p_show.add_argument("--max-chars", type=int, default=600, help="Truncate each message to N chars (0 for full)")
    p_show.set_defaults(func=cmd_show)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
