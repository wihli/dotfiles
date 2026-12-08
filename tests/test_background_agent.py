"""Supervisor protocol and ownership regressions. No Pi account or network required."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

SUPERVISOR = Path(__file__).resolve().parents[1] / "pi/.pi/agent/extensions/background-agent/supervise.py"
SESSION = "child"
HEADER = {"type": "session", "id": SESSION}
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
        (self.directory / "brief.md").write_text("Review fixture")
        self.reset()

    def reset(self):
        # index.ts seeds the record the supervisor reads; cwd is where the worker runs.
        record = {"id": SESSION, "session": SESSION, "cwd": str(self.directory), "state": "starting"}
        (self.directory / "status.json").write_text(json.dumps(record))
        for name in ("result.md", "pid"):
            (self.directory / name).unlink(missing_ok=True)

    def launch(self, child, supervisor=None):
        argv = supervisor or [sys.executable, str(SUPERVISOR), str(self.directory)]
        proc = subprocess.Popen(argv + child, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.addCleanup(proc.stdout.close)
        self.addCleanup(proc.stdin.close)
        return proc

    def state(self):
        return json.loads((self.directory / "status.json").read_text())

    def messages(self, proc):
        return [json.loads(line) for line in proc.stdout.read().splitlines() if line.strip()]

    def events(self, events, trailer=""):
        self.reset()
        lines = [f"print({json.dumps(event)!r}, flush=True)" for event in events]
        proc = self.launch([sys.executable, "-c", "\n".join(lines) + "\n" + trailer])
        self.assertEqual(proc.wait(timeout=8), 0)
        self.last_messages = self.messages(proc)
        return self.state()

    def test_settled_after_retry(self):
        state = self.events([HEADER, START, answer("error"), {"type": "agent_end", "willRetry": True},
                             START, answer(), SETTLED])
        self.assertEqual(state["state"], "done")
        self.assertNotIn("error", state)
        self.assertEqual((self.directory / "result.md").read_text(), "finding")
        self.assertEqual(self.last_messages[0], {"type": "running"})
        self.assertEqual(self.last_messages[-1], {"type": "end", "state": "done"})

    def test_reads_brief_on_stdin_and_reports_steps(self):
        trailer = """import sys
assert sys.stdin.read() == "Review fixture"
"""
        events = [HEADER, START, {"type": "tool_execution_start", "toolName": "bash", "args": {"command": "git   status"}},
                  answer(), SETTLED]
        self.assertEqual(self.events(events, trailer)["state"], "done")
        self.assertIn({"type": "step", "step": "bash git status"}, self.last_messages)

    def test_zero_exit_is_insufficient(self):
        for events in [[], [HEADER, START], [HEADER, START, answer()],
                       [HEADER, START, answer("length"), SETTLED],
                       [HEADER, START, answer("error"), SETTLED]]:
            with self.subTest(events=events):
                self.assertEqual(self.events(events)["state"], "failed")

    def test_wrong_session_fails(self):
        state = self.events([{"type": "session", "id": "someone-else"}, START, answer(), SETTLED])
        self.assertEqual(state["state"], "failed")
        self.assertIn("expected session", state["error"])

    def test_startup_timeout(self):
        supervisor = [sys.executable, "-c",
                      "import sys; from pathlib import Path; sys.path.insert(0, sys.argv[1]); "
                      "from supervise import supervise; supervise(Path(sys.argv[2]), sys.argv[3:], startup=0.5, grace=1)",
                      str(SUPERVISOR.parent), str(self.directory)]
        proc = self.launch([sys.executable, "-c", "import time; time.sleep(30)"], supervisor)
        self.assertEqual(proc.wait(timeout=8), 0)
        state = self.state()
        self.assertEqual(state["state"], "failed")
        self.assertIn("did not start", state["error"])

    def test_diagnostics_and_unparsed_lines(self):
        trailer = 'import sys; print("diagnostic", file=sys.stderr, flush=True); print("not json")'
        state = self.events([HEADER, START, answer(), SETTLED], trailer)
        self.assertEqual(state["state"], "done")
        self.assertIn("diagnostic", state["stderr"])
        self.assertEqual((self.directory / "result.md").read_text(), "finding")

    def test_failed_worker_keeps_last_message(self):
        state = self.events([HEADER, START, answer()], "import sys; sys.exit(3)")
        self.assertEqual(state["state"], "failed")
        self.assertEqual(state["exitCode"], 3)
        self.assertEqual((self.directory / "result.md").read_text(), "finding")

    def test_missing_executable(self):
        proc = self.launch(["/does-not-exist/reviewer"])
        self.assertEqual(proc.wait(timeout=4), 0)
        state = self.state()
        self.assertEqual(state["state"], "failed")
        self.assertIn("does-not-exist", state["error"])

    @unittest.skipUnless(sys.platform == "darwin", "macOS process groups")
    def test_success_reaps_background_descendant(self):
        trailer = """import subprocess
from pathlib import Path
p = subprocess.Popen(['/bin/sleep', '40'], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
Path('pid').write_text(str(p.pid))
"""
        self.assertEqual(self.events([HEADER, START, answer(), SETTLED], trailer)["state"], "done")
        self.assert_process_gone(int((self.directory / "pid").read_text()))

    def test_owner_eof_stops_worker_and_descendants(self):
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
        state = self.state()
        self.assertEqual(state["state"], "stopped")
        self.assertIn("coordinator", state["error"])
        self.assert_process_gone(pid)

    def assert_process_gone(self, pid):
        for _ in range(50):
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                return
            time.sleep(.02)
        self.fail("worker descendant survived cleanup")


if __name__ == "__main__":
    unittest.main()
