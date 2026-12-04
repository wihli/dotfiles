"""Run one headless Pi worker and stop it when the coordinator goes away.

The coordinator holds our stdin open. End of file (closed chat, killed Pi or an
explicit stop) ends the worker's whole process group. Progress goes to stdout
as JSON lines; status.json and result.md keep the outcome on disk.
"""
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


def tell(message):
    # The coordinator may already be gone; stdin EOF handles that case.
    try:
        sys.stdout.write(json.dumps(message) + "\n")
        sys.stdout.flush()
    except (BrokenPipeError, OSError):
        pass


def step(event):
    name = event.get("toolName", "tool")
    args = event.get("args") or {}
    detail = args.get("command") or args.get("path") or args.get("pattern") or args.get("query") or ""
    if not isinstance(detail, str):
        detail = json.dumps(detail)
    detail = " ".join(detail.split())
    return (name + " " + detail).strip()[:120]


def note_cleanup_error(record, pid, exc):
    # Darwin returns EPERM when the sole group member is already a zombie.
    members = subprocess.run(["/bin/ps", "-axo", "pgid=,state="], capture_output=True, text=True)
    if members.returncode or any(group == str(pid) and not state.startswith("Z")
                                 for group, state in (line.split() for line in members.stdout.splitlines())):
        record["cleanupWarning"] = str(exc)


def supervise(directory, argv, startup=180, grace=3):
    os.umask(0o077)
    record = json.loads((directory / "status.json").read_text())
    worker = None
    stderr = b""
    reason = None
    answer = ""
    session = settled = False
    stop = ""
    pending = b""
    started = time.monotonic()
    rc = None
    exit_queue = None
    with selectors.DefaultSelector() as streams:
        try:
            streams.register(sys.stdin.buffer, selectors.EVENT_READ, "owner")
            with (directory / "brief.md").open("rb") as brief:
                worker = subprocess.Popen(argv, cwd=record["cwd"], stdin=brief, stdout=subprocess.PIPE,
                                          stderr=subprocess.PIPE, start_new_session=True)
            record["pid"] = worker.pid
            # kqueue sees the leader exit without reaping it, so its PID keeps
            # reserving the process group while we clean up its children.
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
                if record["state"] == "starting" and time.monotonic() - started > startup:
                    raise ValueError("worker did not start within %d seconds" % startup)
                for key, _ in streams.select(0.2):
                    data = os.read(key.fd, 65536)
                    if key.data == "owner":
                        record["state"] = "stopped"
                        raise ValueError("stopped by the coordinator, or the coordinator closed")
                    if not data:
                        streams.unregister(key.fileobj)
                    elif key.data == "stderr":
                        stderr = (stderr + data)[-4096:]
                    else:
                        lines = (pending + data).split(b"\n")
                        pending = lines.pop()
                        if len(pending) > 16 * 1024 * 1024:
                            raise ValueError("oversized worker event")
                        for line in lines:
                            try:
                                event = json.loads(line)
                            except ValueError:
                                continue
                            kind = event.get("type")
                            if kind == "session":
                                session = event.get("id") == record["session"]
                            elif kind == "agent_start":
                                if not session:
                                    raise ValueError("worker did not open the expected session")
                                if record["state"] == "starting":
                                    record["state"] = "running"
                                    save(directory, record)
                                    tell({"type": "running"})
                                settled, stop = False, ""
                            elif kind == "tool_execution_start":
                                record["step"] = step(event)
                                tell({"type": "step", "step": record["step"]})
                            elif kind == "message_end" and event["message"]["role"] == "assistant":
                                message = event["message"]
                                stop = message.get("stopReason")
                                text = "\n".join(part["text"] for part in message["content"] if part["type"] == "text")
                                answer = text or answer
                                reason = message.get("errorMessage")
                            elif kind == "agent_settled":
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
            if rc or record["state"] != "running" or not settled or stop != "stop" or not answer.strip():
                raise ValueError(reason or "worker ended without a final reply (exit %s, stop %s)" % (rc, stop or "missing"))
            record["state"] = "done"
        except Exception as exc:
            if record["state"] != "stopped":
                record["state"] = "failed"
            record["error"] = str(exc)[:2000]
        finally:
            if exit_queue:
                exit_queue.close()
            if worker:
                # Descendants can outlive Pi or ignore TERM; end the whole group.
                if worker.returncode is None:
                    try:
                        os.killpg(worker.pid, signal.SIGTERM)
                        for _ in range(grace * 10):
                            if worker.poll() is not None:
                                break
                            time.sleep(0.1)
                        os.killpg(worker.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    except PermissionError as exc:
                        note_cleanup_error(record, worker.pid, exc)
                try:
                    rc = worker.wait(timeout=grace + 1)
                except subprocess.TimeoutExpired:
                    record["cleanupWarning"] = "worker exit not confirmed"
                for stream in (worker.stdout, worker.stderr):
                    os.set_blocking(stream.fileno(), False)
                stderr = (stderr + (worker.stderr.read(65536) or b""))[-4096:]
            record.update(exitCode=rc, stderr=stderr.decode(errors="replace"))
            if answer:
                (directory / "result.md").write_text(answer)
            save(directory, record)
            tell({"type": "end", "state": record["state"]})


if __name__ == "__main__":
    supervise(Path(sys.argv[1]), sys.argv[2:])
