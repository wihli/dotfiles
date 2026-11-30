#!/usr/bin/env python3

from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import os
import shutil
import stat
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "bin/.local/bin/agent-model-prompt"
PI_EXTENSION = REPO_ROOT / "pi/.pi/agent/extensions/model-prompt.ts"
DEFAULT_CONFIG_DIR = REPO_ROOT / "agents/.config/agent-model-prompts"

SHARED_TIER_CASES = [
    ("fable", "frontier"),
    ("claude-fable-5-2", "frontier"),
    ("opus[1m]", "frontier"),
    ("anthropic/claude-opus-5-5", "frontier"),
    ("gpt-6.2-astra", "frontier"),
    ("gpt-6.2-astra-mini", "fast"),
    ("sonnet", "balanced"),
    ("claude-sonnet-5-5", "balanced"),
    ("gpt-6.2-sol", "balanced"),
    ("github-copilot/gemini-4-carbon", "balanced"),
    ("github-copilot/gemini-4-argon", "balanced"),
    ("haiku", "fast"),
    ("github-copilot/gemini-4-neon", "fast"),
    ("gpt-6.1-terra", "fast"),
    ("gpt-6-luna", "fast"),
    ("gpt-5-mini", "fast"),
    ("gemini-5-pro", "default"),
    ("solar-10b", "default"),
    ("some-unknown-model", "default"),
]


def load_module():
    loader = importlib.machinery.SourceFileLoader("agent_model_prompt", str(SCRIPT))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def write_fixture_config(root: Path, *, include_default: bool = True) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    mapping = json.loads((DEFAULT_CONFIG_DIR / "map.json").read_text(encoding="utf-8"))
    if not include_default:
        mapping.pop("default", None)
    (root / "map.json").write_text(json.dumps(mapping), encoding="utf-8")
    for tier in ("frontier", "balanced", "fast", "default"):
        (root / f"{tier}.md").write_text(f"Fixture guidance for {tier}.\n", encoding="utf-8")
    return root


MOD = load_module()


class AgentModelPromptTests(unittest.TestCase):
    def test_script_is_executable(self) -> None:
        mode = SCRIPT.stat().st_mode
        self.assertTrue(mode & stat.S_IXUSR, f"{SCRIPT} must be executable")

    def test_shared_mapping_resolves_all_tiers_and_avoids_substring_false_positives(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = write_fixture_config(Path(tmp))
            for model, expected_tier in SHARED_TIER_CASES:
                resolved = MOD.resolve_prompt(model, cfg_dir=cfg)
                self.assertIsNotNone(resolved, f"Expected resolution for {model}")
                assert resolved is not None
                self.assertEqual(resolved["tier"], expected_tier, f"Model {model}")
                self.assertEqual(resolved["content"], f"Fixture guidance for {expected_tier}.")

    def test_path_traversal_and_absolute_paths_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            secret = root / "outside.md"
            secret.write_text("do not read\n", encoding="utf-8")
            cfg = root / "cfg"
            cfg.mkdir()
            (cfg / "map.json").write_text(
                json.dumps(
                    {
                        "tiers": [
                            {"name": "escape", "file": "../outside.md", "patterns": ["escape-*"]},
                            {"name": "abs", "file": str(secret), "patterns": ["abs-*"]},
                            {"name": "bslash", "file": "sub\\file.md", "patterns": ["bslash-*"]},
                        ],
                        "default": "../outside.md",
                    }
                ),
                encoding="utf-8",
            )
            for model in ("escape-1", "abs-1", "bslash-1", "fallback-1"):
                self.assertIsNone(MOD.resolve_prompt(model, cfg_dir=cfg), model)

    def test_claude_session_start_and_post_model_switch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = write_fixture_config(root / "cfg")
            state_dir = root / "state"

            start = MOD.process_hook(
                {
                    "hook_event_name": "SessionStart",
                    "session_id": "claude-1",
                    "model": "claude-sonnet-5-5",
                },
                agent="claude",
                cfg_dir=cfg,
                directory=state_dir,
            )
            self.assertIsNotNone(start)
            assert start is not None
            out = start["hookSpecificOutput"]
            self.assertEqual(out["hookEventName"], "SessionStart")
            self.assertIn("tier: balanced", out["additionalContext"])
            self.assertNotIn("supersedes", out["additionalContext"])

            switch = MOD.process_hook(
                {
                    "hook_event_name": "PostModelSwitch",
                    "session_id": "claude-1",
                    "from_model": "claude-sonnet-5-5",
                    "to_model": "claude-fable-5-2",
                },
                agent="claude",
                cfg_dir=cfg,
                directory=state_dir,
            )
            self.assertIsNotNone(switch)
            assert switch is not None
            sw_out = switch["hookSpecificOutput"]
            self.assertEqual(sw_out["hookEventName"], "PostModelSwitch")
            self.assertIn("tier: frontier", sw_out["additionalContext"])
            self.assertIn("switched from claude-sonnet-5-5 to claude-fable-5-2", sw_out["additionalContext"])
            self.assertIn("supersedes", sw_out["additionalContext"])

            # Switching between two models in the same tier omits the supersede note
            same_tier_switch = MOD.process_hook(
                {
                    "hook_event_name": "PostModelSwitch",
                    "session_id": "claude-1",
                    "from_model": "claude-fable-5-2",
                    "to_model": "claude-opus-5-5",
                },
                agent="claude",
                cfg_dir=cfg,
                directory=state_dir,
            )
            self.assertIsNotNone(same_tier_switch)
            assert same_tier_switch is not None
            self.assertNotIn("supersedes", same_tier_switch["hookSpecificOutput"]["additionalContext"])

    def test_claude_compact_after_model_switch_keeps_recorded_model(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = write_fixture_config(root / "cfg")
            state_dir = root / "state"
            # Initial launch on sonnet (e.g. via --model sonnet / ANTHROPIC_MODEL)
            env = {"ANTHROPIC_MODEL": "sonnet"}
            MOD.process_hook(
                {"hook_event_name": "SessionStart", "session_id": "c-compact", "source": "startup"},
                agent="claude",
                cfg_dir=cfg,
                directory=state_dir,
                environ=env,
            )
            # Mid-session switch to opus
            MOD.process_hook(
                {
                    "hook_event_name": "PostModelSwitch",
                    "session_id": "c-compact",
                    "from_model": "sonnet",
                    "to_model": "claude-opus-5-5",
                },
                agent="claude",
                cfg_dir=cfg,
                directory=state_dir,
                environ=env,
            )
            # Compaction fires SessionStart with source=compact and no model field
            compacted = MOD.process_hook(
                {"hook_event_name": "SessionStart", "session_id": "c-compact", "source": "compact"},
                agent="claude",
                cfg_dir=cfg,
                directory=state_dir,
                environ=env,
            )
            self.assertIsNotNone(compacted)
            assert compacted is not None
            ctx = compacted["hookSpecificOutput"]["additionalContext"]
            self.assertIn("model: claude-opus-5-5, tier: frontier", ctx)
            self.assertNotIn("supersedes", ctx)

    def test_claude_fallback_precedence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "proj"
            (proj / ".claude").mkdir(parents=True)
            (proj / ".claude" / "settings.json").write_text(
                json.dumps({"model": "haiku"}), encoding="utf-8"
            )
            # 1. Settings fallback when no CLAUDE_PID and no ANTHROPIC_MODEL
            m_settings = MOD.resolve_claude_startup_model(
                {"cwd": str(proj)}, {"CLAUDE_PROJECT_DIR": str(proj)}
            )
            self.assertEqual(m_settings, "haiku")

            # 2. ANTHROPIC_MODEL overrides settings
            m_env = MOD.resolve_claude_startup_model(
                {"cwd": str(proj)},
                {"CLAUDE_PROJECT_DIR": str(proj), "ANTHROPIC_MODEL": "sonnet"},
            )
            self.assertEqual(m_env, "sonnet")

            # 3. Parent CLI --model overrides ANTHROPIC_MODEL
            fake_ps = subprocess.CompletedProcess(["ps"], 0, stdout="claude -p --model fable -- hi\n", stderr="")
            with mock.patch.object(MOD.subprocess, "run", return_value=fake_ps):
                m_cli = MOD.resolve_claude_startup_model(
                    {"cwd": str(proj)},
                    {
                        "CLAUDE_PROJECT_DIR": str(proj),
                        "ANTHROPIC_MODEL": "sonnet",
                        "CLAUDE_PID": "12345",
                    },
                )
            self.assertEqual(m_cli, "fable")

    def test_codex_session_start_then_silent_same_model_then_emits_on_change(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = write_fixture_config(root / "cfg")
            state_dir = root / "state"

            start = MOD.process_hook(
                {"hook_event_name": "SessionStart", "session_id": "codex-1", "model": "gpt-6.2-sol"},
                agent="codex",
                cfg_dir=cfg,
                directory=state_dir,
            )
            self.assertIsNotNone(start)
            assert start is not None
            self.assertEqual(start["hookSpecificOutput"]["hookEventName"], "SessionStart")
            self.assertIn("tier: balanced", start["hookSpecificOutput"]["additionalContext"])

            # Same model on UserPromptSubmit -> silent
            same = MOD.process_hook(
                {"hook_event_name": "UserPromptSubmit", "session_id": "codex-1", "model": "gpt-6.2-sol"},
                agent="codex",
                cfg_dir=cfg,
                directory=state_dir,
            )
            self.assertIsNone(same)

            # Switched model on UserPromptSubmit -> emits switch notice + new tier
            changed = MOD.process_hook(
                {"hook_event_name": "UserPromptSubmit", "session_id": "codex-1", "model": "gpt-6.1-terra"},
                agent="codex",
                cfg_dir=cfg,
                directory=state_dir,
            )
            self.assertIsNotNone(changed)
            assert changed is not None
            out = changed["hookSpecificOutput"]
            self.assertEqual(out["hookEventName"], "UserPromptSubmit")
            self.assertIn("tier: fast", out["additionalContext"])
            self.assertIn("switched from gpt-6.2-sol to gpt-6.1-terra", out["additionalContext"])

            # Next turn on the new model -> silent again
            again = MOD.process_hook(
                {"hook_event_name": "UserPromptSubmit", "session_id": "codex-1", "model": "gpt-6.1-terra"},
                agent="codex",
                cfg_dir=cfg,
                directory=state_dir,
            )
            self.assertIsNone(again)

    def test_unmapped_model_without_default_still_updates_state(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = write_fixture_config(root / "cfg", include_default=False)
            state_dir = root / "state"

            MOD.process_hook(
                {"hook_event_name": "SessionStart", "session_id": "u1", "model": "gpt-6.2-sol"},
                agent="codex",
                cfg_dir=cfg,
                directory=state_dir,
            )
            unmapped = MOD.process_hook(
                {"hook_event_name": "UserPromptSubmit", "session_id": "u1", "model": "unknown-model"},
                agent="codex",
                cfg_dir=cfg,
                directory=state_dir,
            )
            self.assertIsNone(unmapped)
            state = MOD.read_session_state(MOD.session_file(state_dir, "codex", "u1"))
            self.assertEqual(state["model"], "unknown-model")
            self.assertIsNone(state["tier"])

            # Switching back to gpt-6.2-sol re-emits its guidance
            back = MOD.process_hook(
                {"hook_event_name": "UserPromptSubmit", "session_id": "u1", "model": "gpt-6.2-sol"},
                agent="codex",
                cfg_dir=cfg,
                directory=state_dir,
            )
            self.assertIsNotNone(back)

    def test_session_start_resume_with_different_model_marks_switch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = write_fixture_config(root / "cfg")
            state_dir = root / "state"

            MOD.process_hook(
                {"hook_event_name": "SessionStart", "session_id": "resume-1", "model": "gpt-6.2-sol"},
                agent="codex",
                cfg_dir=cfg,
                directory=state_dir,
            )
            resumed = MOD.process_hook(
                {"hook_event_name": "SessionStart", "session_id": "resume-1", "model": "gpt-6.2-astra"},
                agent="codex",
                cfg_dir=cfg,
                directory=state_dir,
            )
            self.assertIsNotNone(resumed)
            assert resumed is not None
            self.assertIn(
                "switched from gpt-6.2-sol to gpt-6.2-astra",
                resumed["hookSpecificOutput"]["additionalContext"],
            )

    def test_disable_env_var_suppresses_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = write_fixture_config(root / "cfg")
            res = MOD.process_hook(
                {"hook_event_name": "SessionStart", "session_id": "d1", "model": "fable"},
                agent="claude",
                cfg_dir=cfg,
                directory=root / "state",
                environ={"AGENT_MODEL_PROMPT_DISABLE": "1"},
            )
            self.assertIsNone(res)

    def test_parse_claude_cmdline_model(self) -> None:
        self.assertEqual(
            MOD._parse_claude_cmdline_model("claude -p --model fable --tools '' -- hi"),
            "fable",
        )
        self.assertEqual(
            MOD._parse_claude_cmdline_model("claude --model=claude-opus-5-5"),
            "claude-opus-5-5",
        )
        # Prompt text containing `-m` or `--model` after `--` must not be matched
        self.assertIsNone(
            MOD._parse_claude_cmdline_model("claude -p 'run git commit -m wip'")
        )
        self.assertIsNone(
            MOD._parse_claude_cmdline_model("claude -p -- --model fake")
        )
        self.assertIsNone(MOD._parse_claude_cmdline_model("claude -p --tools '' -- hi"))

    def test_prunes_stale_state_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = write_fixture_config(root / "cfg")
            state_dir = root / "state"
            state_dir.mkdir()
            old_file = state_dir / "old-session.json"
            old_file.write_text('{"model": "sonnet"}\n', encoding="utf-8")
            now = time.time()
            stale_mtime = now - (MOD.PRUNE_AGE_SECONDS + 3600)
            os.utime(old_file, (stale_mtime, stale_mtime))

            MOD.process_hook(
                {"hook_event_name": "SessionStart", "session_id": "fresh", "model": "sonnet"},
                agent="codex",
                cfg_dir=cfg,
                directory=state_dir,
                now_epoch=now,
            )
            self.assertFalse(old_file.exists())

    def test_cli_resolve_and_error_resilience(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = write_fixture_config(root / "cfg")
            env = {
                **os.environ,
                "AGENT_MODEL_PROMPT_CONFIG_DIR": str(cfg),
                "AGENT_MODEL_PROMPT_STATE_DIR": str(root / "state"),
            }
            res = subprocess.run(
                [str(SCRIPT), "--resolve", "github-copilot/gemini-4-neon"],
                capture_output=True,
                text=True,
                env=env,
            )
            self.assertEqual(res.returncode, 0)
            parsed = json.loads(res.stdout)
            self.assertEqual(parsed["tier"], "fast")

            bad = subprocess.run(
                [str(SCRIPT), "--agent", "codex"],
                input="not json",
                capture_output=True,
                text=True,
                env=env,
            )
            self.assertEqual(bad.returncode, 0)
            self.assertEqual(bad.stdout.strip(), "")


class PiModelPromptExtensionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not shutil.which("node"):
            raise unittest.SkipTest("node is not available")
        probe = subprocess.run(
            ["node", "--input-type=module", "-e", f"import {json.dumps(str(PI_EXTENSION))};"],
            capture_output=True,
            text=True,
        )
        if probe.returncode != 0:
            raise unittest.SkipTest(
                f"node cannot import TypeScript extension: {probe.stderr.strip()}"
            )

    def run_node(self, script: str) -> dict:
        result = subprocess.run(
            ["node", "--input-type=module", "-e", script],
            check=True,
            capture_output=True,
            text=True,
        )
        return json.loads(result.stdout)

    def test_pi_extension_parity_with_python_and_bound_ui_status(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = write_fixture_config(Path(tmp))
            script = f"""
            import register, {{ resolveModelPrompt, isSafeRelativePath }} from {json.dumps(str(PI_EXTENSION))};

            process.env.AGENT_MODEL_PROMPT_CONFIG_DIR = {json.dumps(str(cfg))};
            delete process.env.AGENT_MODEL_PROMPT_DISABLE;

            const cases = {json.dumps(SHARED_TIER_CASES)};
            const tierResults = cases.map(([model]) => ({{
              model,
              tier: resolveModelPrompt(model, {{ configDir: {json.dumps(str(cfg))} }})?.tier ?? null,
            }}));

            const handlers = {{}};
            register({{
              on(event, fn) {{
                handlers[event] = fn;
              }},
            }});

            // Verify ui.setStatus keeps its `this` binding
            const ui = {{
              statuses: [],
              setStatus(id, text) {{
                this.statuses.push({{ id, text }});
              }},
            }};

            const sections = {{}};
            await handlers.before_agent_start(
              {{ systemPromptOptions: {{ sections }} }},
              {{ model: {{ provider: "github-copilot", id: "gemini-4-neon" }}, ui }},
            );
            const fastSection = sections.model_guidance;

            await handlers.model_select(
              {{ model: {{ provider: "anthropic", id: "claude-fable-5-2" }} }},
              {{ ui }},
            );

            await handlers.before_agent_start(
              {{ systemPromptOptions: {{ sections }} }},
              {{ model: {{ provider: "anthropic", id: "claude-fable-5-2" }}, ui }},
            );
            const frontierSection = sections.model_guidance;

            const traversalRejected = [
              "../outside.md",
              "/etc/passwd",
              "a\\\\b.md",
              "C:foo.md",
            ].every((p) => !isSafeRelativePath(p));

            const disabledResult = resolveModelPrompt("fable", {{
              configDir: {json.dumps(str(cfg))},
              env: {{ AGENT_MODEL_PROMPT_DISABLE: "1" }},
            }});

            console.log(JSON.stringify({{
              tierResults,
              fastSection,
              frontierSection,
              statuses: ui.statuses,
              traversalRejected,
              disabledResult: disabledResult ?? null,
            }}));
            """
            out = self.run_node(script)
            for (model, expected), actual in zip(SHARED_TIER_CASES, out["tierResults"]):
                self.assertEqual(actual["tier"], expected, f"Pi TS mismatch for {model}")
            self.assertIn("tier: fast", out["fastSection"])
            self.assertIn("Fixture guidance for fast.", out["fastSection"])
            self.assertIn("tier: frontier", out["frontierSection"])
            self.assertIn("Fixture guidance for frontier.", out["frontierSection"])
            self.assertEqual(out["statuses"][0], {"id": "model-prompt", "text": "prompt:fast"})
            self.assertEqual(out["statuses"][1], {"id": "model-prompt", "text": "prompt:frontier"})
            self.assertTrue(out["traversalRejected"])
            self.assertIsNone(out["disabledResult"])


if __name__ == "__main__":
    unittest.main()
