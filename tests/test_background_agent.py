"""Protocol and ownership regressions. No Pi account or network required."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

SUPERVISOR = Path(__file__).resolve().parents[1] / "pi/.pi/agent/extensions/background-agent/supervise.py"
HEADER = {"type": "session", "id": "child"}
START = {"type": "agent_start"}
SETTLED = {"type": "agent_settled", "aborted": False}


def answer(reason="stop"):
    return {"type": "message_end", "message": {"role": "assistant", "stopReason": reason,
                                              "content": [{"type": "text", "text": "finding"}]}}


class AgentLifecycleTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        (self.directory / "brief").write_text("Review fixture")
        (self.directory / "ready").write_text("abc")
        (self.directory / "status.json").write_text(json.dumps({"state": "starting", "revision": "abc"}))

    def launch(self, child):
        proc = subprocess.Popen([sys.executable, str(SUPERVISOR), str(self.directory), *child],
                                stdin=subprocess.PIPE)
        self.addCleanup(proc.stdin.close)
        return proc

    def state(self):
        return json.loads((self.directory / "status.json").read_text())

    def events(self, events, trailer=""):
        (self.directory / "status.json").write_text(json.dumps({"state": "starting", "revision": "abc"}))
        lines = [f"print({json.dumps(event)!r}, flush=True)" for event in events]
        proc = self.launch([sys.executable, "-c", "\n".join(lines) + "\n" + trailer])
        self.assertEqual(proc.wait(timeout=8), 0)
        return self.state()

    def test_settled_after_retry(self):
        state = self.events([HEADER, START, answer("error"), {"type": "agent_end", "willRetry": True},
                             START, answer(), SETTLED])
        self.assertEqual(state["state"], "completed")
        self.assertEqual((self.directory / "result.txt").read_text(), "finding")

    def test_zero_exit_is_insufficient(self):
        for events in [[], [HEADER, START], [HEADER, START, answer()],
                       [HEADER, START, answer("length"), SETTLED],
                       [HEADER, START, answer("error"), SETTLED]]:
            with self.subTest(events=events):
                self.assertEqual(self.events(events)["state"], "failed")

    def test_silent_profile_failure(self):
        (self.directory / "ready").unlink()
        self.assertIn("profile", self.events([HEADER, START])["error"])

    def test_malformed_protocol_and_diagnostics(self):
        state = self.events([HEADER, START, answer()], 'import sys; print("diagnostic", file=sys.stderr, flush=True); print("bad json")')
        self.assertEqual(state["state"], "failed")
        self.assertIn("diagnostic", state["stderr"])
        self.assertEqual((self.directory / "result.txt").read_text(), "finding")

    def test_needs_owner(self):
        (self.directory / "request.json").write_text('{"action":"post","target":"fixture","reason":"needs approval"}')
        state = self.events([HEADER, START, answer(), SETTLED])
        self.assertEqual(state["state"], "blocked")
        self.assertEqual(state["request"]["target"], "fixture")

    def test_missing_executable(self):
        self.launch(["/does-not-exist/reviewer"]).wait(timeout=4)
        self.assertIn("does-not-exist", self.state()["error"])

    @unittest.skipUnless(sys.platform == "darwin", "macOS process groups")
    def test_success_reaps_background_descendant(self):
        trailer = """import subprocess
from pathlib import Path
p = subprocess.Popen(['/bin/sleep', '40'], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
Path('pid').write_text(str(p.pid))
"""
        self.assertEqual(self.events([HEADER, START, answer(), SETTLED], trailer)["state"], "completed")
        self.assert_process_gone(int((self.directory / "pid").read_text()))

    def test_owner_eof_kills_descendants(self):
        code = """import os, time, signal
from pathlib import Path
if os.fork() == 0:
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    Path('pid').write_text(str(os.getpid()))
time.sleep(120)
"""
        proc = self.launch([sys.executable, "-c", code])
        for _ in range(100):
            if (self.directory / "pid").exists():
                break
            time.sleep(.03)
        pid = int((self.directory / "pid").read_text())
        proc.stdin.close()
        proc.wait(timeout=8)
        self.assertEqual(self.state()["state"], "cancelled")
        self.assert_process_gone(pid)

    def assert_process_gone(self, pid):
        for _ in range(50):
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                return
            time.sleep(.02)
        self.fail("worker descendant survived owner EOF")

@unittest.skipUnless(sys.platform == "darwin", "macOS worker sandbox")
class WorkspaceTests(unittest.TestCase):
    def test_real_read_write_boundaries(self):
        with tempfile.TemporaryDirectory() as name:
            base = Path(name).resolve()
            work, scratch = base / "work", base / "scratch"
            work.mkdir()
            scratch.mkdir()
            (work / "file").write_text("public")
            (work / ".env").write_text("private-fixture")
            (base / "outside").write_text("outside")
            (work / "link").symlink_to(base / "outside")
            args = ["/usr/bin/sandbox-exec", "-D", f"WORK={work}", "-D", f"SOURCE={work}",
                    "-D", f"SCRATCH={scratch}", "-f", str(SUPERVISOR.with_name("worker.sb"))]
            def run(scope, cmd):
                return subprocess.run(args + ["-D", f"ACCESS={scope}", "/bin/sh", "-c", cmd],
                                      cwd=work, capture_output=True, env={"PATH":"/bin:/usr/bin"}).returncode
            self.assertEqual(run("read", "cat file"), 0)
            self.assertNotEqual(run("read", "echo change > file"), 0)
            self.assertEqual(run("edit", "echo change > file"), 0)
            for cmd in ["cat .env", "cat link", "echo change > link", "echo change > ../outside"]:
                self.assertNotEqual(run("edit", cmd), 0)
            self.assertEqual((base / "outside").read_text(), "outside")
