"""Host-only STEP 2 coordination. Progress never grants acceptance of a ledger."""
from __future__ import annotations

from collections import deque
import json
import os
import stat
import tempfile
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

if os.name == "nt":
    import msvcrt
else:
    import fcntl

STATE = "run-state.json"
LOCK = ".collection.lock"


class Busy(ValueError):
    """A different host already owns this working directory."""


@contextmanager
def _lock(work, *, probe=False):
    """Keep an OS lock for the host lifetime, including prepare and baseline reads."""
    path = work / LOCK
    if not probe:
        work.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.is_symlink():
        raise ValueError("unsafe collection lock")
    flags = os.O_RDONLY if probe else os.O_CREAT | (os.O_RDWR if os.name == "nt" else os.O_RDONLY)
    try:
        fd = os.open(path, flags | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0), 0o600)
    except FileNotFoundError:
        if not probe:
            raise
        yield False
        return
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError("unsafe collection lock")
        try:
            if os.name == "nt":
                msvcrt.locking(fd, msvcrt.LK_NBRLCK if probe else msvcrt.LK_NBLCK, 1)
            else:
                fcntl.flock(fd, (fcntl.LOCK_SH if probe else fcntl.LOCK_EX) | fcntl.LOCK_NB)
        except (BlockingIOError, PermissionError):
            if not probe:
                raise Busy("collection already active, use status --work-dir") from None
            yield True
            return
        yield False if probe else fd
    finally:
        os.close(fd)


def exclusive(work):
    return _lock(work)


def _read(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return {}
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > 1_000_000:
        raise ValueError("unsafe status record")
    data = json.loads(path.read_bytes())
    if not isinstance(data, dict):
        raise ValueError("unexpected status record")
    return data


def _stamp(t):
    return datetime.fromtimestamp(t, timezone.utc).isoformat(timespec="seconds")


class Run:
    """Persist only aggregate counts, bounded failure history and runner state."""
    def __init__(self, out, command, manifest, lock_fd=None):
        self.out = out
        # The read-only lock descriptor keeps a detached collector exclusive
        # if the desktop host exits before receiving the final receipt.
        self.pass_fds = (lock_fd,) if os.name == "posix" and lock_fd is not None else ()
        last = _read(out / STATE)
        self.review_requested = (last.get("command") == command
                                 and last.get("reason") in {"host_sandbox", "config_access_denied", "approval_denied"})
        self.start = time.monotonic()
        now = _stamp(time.time())
        self.recent = deque(maxlen=256)
        self.last_event = None
        self.data = dict(run_id=uuid.uuid4().hex, command=command, lock=manifest["lock"],
                         attempt=last.get("attempt", 0) + 1, started_at=now, status="running",
                         phase="preflight", last_progress_at=now, events_seen=0, thread_started=False,
                         waiting_for_approval=None, failures=last.get("failures", [])[-8:])
        self.write()

    def _replace(self, name, data):
        # Stage outside codex-handoff. The concurrent seal reader rejects unregistered files.
        with tempfile.NamedTemporaryFile(dir=self.out.parent, delete=False) as f:
            temp = Path(f.name)
            f.write(data)
        try:
            os.replace(temp, self.out / name)
        finally:
            temp.unlink(missing_ok=True)

    def write(self, **values):
        self.data.update(values, updated_at=_stamp(time.time()),
                         elapsed_seconds=int(time.monotonic() - self.start))
        self._replace(STATE, json.dumps(self.data, ensure_ascii=False, indent=2).encode() + b"\n")
        # Keep a bounded, redacted progress log. Raw CLI output may include source
        # excerpts, prompts and private machine paths and must not become a status feed.
        event = {k: self.data[k] for k in ("run_id", "status", "phase", "events_seen", "thread_started",
                                         "waiting_for_approval", "cli_exit_code", "resume_attempts", "reason")
                 if k in self.data}
        if event != self.last_event:
            self.last_event = event
            self.recent.append(json.dumps(dict(event, at=self.data["updated_at"])).encode() + b"\n")
            self._replace("events.jsonl", b"".join(self.recent))

    def events(self, lines):
        for line in lines:
            try:
                obj = json.loads(line)
            except (ValueError, UnicodeError):
                continue
            if not isinstance(obj, dict):
                continue
            self.data["events_seen"] += 1
            self.data["last_progress_at"] = _stamp(time.time())
            event = obj.get("type")
            if event in ("thread.started", "session.started"):
                self.data["thread_started"] = True
            if event in ("approval.requested", "approval.resolved"):
                self.data["waiting_for_approval"] = event == "approval.requested"
        self.write()

    def finish(self, status, reason=None):
        if reason:
            self.data["failures"] = (self.data["failures"] + [
                dict(run_id=self.data["run_id"], attempt=self.data["attempt"], reason=reason,
                     phase=self.data["phase"], at=_stamp(time.time()))
            ])[-8:]
        self.write(status=status, phase="finished", reason=reason, waiting_for_approval=status == "needs_host_review")


def status(out):
    """Read-only, excluding prompts, model output, credentials and thread identifiers."""
    if out.is_symlink() or not out.is_dir():
        raise ValueError("handoff directory unavailable")
    with _lock(out.parent, probe=True) as busy:
        data = _read(out / STATE)
        session = _read(out / "session.json")
    if session.get("status") == "completed":
        data["last_verified"] = dict(updated_at=session.get("updated_at"), channel=session.get("channel"))
    if data.get("status") == "running":
        if not busy:
            data.update(status="interrupted", phase="host_stopped", waiting_for_approval=False)
        else:
            elapsed = time.time() - datetime.fromisoformat(data["started_at"]).timestamp()
            data["elapsed_seconds"] = max(0, int(elapsed))
    elif busy:
        data.update(status="busy", phase="preparing")
    elif not data:
        data.update(status=session.get("status", "prepared"))
    elif ("last_verified" in data and (out / "session.json").stat().st_mtime_ns >
          (out / STATE).stat().st_mtime_ns):
        # New manual or self-hosted import after an earlier failed invocation.
        data.update(status="completed", phase="imported", reason=None, waiting_for_approval=False)
    evidence = out.parent / "evidence"
    if evidence.is_dir() and not evidence.is_symlink():
        latest = 0
        files = 0
        for entry in evidence.iterdir():
            try:
                info = entry.lstat()
            except FileNotFoundError:
                continue
            if stat.S_ISREG(info.st_mode):
                files += 1
            latest = max(latest, info.st_mtime)
        data["evidence_top_level_files"] = files
        if latest:
            data["last_evidence_at"] = _stamp(latest)
    return data
