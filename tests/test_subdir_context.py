#!/usr/bin/env python3
"""Unit tests for the Pi subdir-context.ts extension."""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
PI_EXT = REPO_ROOT / "pi/.pi/agent/extensions/subdir-context.ts"


def run_node(script: str, env: dict[str, str] | None = None) -> object:
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        check=True,
        capture_output=True,
        text=True,
        env={**os.environ, **(env or {})},
    )
    return json.loads(proc.stdout)


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


class SubdirContextTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(os.path.realpath(self._tmp.name)) / "repo"
        write(self.root / "AGENTS.md", "root rules\n")
        write(self.root / "infra/AGENTS.md", "infra rules\n")
        write(self.root / "infra/modules/AGENTS.override.md", "override wins\n")
        write(self.root / "infra/modules/AGENTS.md", "shadowed\n")
        write(self.root / "infra/modules/vpc/main.tf", "resource {}\n")
        write(self.root / "pkg/CLAUDE.md", "claude-only rules\n@README.md\n@../secret.md\n  @missing.md\n")
        write(self.root / "pkg/README.md", "pkg readme body\n")
        write(self.root / "pkg/src/index.ts", "export {}\n")
        write(self.root.parent / "secret.md", "outside the repo\n")
        write(self.root / "plain/file.txt", "no context here\n")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def node(self, body: str, env: dict[str, str] | None = None) -> object:
        script = f"""
        import * as ext from {json.dumps(str(PI_EXT))};
        const cwd = {json.dumps(str(self.root))};
        {body}
        """
        return run_node(script, env)

    def test_context_files_between_cwd_and_file(self) -> None:
        data = self.node(
            """
            console.log(JSON.stringify({
              vpc: ext.contextFilesFor(cwd, "infra/modules/vpc/main.tf"),
              abs: ext.contextFilesFor(cwd, cwd + "/infra/modules/vpc/main.tf"),
              dir: ext.contextFilesFor(cwd, "infra"),
              rootFile: ext.contextFilesFor(cwd, "AGENTS.md"),
              outside: ext.contextFilesFor(cwd, "../secret.md"),
              plain: ext.contextFilesFor(cwd, "plain/file.txt"),
              newFile: ext.contextFilesFor(cwd, "infra/new/dir/file.tf"),
            }));
            """
        )
        assert isinstance(data, dict)
        rel = lambda paths: [os.path.relpath(p, self.root) for p in paths]
        self.assertEqual(rel(data["vpc"]), ["infra/AGENTS.md", "infra/modules/AGENTS.override.md"])
        self.assertEqual(data["abs"], data["vpc"])
        self.assertEqual(rel(data["dir"]), ["infra/AGENTS.md"])
        self.assertEqual(data["rootFile"], [])
        self.assertEqual(data["outside"], [])
        self.assertEqual(data["plain"], [])
        self.assertEqual(rel(data["newFile"]), ["infra/AGENTS.md"])

    def test_note_expands_includes_inside_repo_only_and_dedupes(self) -> None:
        data = self.node(
            """
            const loaded = new Set();
            const files = ext.contextFilesFor(cwd, "pkg/src/index.ts");
            const first = ext.buildContextNote(cwd, files, loaded);
            const second = ext.buildContextNote(cwd, files, loaded);
            console.log(JSON.stringify({ first, second: second ?? null, loaded: [...loaded] }));
            """
        )
        assert isinstance(data, dict)
        first = data["first"]
        self.assertIn("[subdir-context] pkg/CLAUDE.md", first)
        self.assertIn("claude-only rules", first)
        self.assertIn("pkg readme body", first)
        self.assertIn("<!-- included from pkg/README.md -->", first)
        self.assertNotIn("outside the repo", first)
        self.assertIn("@../secret.md", first)
        self.assertIn("@missing.md", first)
        self.assertIsNone(data["second"])
        self.assertIn(str(self.root / "pkg/README.md"), data["loaded"])

    def test_result_byte_limit_skips_large_files(self) -> None:
        write(self.root / "big/AGENTS.md", "x" * 5000)
        data = self.node(
            """
            const loaded = new Set();
            const note = ext.buildContextNote(cwd, ext.contextFilesFor(cwd, "big/a.txt"), loaded,
              { maxFileBytes: 1000, maxResultBytes: 400 });
            const truncated = ext.buildContextNote(cwd, ext.contextFilesFor(cwd, "big/a.txt"), new Set(),
              { maxFileBytes: 100, maxResultBytes: 4000 });
            console.log(JSON.stringify({ note, truncated }));
            """
        )
        assert isinstance(data, dict)
        self.assertIn("skipped: over the 400-byte limit", data["note"])
        self.assertIn("[truncated at 100 of 5000 bytes; read big/AGENTS.md for the rest]", data["truncated"])

    def test_loaded_from_branch_respects_compaction(self) -> None:
        data = self.node(
            """
            const msg = (id, text) => ({ type: "message", id, message: { role: "toolResult", content: [{ type: "text", text }] } });
            const branch = [
              msg("a", "[subdir-context] infra/AGENTS.md\\ninfra rules"),
              msg("b", "[subdir-context] pkg/CLAUDE.md\\nclaude-only rules"),
              { type: "compaction", id: "c", firstKeptEntryId: "b" },
            ];
            const afterCompaction = [...ext.loadedFromBranch(cwd, branch)];
            const noCompaction = [...ext.loadedFromBranch(cwd, branch.slice(0, 2))];
            console.log(JSON.stringify({ afterCompaction, noCompaction }));
            """
        )
        assert isinstance(data, dict)
        self.assertEqual(data["afterCompaction"], [str(self.root / "pkg/CLAUDE.md")])
        self.assertEqual(len(data["noCompaction"]), 2)

    def test_extension_attaches_nested_codemode_reads_to_outer_result_once(self) -> None:
        body = """
            const handlers = {};
            const pi = { on: (name, fn) => { handlers[name] = fn; } };
            ext.default(pi);
            const ctx = { cwd, sessionManager: { getBranch: () => [] } };
            if (!handlers.tool_call) { console.log(JSON.stringify({ disabled: true })); process.exit(0); }
            await handlers.session_start({}, ctx);

            // codemode script reads a nested file; the nested result is untouched
            await handlers.tool_call({ toolName: "codemode", toolCallId: "t1", input: { code: "..." } }, ctx);
            await handlers.tool_call({ toolName: "read", toolCallId: "t1/1", parentToolCallId: "t1", input: { path: "infra/modules/vpc/main.tf" } }, ctx);
            const nested = await handlers.tool_result({ toolName: "read", toolCallId: "t1/1", parentToolCallId: "t1", content: [{ type: "text", text: "file" }] }, ctx);
            const outer = await handlers.tool_result({ toolName: "codemode", toolCallId: "t1", content: [{ type: "text", text: "script output" }], structuredContent: { ok: true } }, ctx);

            // a direct edit in the same directory adds nothing new
            await handlers.tool_call({ toolName: "edit", toolCallId: "t2", input: { path: "infra/modules/vpc/main.tf" } }, ctx);
            const repeat = await handlers.tool_result({ toolName: "edit", toolCallId: "t2", content: [{ type: "text", text: "ok" }] }, ctx);

            // bash is ignored
            await handlers.tool_call({ toolName: "bash", toolCallId: "t3", input: { command: "cat pkg/src/index.ts" } }, ctx);
            const bash = await handlers.tool_result({ toolName: "bash", toolCallId: "t3", content: [] }, ctx);

            console.log(JSON.stringify({ nested: nested ?? null, outer, repeat: repeat ?? null, bash: bash ?? null }));
        """
        data = self.node(body)
        assert isinstance(data, dict)
        self.assertIsNone(data["nested"])
        outer = data["outer"]
        self.assertEqual(outer["content"][0]["text"], "script output")
        note = outer["content"][1]["text"]
        self.assertIn("[subdir-context] infra/AGENTS.md", note)
        self.assertIn("[subdir-context] infra/modules/AGENTS.override.md", note)
        self.assertNotIn("shadowed", note)
        self.assertNotIn("root rules", note)
        self.assertLess(note.index("infra rules"), note.index("override wins"))
        self.assertEqual(outer["structuredContent"], {"ok": True})
        self.assertIsNone(data["repeat"])
        self.assertIsNone(data["bash"])

        disabled = self.node(body, env={"AGENT_SUBDIR_CONTEXT_DISABLE": "1"})
        self.assertEqual(disabled, {"disabled": True})


if __name__ == "__main__":
    unittest.main()
