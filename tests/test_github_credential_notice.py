import os
from pathlib import Path
import runpy
import subprocess
from unittest.mock import patch
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class GitHubNotice(unittest.TestCase):
    def test_context(self):
        module = runpy.run_path(str(ROOT / "bin/.local/bin/github-credential-notice"))
        context = module["context"]
        responses = iter([
            "234 git-remote-https origin https://github.com/example/project.git?dummy=hidden",
            "123 git fetch origin main",
            "1 /usr/bin/codex",
            ":.",
            "0:7.0 OnCall",
        ])
        with patch.dict(context.__globals__, run=lambda *args: next(responses)), \
                patch.dict(os.environ, TMUX_PANE="%5"):
            self.assertEqual(context(), ("fetch", "example/project", "codex"))
            self.assertEqual(module["pane_hint"](), "")
            self.assertEqual(module["pane_hint"](), "tmux hint 0:7.0 OnCall")

    def test_helper_chain(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            tools = home / ".local/bin"
            tools.mkdir(parents=True)
            notice = tools / "github-credential-notice"
            notice.symlink_to(ROOT / "bin/.local/bin" / notice.name)
            def fake(name, body):
                path = tools / name
                path.write_text("#!/bin/sh\n" + body + "\n")
                path.chmod(0o755)
            fake("terminal-notifier", 'echo "$@" >> "$HOME/events"; cat >> "$HOME/events"')
            fake("git-credential-osxkeychain", """
echo "$1" >> "$HOME/events"
cat > "$HOME/input"
if test "$1" = get; then printf 'username=test\\npassword=dummy-only\\n'; fi
""")
            config = ROOT / "git-macos/.config/git/github.inc"
            env = dict(HOME=tmp, PATH=f"{tools}:/usr/bin:/bin", GIT_EXEC_PATH=str(tools),
                       GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=str(config),
                       GIT_TERMINAL_PROMPT="0")
            def credential(action, host="github.com", data=""):
                return subprocess.run(["git", "credential", action], cwd=tmp, env=env,
                    input=f"protocol=https\nhost={host}\n{data}\n", text=True, capture_output=True)

            result = credential("fill", data="username=private-user\n")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("password=dummy-only", result.stdout)
            self.assertIn("username=private-user", (home / "input").read_text())
            for action in ["approve", "reject"]:
                self.assertEqual(credential(action, data="username=test\npassword=dummy-only\n").returncode, 0)
                self.assertIn("password=dummy-only", (home / "input").read_text())
            self.assertNotEqual(credential("fill", "example.org").returncode, 0)
            events = (home / "events").read_text().splitlines()
            self.assertIn("GitHub Keychain read requested", events[0])
            self.assertEqual(events[1:], ["get", "store", "erase"])
            log = home / ".local/state/git-credentials/requests.log"
            self.assertEqual(log.stat().st_mode & 0o777, 0o600)
            self.assertEqual(len(log.read_text().splitlines()), 1)
            history = subprocess.check_output([notice, "--history"], env=env, text=True)
            self.assertEqual(history, log.read_text())
            for value in ("private-user", "dummy-only"):
                self.assertNotIn(value, history + result.stderr + str(events))


if __name__ == "__main__":
    unittest.main()
