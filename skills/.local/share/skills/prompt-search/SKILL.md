---
name: prompt-search
description: Search prior Claude Code, Codex CLI, and Pi prompts and sessions. Use for finding an old conversation or where a topic was discussed before.
---

# Prompt Search Skill

Search and inspect local conversation history across **Claude Code**, **Codex CLI**, and **Pi**: `$ARGUMENTS`

Use the bundled script `scripts/prompt_search.py` (resolved relative to this skill's directory, e.g. `~/.local/share/skills/prompt-search/scripts/prompt_search.py`) instead of hand-writing shell/Python snippets. Results are merged chronologically, tagged with `[claude]`, `[codex ]`, or `[pi    ]`, and filtered to interactive sessions by default (`--all` includes automated/background runs).

## Quick Commands

```bash
SCRIPT=~/.local/share/skills/prompt-search/scripts/prompt_search.py

# 1. Search user prompts across Claude, Codex, and Pi
python3 "$SCRIPT" prompts "$ARGUMENTS"

# 2. List recent interactive sessions (pass --all to include sdk-cli/exec/background runs)
python3 "$SCRIPT" recent --limit 20

# 3. Full-transcript search (assistant replies, code, tool output; skips Pi system prompts by default)
python3 "$SCRIPT" deep "$ARGUMENTS"

# 4. Read messages from a matching session (by ID prefix or JSONL file path)
python3 "$SCRIPT" show SESSION_ID_PREFIX --tail 20
```

Useful flags on `prompts`, `recent`, `deep`, and `show`:
- `--tool claude,codex,pi` (default: `all`) — narrow to one or more tools
- `--limit N` — cap rows returned
- `--all` — include automated/background sessions (Claude `sdk-cli` / subagents, Codex `exec` / subagents, Pi `background:` sessions, and Pi system-prompt matches in `deep`)
- `deep` also accepts `--regex` and `--case-sensitive`
- `show` accepts `--roles user|assistant|both`, `--tail N` (`0` for full session), and `--max-chars N` (`0` for untruncated)

## Storage Layouts (Reference)

- **Claude Code** (`~/.claude/`):
  - `history.jsonl` — flat user-prompt log: `{timestamp(ms), project, sessionId, display}`
  - `projects/<slug>/<session-uuid>.jsonl` — full transcripts; `user`/`assistant` events carry `{sessionId, timestamp(ISO), cwd, entrypoint, message:{role,content}}`, and `custom-title`/`ai-title` carry session titles. Subagent logs live under `projects/<slug>/<session-uuid>/subagents/`. Top-level `__store.db` / `store.db` are empty stubs.
- **Codex CLI** (`~/.codex/`):
  - `history.jsonl` — flat user-prompt log: `{session_id, ts(sec), text}`
  - `state_5.sqlite` — `threads(id, created_at, updated_at, cwd, source, name, title, first_user_message, rollout_path, ...)` (`source IN ('cli','vscode')` are interactive; `exec` and JSON `subagent` rows are automated)
  - `sessions/YYYY/MM/DD/rollout-*.jsonl` — full transcripts (`session_meta` header + `response_item` messages)
- **Pi** (`~/.pi/agent/`):
  - `sessions/--<encoded-cwd>--/<timestamp>_<session-id>.jsonl` — tree-structured v3 JSONL (no separate `history.jsonl`). Line 1 is `{"type":"session","id","timestamp","cwd"}`; display names live in `{"type":"session_info","name"}`; conversation turns are `{"type":"message","timestamp","message":{"role":"user"|"assistant"|"toolResult"|"system", "content":...}}`.

## Resume a Session

```bash
# Claude Code
claude --resume                       # interactive picker
claude --resume SESSION_ID            # specific session
claude --resume SESSION_ID --fork-session

# Codex CLI
codex resume                          # interactive picker (--all ignores cwd filter)
codex resume SESSION_ID               # specific session or name
codex resume --last

# Pi
pi --resume                           # interactive picker
pi --continue                         # most recent session in current directory
pi --session SESSION_ID_OR_PATH       # open by full/partial ID or JSONL path
pi --fork SESSION_ID_OR_PATH          # fork into current directory
```
