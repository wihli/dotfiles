"""Prepare an isolated checkout in the supervised process group, then exec Pi."""
import json
import os
from pathlib import Path
import subprocess
import sys


def main():
    info = json.loads(Path("status.json").read_text())
    if info["checkout"]:
        env = {**os.environ, "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1",
               "GIT_ALLOW_PROTOCOL": "", "GIT_LFS_SKIP_SMUDGE": "1", "GIT_NO_LAZY_FETCH": "1",
               "GIT_TERMINAL_PROMPT": "0"}
        git = ["/usr/bin/git", "-C", info["root"], "-c", "core.hooksPath=/dev/null",
               "-c", "core.fsmonitor=false", "-c", "submodule.recurse=false"]
        # Checkout normally runs repository-configured clean/smudge processes.
        # Disable all configured drivers in this trusted setup process.
        keys = subprocess.run(git + ["config", "--includes", "--name-only", "--get-regexp",
                                     r"^filter\..*\.(process|smudge|clean|required)$"],
                              capture_output=True, text=True, env=env)
        if keys.returncode not in (0, 1):
            raise RuntimeError("Could not inspect checkout filters")
        for key in set(keys.stdout.splitlines()):
            git.extend(["-c", key + ("=false" if key.endswith(".required") else "=")])
        subprocess.run(git + ["worktree", "add", "--detach", info["workspace"], info["revision"]],
                       check=True, stdout=sys.stderr, env=env)
    elif info["access"] == "edit":
        Path(info["workspace"]).mkdir(mode=0o700)
    Path("scratch").mkdir(mode=0o700)
    os.execv(sys.argv[1], sys.argv[1:])


if __name__ == "__main__":
    main()
