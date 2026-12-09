#!/usr/bin/env python3

from __future__ import annotations

import datetime as dt
import importlib.machinery
import importlib.util
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "bin/.local/bin/agent-time-check"
PI_EXTENSION = REPO_ROOT / "pi/.pi/agent/extensions/time-check.ts"


def load_module():
    loader = importlib.machinery.SourceFileLoader("agent_time_check", str(SCRIPT))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


MOD = load_module()
PST = dt.timezone(dt.timedelta(hours=-8), name="PST")


class AgentTimeCheckTests(unittest.TestCase):
    def test_first_turn_emits_session_start_and_short_followup_is_silent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state_dir = Path(tmp)
            t0 = dt.datetime(2026, 11, 25, 9, 0, tzinfo=PST)
            first = MOD.process_hook(
                {"hook_event_name": "UserPromptSubmit", "session_id": "s1"},
                agent="claude",
                now=t0,
                directory=state_dir,
            )
            self.assertIsNotNone(first)
            out = first["hookSpecificOutput"]
            self.assertEqual(out["hookEventName"], "UserPromptSubmit")
            self.assertIn("session start", out["additionalContext"])
            self.assertIn("2026-11-25 09:00", out["additionalContext"])

            # 45 minutes later on the same day -> silent (under 1 hour)
            t1 = t0 + dt.timedelta(minutes=45)
            second = MOD.process_hook(
                {"hook_event_name": "UserPromptSubmit", "session_id": "s1"},
                agent="claude",
                now=t1,
                directory=state_dir,
            )
            self.assertIsNone(second)

    def test_stop_hook_updates_timestamp_without_emitting_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state_dir = Path(tmp)
            t0 = dt.datetime(2026, 11, 25, 9, 0, tzinfo=PST)
            MOD.process_hook(
                {"hook_event_name": "UserPromptSubmit", "session_id": "s2"},
                agent="codex",
                now=t0,
                directory=state_dir,
            )
            # Agent runs for 55 minutes and finishes via Stop hook
            stop_time = t0 + dt.timedelta(minutes=55)
            stop_out = MOD.process_hook(
                {"hook_event_name": "Stop", "session_id": "s2"},
                agent="codex",
                now=stop_time,
                directory=state_dir,
            )
            self.assertIsNone(stop_out)

            # User replies 10 minutes after Stop (65m after initial prompt, but only 10m idle)
            reply_out = MOD.process_hook(
                {"hook_event_name": "UserPromptSubmit", "session_id": "s2"},
                agent="codex",
                now=stop_time + dt.timedelta(minutes=10),
                directory=state_dir,
            )
            self.assertIsNone(reply_out)

    def test_medium_and_long_gaps_emit_expected_notes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state_dir = Path(tmp)
            t0 = dt.datetime(2026, 11, 25, 9, 0, tzinfo=PST)
            MOD.process_hook(
                {"hook_event_name": "Stop", "session_id": "s3"},
                agent="claude",
                now=t0,
                directory=state_dir,
            )

            # 2 hours later -> brief anchor, no staleness cue or formatting hint
            t_mid = t0 + dt.timedelta(hours=2)
            mid = MOD.process_hook(
                {"hook_event_name": "UserPromptSubmit", "session_id": "s3"},
                agent="claude",
                now=t_mid,
                directory=state_dir,
            )
            self.assertIsNotNone(mid)
            mid_text = mid["hookSpecificOutput"]["additionalContext"]
            self.assertIn("~2h since last activity", mid_text)
            self.assertNotIn("3-line decision card", mid_text)
            self.assertNotIn("External state", mid_text)

            # 8 hours after that -> anchor + soft staleness cue, no formatting hint
            t_long = t_mid + dt.timedelta(hours=8)
            long_res = MOD.process_hook(
                {"hook_event_name": "UserPromptSubmit", "session_id": "s3"},
                agent="claude",
                now=t_long,
                directory=state_dir,
            )
            self.assertIsNotNone(long_res)
            long_text = long_res["hookSpecificOutput"]["additionalContext"]
            self.assertIn("~8h since last activity", long_text)
            self.assertIn("External state", long_text)
            self.assertIn("if relevant to the current request", long_text)
            self.assertNotIn("3-line decision card", long_text)

    def test_midnight_rollover_emits_brief_anchor_even_under_one_hour(self) -> None:
        local_tz = dt.datetime.now().astimezone().tzinfo
        t0 = dt.datetime(2026, 11, 25, 23, 45, tzinfo=local_tz)
        t1 = dt.datetime(2026, 11, 26, 0, 15, tzinfo=local_tz)
        note = MOD.build_context(t1, t0)
        self.assertIsNotNone(note)
        assert note is not None
        self.assertIn("2026-11-26 00:15", note)
        self.assertIn("~30m since last activity", note)
        self.assertNotIn("External state", note)

    def test_prunes_stale_state_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state_dir = Path(tmp)
            old_file = state_dir / "old-session.json"
            old_file.write_text('{"last_activity": 1}\n', encoding="utf-8")
            now = dt.datetime(2026, 11, 25, 9, 0, tzinfo=PST)
            stale_mtime = now.timestamp() - (MOD.PRUNE_AGE_SECONDS + 3600)
            os.utime(old_file, (stale_mtime, stale_mtime))

            MOD.process_hook(
                {"hook_event_name": "Stop", "session_id": "fresh"},
                agent="claude",
                now=now,
                directory=state_dir,
            )
            self.assertFalse(old_file.exists())

    def test_cli_is_silent_on_malformed_json_and_missing_session(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env = {**os.environ, "AGENT_TIME_CHECK_STATE_DIR": tmp}
            for payload in ("not json", json.dumps({"hook_event_name": "UserPromptSubmit"})):
                result = subprocess.run(
                    [str(SCRIPT), "--agent", "claude"],
                    input=payload,
                    capture_output=True,
                    text=True,
                    env=env,
                )
                self.assertEqual(result.returncode, 0)
                self.assertEqual(result.stdout.strip(), "")

    def test_cli_end_to_end_json_contract(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env = {**os.environ, "AGENT_TIME_CHECK_STATE_DIR": tmp}
            payload = json.dumps(
                {"hook_event_name": "UserPromptSubmit", "session_id": "cli-test"}
            )
            first = subprocess.run(
                [str(SCRIPT), "--agent", "codex", "--event", "UserPromptSubmit"],
                input=payload,
                capture_output=True,
                text=True,
                env=env,
            )
            self.assertEqual(first.returncode, 0)
            parsed = json.loads(first.stdout)
            self.assertEqual(
                set(parsed["hookSpecificOutput"]),
                {"hookEventName", "additionalContext"},
            )
            self.assertEqual(
                parsed["hookSpecificOutput"]["hookEventName"], "UserPromptSubmit"
            )

            second = subprocess.run(
                [str(SCRIPT), "--agent", "codex", "--event", "UserPromptSubmit"],
                input=payload,
                capture_output=True,
                text=True,
                env=env,
            )
            self.assertEqual(second.returncode, 0)
            self.assertEqual(second.stdout.strip(), "")


class PiTimeCheckExtensionTests(unittest.TestCase):
    def run_node(self, script: str) -> dict:
        result = subprocess.run(
            ["node", "--input-type=module", "-e", script],
            check=True,
            capture_output=True,
            text=True,
        )
        return json.loads(result.stdout)

    def test_pi_extension_thresholds_and_branch_activity_lookup(self) -> None:
        script = f"""
        import {{
          buildTimeCheckNote,
          findLastActivityMs,
        }} from {json.dumps(str(PI_EXTENSION))};

        const tz = "America/Los_Angeles";
        const t0 = Date.parse("2026-11-25T17:00:00Z"); // 09:00 PST
        const entries = [
          {{ type: "message", message: {{ role: "user", timestamp: t0 - 60000 }} }},
          {{ type: "message", message: {{ role: "assistant", timestamp: t0 }} }},
          {{ type: "custom", timestamp: "2026-11-26T00:00:00Z" }},
        ];

        const lastMs = findLastActivityMs(entries);
        const sessionStart = buildTimeCheckNote(t0, undefined, {{ timeZone: tz }});
        const shortGap = buildTimeCheckNote(t0 + 20 * 60_000, lastMs, {{ timeZone: tz }});
        const mediumGap = buildTimeCheckNote(t0 + 2 * 3600_000, lastMs, {{ timeZone: tz }});
        const longGap = buildTimeCheckNote(t0 + 8 * 3600_000, lastMs, {{ timeZone: tz }});
        const dayChange = buildTimeCheckNote(
          Date.parse("2026-11-26T08:15:00Z"), // 00:15 PST
          Date.parse("2026-11-26T07:45:00Z"), // 23:45 PST previous day
          {{ timeZone: tz }},
        );

        console.log(JSON.stringify({{
          lastMatchesT0: lastMs === t0,
          sessionStart,
          shortGap: shortGap ?? null,
          mediumGap,
          longGap,
          dayChange,
        }}));
        """
        out = self.run_node(script)
        self.assertTrue(out["lastMatchesT0"])
        self.assertIn("session start", out["sessionStart"])
        self.assertIn("2026-11-25 09:00", out["sessionStart"])
        self.assertIsNone(out["shortGap"])
        self.assertIn("~2h since last activity", out["mediumGap"])
        self.assertNotIn("3-line decision card", out["mediumGap"])
        self.assertNotIn("External state", out["mediumGap"])
        self.assertIn("~8h since last activity", out["longGap"])
        self.assertIn("External state", out["longGap"])
        self.assertNotIn("3-line decision card", out["longGap"])
        self.assertIn("2026-11-26 00:15", out["dayChange"])
        self.assertIn("~30m since last activity", out["dayChange"])
        self.assertNotIn("3-line decision card", out["dayChange"])

    def test_pi_extension_handler_ignores_custom_messages_and_hides_display(self) -> None:
        script = f"""
        import register from {json.dumps(str(PI_EXTENSION))};

        let handler;
        register({{
          on(event, fn) {{
            if (event === "before_agent_start") handler = fn;
          }},
        }});

        const customResult = await handler(
          {{ messageType: "custom" }},
          {{ sessionManager: {{ getBranch: () => [] }} }},
        );
        const userResult = await handler(
          {{ messageType: "user" }},
          {{ sessionManager: {{ getBranch: () => [] }} }},
        );

        console.log(JSON.stringify({{
          customResult: customResult ?? null,
          userResult,
        }}));
        """
        out = self.run_node(script)
        self.assertIsNone(out["customResult"])
        msg = out["userResult"]["message"]
        self.assertEqual(msg["customType"], "time-check")
        self.assertFalse(msg["display"])
        self.assertIn("session start", msg["content"])


if __name__ == "__main__":
    unittest.main()
