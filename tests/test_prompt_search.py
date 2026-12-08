from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest


REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = (
    REPO_ROOT
    / "skills/.local/share/skills/prompt-search/scripts/prompt_search.py"
)


class PromptSearchTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.claude_dir = self.root / "claude"
        self.codex_dir = self.root / "codex"
        self.pi_dir = self.root / "pi"
        self._build_fixtures()

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _run(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "--claude-dir",
                str(self.claude_dir),
                "--codex-dir",
                str(self.codex_dir),
                "--pi-dir",
                str(self.pi_dir),
                *args,
            ],
            capture_output=True,
            text=True,
            check=True,
        )

    def _build_fixtures(self) -> None:
        # --- Claude fixtures ---
        (self.claude_dir / "projects" / "-Users-dev-alpha").mkdir(parents=True)
        (self.claude_dir / "history.jsonl").write_text(
            json.dumps(
                {
                    "timestamp": 1796000000000,
                    "project": "/Users/dev/alpha",
                    "sessionId": "cccc1111-0000-0000-0000-000000000001",
                    "display": "Let's debug the zebra's cache",
                }
            )
            + "\n"
        )
        claude_session = (
            self.claude_dir
            / "projects"
            / "-Users-dev-alpha"
            / "cccc1111-0000-0000-0000-000000000001.jsonl"
        )
        claude_session.write_text(
            "\n".join(
                [
                    json.dumps(
                        {
                            "type": "user",
                            "entrypoint": "cli",
                            "cwd": "/Users/dev/alpha",
                            "timestamp": "2026-12-01T10:00:00.000Z",
                            "message": {
                                "role": "user",
                                "content": "Let's debug the zebra's cache",
                            },
                        }
                    ),
                    json.dumps(
                        {
                            "type": "assistant",
                            "entrypoint": "cli",
                            "cwd": "/Users/dev/alpha",
                            "timestamp": "2026-12-01T10:01:00.000Z",
                            "message": {
                                "role": "assistant",
                                "content": [
                                    {"type": "text", "text": "Found needle-alpha in cache."}
                                ],
                            },
                        }
                    ),
                    json.dumps(
                        {
                            "type": "ai-title",
                            "aiTitle": "Zebra cache debugging",
                        }
                    ),
                ]
            )
            + "\n"
        )
        # Automated Claude sdk-cli session (filtered out unless --all)
        claude_auto = (
            self.claude_dir
            / "projects"
            / "-Users-dev-alpha"
            / "cccc2222-0000-0000-0000-000000000002.jsonl"
        )
        claude_auto.write_text(
            json.dumps(
                {
                    "type": "user",
                    "entrypoint": "sdk-cli",
                    "cwd": "/Users/dev/alpha",
                    "timestamp": "2026-12-02T10:00:00.000Z",
                    "message": {
                        "role": "user",
                        "content": "Automated privacy check with needle-alpha",
                    },
                }
            )
            + "\n"
        )

        # --- Codex fixtures ---
        codex_sess_dir = self.codex_dir / "sessions" / "2026" / "12" / "03"
        codex_sess_dir.mkdir(parents=True)
        codex_rollout = (
            codex_sess_dir
            / "rollout-2026-12-03T09-00-00-dddd1111-0000-0000-0000-000000000001.jsonl"
        )
        codex_rollout.write_text(
            "\n".join(
                [
                    json.dumps(
                        {
                            "type": "session_meta",
                            "payload": {
                                "id": "dddd1111-0000-0000-0000-000000000001",
                                "cwd": "/Users/dev/beta",
                                "source": "cli",
                            },
                        }
                    ),
                    json.dumps(
                        {
                            "type": "response_item",
                            "timestamp": "2026-12-03T09:00:01.000Z",
                            "payload": {
                                "type": "message",
                                "role": "user",
                                "content": [
                                    {
                                        "type": "input_text",
                                        "text": "# AGENTS.md instructions for /Users/dev/beta",
                                    }
                                ],
                            },
                        }
                    ),
                    json.dumps(
                        {
                            "type": "response_item",
                            "timestamp": "2026-12-03T09:00:02.000Z",
                            "payload": {
                                "type": "message",
                                "role": "user",
                                "content": [
                                    {
                                        "type": "input_text",
                                        "text": "Check the zebra's queue in beta",
                                    }
                                ],
                            },
                        }
                    ),
                    json.dumps(
                        {
                            "type": "response_item",
                            "timestamp": "2026-12-03T09:00:05.000Z",
                            "payload": {
                                "type": "message",
                                "role": "assistant",
                                "content": [
                                    {
                                        "type": "output_text",
                                        "text": "Queue looks clean; needle-beta confirmed.",
                                    }
                                ],
                            },
                        }
                    ),
                ]
            )
            + "\n"
        )
        codex_exec_rollout = (
            codex_sess_dir
            / "rollout-2026-12-03T10-00-00-dddd2222-0000-0000-0000-000000000002.jsonl"
        )
        codex_exec_rollout.write_text(
            json.dumps(
                {
                    "type": "session_meta",
                    "payload": {
                        "id": "dddd2222-0000-0000-0000-000000000002",
                        "cwd": "/Users/dev/beta",
                        "source": "exec",
                    },
                }
            )
            + "\n"
            + json.dumps(
                {
                    "type": "response_item",
                    "timestamp": "2026-12-03T10:00:02.000Z",
                    "payload": {
                        "type": "message",
                        "role": "assistant",
                        "content": [{"type": "output_text", "text": "needle-alpha exec"}],
                    },
                }
            )
            + "\n"
        )
        (self.codex_dir / "history.jsonl").write_text(
            json.dumps(
                {
                    "session_id": "dddd1111-0000-0000-0000-000000000001",
                    "ts": 1796288402,
                    "text": "Check the zebra's queue in beta",
                }
            )
            + "\n"
        )
        conn = sqlite3.connect(self.codex_dir / "state_5.sqlite")
        conn.execute(
            """
            CREATE TABLE threads (
                id TEXT PRIMARY KEY,
                rollout_path TEXT NOT NULL,
                updated_at INTEGER NOT NULL,
                source TEXT NOT NULL,
                cwd TEXT NOT NULL,
                name TEXT,
                title TEXT NOT NULL,
                first_user_message TEXT NOT NULL
            )
            """
        )
        conn.execute(
            "INSERT INTO threads VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "dddd1111-0000-0000-0000-000000000001",
                str(codex_rollout),
                1796288405,
                "cli",
                "/Users/dev/beta",
                "beta-queue",
                "Check the zebra's queue in beta",
                "Check the zebra's queue in beta",
            ),
        )
        conn.execute(
            "INSERT INTO threads VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "dddd2222-0000-0000-0000-000000000002",
                str(codex_exec_rollout),
                1796292005,
                "exec",
                "/Users/dev/beta",
                None,
                "Exec job",
                "Exec job",
            ),
        )
        conn.commit()
        conn.close()

        # --- Pi fixtures ---
        pi_proj = self.pi_dir / "sessions" / "--Users-dev-gamma--"
        pi_proj.mkdir(parents=True)
        pi_session = (
            pi_proj
            / "2026-12-04T12-00-00-000Z_eeee1111-0000-0000-0000-000000000001.jsonl"
        )
        pi_session.write_text(
            "\n".join(
                [
                    json.dumps(
                        {
                            "type": "session",
                            "version": 3,
                            "id": "eeee1111-0000-0000-0000-000000000001",
                            "timestamp": "2026-12-04T12:00:00.000Z",
                            "cwd": "/Users/dev/gamma",
                        }
                    ),
                    json.dumps(
                        {
                            "type": "session_info",
                            "id": "11111111",
                            "parentId": None,
                            "timestamp": "2026-12-04T12:00:01.000Z",
                            "name": "gamma-debug",
                        }
                    ),
                    json.dumps(
                        {
                            "type": "message",
                            "id": "22222222",
                            "parentId": "11111111",
                            "timestamp": "2026-12-04T12:00:02.000Z",
                            "message": {
                                "role": "system",
                                "content": "",
                                "sections": {"skills": "system-only-token"},
                            },
                        }
                    ),
                    json.dumps(
                        {
                            "type": "message",
                            "id": "33333333",
                            "parentId": "22222222",
                            "timestamp": "2026-12-04T12:00:03.000Z",
                            "message": {
                                "role": "user",
                                "content": [
                                    {
                                        "type": "text",
                                        "text": "Investigate the zebra's pipeline in gamma",
                                    }
                                ],
                            },
                        }
                    ),
                    json.dumps(
                        {
                            "type": "message",
                            "id": "44444444",
                            "parentId": "33333333",
                            "timestamp": "2026-12-04T12:00:10.000Z",
                            "message": {
                                "role": "assistant",
                                "content": [
                                    {
                                        "type": "text",
                                        "text": "Found needle-gamma in pipeline.",
                                    }
                                ],
                            },
                        }
                    ),
                ]
            )
            + "\n"
        )
        # Pi background session (filtered out unless --all)
        pi_bg = (
            pi_proj
            / "2026-12-04T13-00-00-000Z_eeee2222-0000-0000-0000-000000000002.jsonl"
        )
        pi_bg.write_text(
            "\n".join(
                [
                    json.dumps(
                        {
                            "type": "session",
                            "version": 3,
                            "id": "eeee2222-0000-0000-0000-000000000002",
                            "timestamp": "2026-12-04T13:00:00.000Z",
                            "cwd": "/Users/dev/gamma",
                        }
                    ),
                    json.dumps(
                        {
                            "type": "session_info",
                            "id": "aaaaaaaa",
                            "parentId": None,
                            "timestamp": "2026-12-04T13:00:01.000Z",
                            "name": "background: pr-monitor",
                        }
                    ),
                    json.dumps(
                        {
                            "type": "message",
                            "id": "bbbbbbbb",
                            "parentId": "aaaaaaaa",
                            "timestamp": "2026-12-04T13:00:02.000Z",
                            "message": {
                                "role": "user",
                                "content": [
                                    {"type": "text", "text": "Monitor zebra's PR"}
                                ],
                            },
                        }
                    ),
                ]
            )
            + "\n"
        )

    def test_prompts_merges_all_three_tools_and_handles_quotes(self) -> None:
        out = self._run("prompts", "zebra's").stdout
        self.assertIn("[claude]", out)
        self.assertIn("[codex ]", out)
        self.assertIn("[pi    ]", out)
        self.assertIn("alpha", out)
        self.assertIn("beta", out)
        self.assertIn("gamma", out)
        self.assertIn("[gamma-debug]", out)
        self.assertNotIn("eeee2222", out)

        out_all = self._run("prompts", "zebra's", "--all").stdout
        self.assertIn("eeee2222", out_all)

    def test_recent_filters_automated_sessions_by_default(self) -> None:
        out = self._run("recent").stdout
        self.assertIn("cccc1111", out)
        self.assertIn("dddd1111", out)
        self.assertIn("eeee1111", out)
        self.assertNotIn("cccc2222", out)
        self.assertNotIn("dddd2222", out)
        self.assertNotIn("eeee2222", out)

        out_all = self._run("recent", "--all").stdout
        self.assertIn("cccc2222", out_all)
        self.assertIn("dddd2222", out_all)
        self.assertIn("eeee2222", out_all)

    def test_deep_skips_pi_system_prompt_only_matches_by_default(self) -> None:
        out = self._run("deep", "system-only-token").stdout
        self.assertNotIn("eeee1111", out)

        out_all = self._run("deep", "system-only-token", "--all").stdout
        self.assertIn("eeee1111", out_all)

    def test_deep_filters_automated_sessions_by_default(self) -> None:
        out = self._run("deep", "needle-alpha").stdout
        self.assertIn("cccc1111", out)
        self.assertNotIn("cccc2222", out)
        self.assertNotIn("dddd2222", out)

        out_all = self._run("deep", "needle-alpha", "--all").stdout
        self.assertIn("cccc2222", out_all)
        self.assertIn("dddd2222", out_all)

    def test_show_reads_pi_codex_and_claude_sessions(self) -> None:
        pi_out = self._run("show", "eeee1111").stdout
        self.assertIn("# [pi] eeee1111-0000-0000-0000-000000000001", pi_out)
        self.assertIn("Investigate the zebra's pipeline in gamma", pi_out)
        self.assertIn("Found needle-gamma in pipeline.", pi_out)

        codex_out = self._run("show", "dddd1111").stdout
        self.assertIn("# [codex] dddd1111-0000-0000-0000-000000000001", codex_out)
        self.assertNotIn("AGENTS.md instructions", codex_out)
        self.assertIn("Check the zebra's queue in beta", codex_out)
        self.assertIn("needle-beta confirmed", codex_out)

        claude_out = self._run("show", "cccc1111").stdout
        self.assertIn("# [claude] cccc1111-0000-0000-0000-000000000001", claude_out)
        self.assertIn("Found needle-alpha in cache.", claude_out)


if __name__ == "__main__":
    unittest.main()
