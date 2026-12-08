#!/usr/bin/env python3
"""Unit tests for the Pi web-search.ts extension."""

from __future__ import annotations

import json
import subprocess
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
PI_EXT = REPO_ROOT / "pi/.pi/agent/extensions/web-search.ts"


def run_node(script: str) -> object:
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(proc.stdout)


class WebSearchExtensionTests(unittest.TestCase):
    def test_arg_builders_and_prompt(self) -> None:
        script = f"""
        import {{ buildSearchPrompt, buildClaudeArgs, buildCodexArgs }} from {json.dumps(str(PI_EXT))};
        const prompt = buildSearchPrompt("Node LTS version", "https://nodejs.org/en/download/");
        const claudeArgs = buildClaudeArgs(prompt);
        const codexArgs = buildCodexArgs(prompt, "/tmp/out.txt", {{ workdir: "/tmp/work" }});
        console.log(JSON.stringify({{ prompt, claudeArgs, codexArgs }}));
        """
        data = run_node(script)
        assert isinstance(data, dict)
        self.assertIn("Query: Node LTS version", data["prompt"])
        self.assertIn("Focus URL to check first (if relevant): https://nodejs.org/en/download/", data["prompt"])

        claude_args = data["claudeArgs"]
        self.assertIn("--no-session-persistence", claude_args)
        self.assertIn("--strict-mcp-config", claude_args)
        self.assertIn("WebSearch,WebFetch", claude_args)
        self.assertIn("dontAsk", claude_args)
        self.assertIn("sonnet", claude_args)
        self.assertIn("medium", claude_args)

        codex_args = data["codexArgs"]
        self.assertEqual(codex_args[0], "exec")
        self.assertIn("--ephemeral", codex_args)
        self.assertIn("--ignore-user-config", codex_args)
        self.assertIn('web_search="live"', codex_args)
        self.assertIn('model_reasoning_effort="medium"', codex_args)
        self.assertIn('approval_policy="never"', codex_args)
        self.assertIn("-m", codex_args)
        self.assertIn("gpt-6.2-sol", codex_args)
        self.assertIn("/tmp/out.txt", codex_args)

    def test_auto_defaults_to_codex_and_falls_back_to_claude(self) -> None:
        script = f"""
        import {{ writeFileSync }} from "node:fs";
        import {{ executeWebSearch }} from {json.dumps(str(PI_EXT))};

        // 1. Default (auto): Codex succeeds -> Claude is never called.
        const happyCalls = [];
        const happyRunner = async (opts) => {{
            happyCalls.push(opts.command);
            const outIdx = opts.args.indexOf("-o");
            writeFileSync(opts.args[outIdx + 1], "Codex found v26.14.0 https://nodejs.org/en/download/", "utf8");
            return {{ code: 0, stdout: "noisy banner", stderr: "", timedOut: false, aborted: false }};
        }};
        const autoOk = await executeWebSearch({{ query: "Node LTS" }}, {{ runner: happyRunner }});

        // 2. Default (auto): Codex fails -> falls back to Claude.
        const fallbackCalls = [];
        const fallbackRunner = async (opts) => {{
            fallbackCalls.push(opts.command);
            if (opts.command === "codex") {{
                return {{ code: null, stdout: "", stderr: "", timedOut: true, aborted: false }};
            }}
            return {{ code: 0, stdout: "Claude fallback https://nodejs.org/en/about/previous-releases", stderr: "", timedOut: false, aborted: false }};
        }};
        const autoFallback = await executeWebSearch({{ query: "Node LTS" }}, {{ runner: fallbackRunner }});

        console.log(JSON.stringify({{ happyCalls, autoOk, fallbackCalls, autoFallback }}));
        """
        data = run_node(script)
        assert isinstance(data, dict)

        self.assertEqual(data["happyCalls"], ["codex"])
        self.assertTrue(data["autoOk"]["anyOk"])
        self.assertEqual(len(data["autoOk"]["results"]), 1)
        self.assertIn("Codex found v26.14.0", data["autoOk"]["text"])
        self.assertNotIn("noisy banner", data["autoOk"]["text"])

        self.assertEqual(data["fallbackCalls"], ["codex", "claude"])
        self.assertTrue(data["autoFallback"]["anyOk"])
        self.assertIn("fell back to Claude", data["autoFallback"]["text"])
        self.assertIn("timed out", data["autoFallback"]["text"])
        self.assertIn("Claude fallback", data["autoFallback"]["text"])

    def test_explicit_both_and_all_failed(self) -> None:
        script = f"""
        import {{ writeFileSync }} from "node:fs";
        import {{ executeWebSearch }} from {json.dumps(str(PI_EXT))};

        const bothCalls = [];
        const bothRunner = async (opts) => {{
            bothCalls.push(opts.command);
            if (opts.command === "claude") {{
                return {{ code: 0, stdout: "Claude answer https://a.example", stderr: "", timedOut: false, aborted: false }};
            }}
            const outIdx = opts.args.indexOf("-o");
            writeFileSync(opts.args[outIdx + 1], "Codex answer https://b.example", "utf8");
            return {{ code: 0, stdout: "", stderr: "", timedOut: false, aborted: false }};
        }};
        const both = await executeWebSearch({{ query: "Compare", provider: "both" }}, {{ runner: bothRunner }});

        const failingRunner = async () => ({{ code: null, stdout: "", stderr: "", timedOut: false, aborted: false, spawnError: "ENOENT" }});
        const allFailed = await executeWebSearch({{ query: "anything" }}, {{ runner: failingRunner }});

        console.log(JSON.stringify({{ bothCalls, both, allFailed }}));
        """
        data = run_node(script)
        assert isinstance(data, dict)

        self.assertEqual(sorted(data["bothCalls"]), ["claude", "codex"])
        self.assertTrue(data["both"]["anyOk"])
        self.assertIn("Synthesize both providers below", data["both"]["text"])
        self.assertIn("Claude answer", data["both"]["text"])
        self.assertIn("Codex answer", data["both"]["text"])

        self.assertFalse(data["allFailed"]["anyOk"])
        self.assertEqual(len(data["allFailed"]["results"]), 2)
        self.assertIn("ENOENT", data["allFailed"]["text"])


if __name__ == "__main__":
    unittest.main()
