"""Own one Pi process group. The coordinator is the sole writer of stdin."""
import json
import os
from pathlib import Path
import select
import selectors
import signal
import subprocess
import sys
import time


def save(directory, record):
    temp = directory / "status.tmp"
    temp.write_text(json.dumps(record))
    temp.replace(directory / "status.json")


def note_cleanup_error(record, pid, exc):
    # Darwin returns EPERM when the sole group member is already a zombie.
    # The leader stays unreaped during this check, reserving the group ID.
    members = subprocess.run(["/bin/ps", "-axo", "pgid=,state="],
                             capture_output=True, text=True)
    if members.returncode or any(group == str(pid) and not state.startswith("Z")
                                 for group, state in (line.split() for line in members.stdout.splitlines())):
        record["cleanupWarning"] = str(exc)


def supervise(directory, argv, startup=180, deadline=1200, grace=2):
    os.umask(0o077)
    record = json.loads((directory / "status.json").read_text())
    worker = None
    stderr = b""
    reason = None
    answer = ""
    header = settled = False
    stop = ""
    pending = b""
    last_event = "spawn"
    started = time.monotonic()
    rc = None
    exit_queue = None
    with selectors.DefaultSelector() as streams:
        try:
            streams.register(sys.stdin.buffer, selectors.EVENT_READ, "owner")
            with (directory / "brief").open("rb") as brief:
                worker = subprocess.Popen(argv, cwd=directory, stdin=brief, stdout=subprocess.PIPE,
                                          stderr=subprocess.PIPE, start_new_session=True)
            # macOS kqueue observes exit without reaping the leader. Its PID
            # still reserves the process group while we clean up background children.
            if hasattr(select, "kqueue"):
                exit_queue = select.kqueue()
                try:
                    exit_queue.control([select.kevent(worker.pid, filter=select.KQ_FILTER_PROC,
                        flags=select.KQ_EV_ADD, fflags=select.KQ_NOTE_EXIT)], 0, 0)
                except ProcessLookupError:
                    exit_queue.close()
                    exit_queue = None
            for stream, name in [(worker.stdout, "stdout"), (worker.stderr, "stderr")]:
                streams.register(stream, selectors.EVENT_READ, name)
            while True:
                elapsed = time.monotonic() - started
                if not header or record["state"] == "starting":
                    if elapsed > startup:
                        raise ValueError("startup timed out")
                if elapsed > deadline:
                    raise ValueError("agent timed out")
                for key, _ in streams.select(0.2):
                    data = os.read(key.fd, 65536)
                    if key.data == "owner":
                        record["state"] = "cancelled"
                        raise ValueError("owner closed or cancelled the agent")
                    if not data:
                        streams.unregister(key.fileobj)
                    elif key.data == "stderr":
                        stderr = (stderr + data)[-4096:]
                    else:
                        lines = (pending + data).split(b"\n")
                        pending = lines.pop()
                        if len(pending) > 4 * 1024 * 1024:
                            raise ValueError("oversized protocol event")
                        for line in lines:
                            event = json.loads(line)
                            last_event = event["type"]
                            if last_event == "session":
                                header = bool(event.get("id"))
                            elif last_event == "agent_start":
                                if not (directory / "ready").is_file() or (directory / "ready").read_text() != record["revision"]:
                                    raise ValueError("worker tool profile was not acknowledged")
                                if not header:
                                    raise ValueError("missing session header")
                                if record["state"] == "starting":
                                    record["state"] = "running"
                                    save(directory, record)
                                settled, stop, answer = False, "", ""
                            elif last_event == "message_end" and event["message"]["role"] == "assistant":
                                msg = event["message"]
                                stop = msg.get("stopReason")
                                answer = "\n".join(part["text"] for part in msg["content"] if part["type"] == "text")
                                reason = msg.get("errorMessage")
                            elif last_event == "agent_settled":
                                settled = event.get("aborted") is False
                if exit_queue and rc is None and exit_queue.control(None, 1, 0):
                    try:
                        os.killpg(worker.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    except PermissionError as exc:
                        note_cleanup_error(record, worker.pid, exc)
                    rc = worker.wait()
                if len(streams.get_map()) == 1:
                    if exit_queue and rc is None:
                        continue
                    rc = worker.poll()
                    if rc is not None:
                        break
            if pending or rc or record["state"] != "running" or not settled or stop != "stop" or not answer.strip():
                raise ValueError(reason or f"incomplete task (exit {rc}, stop {stop or 'missing'})")
            record["state"] = "completed"
        except Exception as exc:
            if record["state"] != "cancelled":
                record["state"] = "failed"
            record["error"] = str(exc)[:2000]
        finally:
            if exit_queue:
                exit_queue.close()
            if worker:
                # Descendants can keep pipes open or ignore TERM after Pi exits.
                if worker.returncode is None:
                    try:
                        os.killpg(worker.pid, signal.SIGTERM)
                        time.sleep(grace)
                        os.killpg(worker.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    except PermissionError as exc:
                        note_cleanup_error(record, worker.pid, exc)
                try:
                    rc = worker.wait(timeout=grace + 1)
                except subprocess.TimeoutExpired:
                    record["cleanupWarning"] = "Worker exit not confirmed"
                for stream in (worker.stdout, worker.stderr):
                    os.set_blocking(stream.fileno(), False)
                # Stderr can have arrived in the same select batch as a bad event.
                tail = worker.stderr.read(65536) or b""
                stderr = (stderr + tail)[-4096:]
            request = directory / "request.json"
            if request.exists() and record["state"] != "cancelled":
                record["state"] = "blocked"
                record["request"] = json.loads(request.read_text())
            record.update(lastEvent=last_event, exitCode=rc, stderr=stderr.decode(errors="replace"))
            if answer:
                (directory / "result.txt").write_text(answer)
            save(directory, record)


if __name__ == "__main__":
    supervise(Path(sys.argv[1]), sys.argv[2:])
