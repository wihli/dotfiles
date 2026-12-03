#!/usr/bin/env python3
"""Unit tests for agent-spin-guard (Claude/Codex hook) and Pi spin-guard.ts extension."""

from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "bin/.local/bin/agent-spin-guard"
PI_EXT = REPO_ROOT / "pi/.pi/agent/extensions/spin-guard.ts"

loader = importlib.machinery.SourceFileLoader("agent_spin_guard", str(SCRIPT))
spec = importlib.util.spec_from_loader(loader.name, loader)
spin_guard = importlib.util.module_from_spec(spec)
loader.exec_module(spin_guard)


class AgentSpinGuardTests(unittest.TestCase):
    def test_warns_at_threshold_resets_on_success_and_repeats(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sdir = Path(tmp)
            env = {"AGENT_SPIN_GUARD_THRESHOLD": "6", "AGENT_SPIN_GUARD_REPEAT": "4"}
            sid = "sess-1"

            # 5 consecutive failures -> silent
            for i in range(5):
                out = spin_guard.process_hook(
                    {"session_id": sid, "tool_name": "Bash", "tool_response": {"exit_code": 1}},
                    agent="claude",
                    explicit_event="PostToolUseFailure",
                    directory=sdir,
                    environ=env,
                )
                self.assertIsNone(out, f"unexpected warning at failure {i + 1}")

            # 6th failure -> warning fires
            out6 = spin_guard.process_hook(
                {"session_id": sid, "tool_name": "Bash", "tool_response": {"exit_code": 2}},
                agent="claude",
                explicit_event="PostToolUseFailure",
                directory=sdir,
                environ=env,
            )
            self.assertIsNotNone(out6)
            ctx = out6["hookSpecificOutput"]["additionalContext"]
            self.assertIn("6 consecutive failing tool calls", ctx)
            self.assertEqual(out6["hookSpecificOutput"]["hookEventName"], "PostToolUseFailure")

            # 7th, 8th, 9th -> silent; 10th -> repeats
            for _ in range(3):
                self.assertIsNone(
                    spin_guard.process_hook(
                        {"session_id": sid, "tool_name": "Edit", "is_error": True},
                        agent="claude",
                        explicit_event="PostToolUse",
                        directory=sdir,
                        environ=env,
                    )
                )
            out10 = spin_guard.process_hook(
                {"session_id": sid, "tool_name": "Edit", "is_error": True},
                agent="claude",
                explicit_event="PostToolUse",
                directory=sdir,
                environ=env,
            )
            self.assertIsNotNone(out10)
            self.assertIn("10 consecutive failing tool calls", out10["hookSpecificOutput"]["additionalContext"])

            # A single success resets the streak
            self.assertIsNone(
                spin_guard.process_hook(
                    {"session_id": sid, "tool_name": "Bash", "tool_response": {"exit_code": 0}},
                    agent="claude",
                    explicit_event="PostToolUse",
                    directory=sdir,
                    environ=env,
                )
            )
            self.assertEqual(spin_guard.load_state(spin_guard.session_file(sdir, "claude", sid))["streak"], 0)

    def test_codex_text_exit_code_and_user_prompt_reset(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sdir = Path(tmp)
            env = {"AGENT_SPIN_GUARD_THRESHOLD": "3", "AGENT_SPIN_GUARD_REPEAT": "2"}
            sid = "codex-1"

            for _ in range(2):
                self.assertIsNone(
                    spin_guard.process_hook(
                        {"session_id": sid, "tool_name": "shell_command", "tool_response": "Process exited with code 1\nboom"},
                        agent="codex",
                        explicit_event="PostToolUse",
                        directory=sdir,
                        environ=env,
                    )
                )
            out3 = spin_guard.process_hook(
                {"session_id": sid, "tool_name": "shell_command", "tool_response": "Exit code: 127"},
                agent="codex",
                explicit_event="PostToolUse",
                directory=sdir,
                environ=env,
            )
            self.assertIsNotNone(out3)
            self.assertIn("3 consecutive failing tool calls", out3["hookSpecificOutput"]["additionalContext"])

            # New user prompt resets streak
            spin_guard.process_hook(
                {"session_id": sid},
                agent="codex",
                explicit_event="UserPromptSubmit",
                directory=sdir,
                environ=env,
            )
            self.assertEqual(spin_guard.load_state(spin_guard.session_file(sdir, "codex", sid))["streak"], 0)

    def test_pi_spin_guard_extension(self) -> None:
        script = f"""
        import {{ recordToolOutcome }} from {json.dumps(str(PI_EXT))};
        const t = {{ streak: 0, tools: [] }};
        const results = [];
        for (let i = 0; i < 6; i++) results.push(recordToolOutcome(t, "bash", true, {{ threshold: 6, repeat: 4 }}) ?? null);
        results.push(recordToolOutcome(t, "bash", false, {{ threshold: 6, repeat: 4 }}) ?? null);
        results.push(t.streak);
        console.log(JSON.stringify(results));
        """
        proc = subprocess.run(
            ["node", "--input-type=module", "-e", script],
            check=True,
            capture_output=True,
            text=True,
        )
        out = json.loads(proc.stdout)
        self.assertEqual(out[:5], [None, None, None, None, None])
        self.assertIn("6 consecutive failing tool calls", out[5])
        self.assertIsNone(out[6])
        self.assertEqual(out[7], 0)


if __name__ == "__main__":
    unittest.main()
