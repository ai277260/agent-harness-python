"""Consolidate persisted session memories in a background thread."""

import errno
import json
import logging
import os
import sys
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from time import time
from uuid import uuid4

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from harness_io import atomic_write_text


logger = logging.getLogger(__name__)


def write_json(path, data):
    atomic_write_text(path, json.dumps(data, ensure_ascii=False, indent=2))


def _pid_is_alive(pid: int) -> bool:
    if not 0 < pid < 2**32:
        return False
    if os.name == "nt":
        return _windows_pid_is_alive(pid)
    try:
        os.kill(pid, 0)
    except (ProcessLookupError, OverflowError):
        return False
    except PermissionError:
        return True
    return True


def _windows_pid_is_alive(pid: int) -> bool:
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    kernel.WaitForSingleObject.restype = wintypes.DWORD
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel.CloseHandle.restype = wintypes.BOOL

    handle = kernel.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
    if not handle:
        error = ctypes.get_last_error()
        if error == 87:  # ERROR_INVALID_PARAMETER: no such PID
            return False
        if error == 5:  # ERROR_ACCESS_DENIED
            return True
        raise ctypes.WinError(error)
    try:
        result = kernel.WaitForSingleObject(handle, 0)
        if result == 0:  # WAIT_OBJECT_0: process exited
            return False
        if result == 258:  # WAIT_TIMEOUT: process still running
            return True
        raise ctypes.WinError(ctypes.get_last_error())
    finally:
        kernel.CloseHandle(handle)


def _lock_guard(file):
    file.seek(0)
    if os.name == "nt":
        import msvcrt
        msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)


class DreamConsolidator:
    def __init__(self, memory_dir: Path, *, enabled=False, clock=time):
        self.directory = memory_dir
        self.enabled = enabled
        self.clock = clock
        self.lock_path = memory_dir / ".dream.pid"

    def start(self, *, plan_mode=False) -> Future[bool]:
        executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="Dream")
        try:
            return executor.submit(self.run_once, plan_mode=plan_mode)
        finally:
            executor.shutdown(wait=False)

    def _memory_files(self):
        if not self.directory.is_dir():
            return []
        candidates = [*self.directory.glob("session-*.json"), self.directory / "consolidated.json"]
        return sorted(path for path in candidates if path.is_file())

    def _elapsed(self, marker, now, interval):
        try:
            previous = (self.directory / marker).stat().st_mtime
        except FileNotFoundError:
            return True
        return now - previous >= interval

    def _mark(self, marker, now):
        path = self.directory / marker
        path.touch()
        os.utime(path, (now, now))

    @contextmanager
    def _acquire_lock(self):
        # Keep a stable file descriptor locked while checking, replacing, or removing the PID file.
        try:
            guard = (self.directory / ".dream.guard").open("a+b")
        except (FileNotFoundError, PermissionError):
            yield False
            return
        with guard:
            try:
                _lock_guard(guard)
            except OSError as error:
                if error.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                    raise
                yield False
                return
            try:
                previous = self.lock_path.read_text(encoding="utf-8")
            except FileNotFoundError:
                previous = None
            if previous is not None:
                try:
                    previous_pid = int(previous)
                except ValueError:
                    previous_pid = 0  # An incomplete legacy lock has no valid owner.
                if _pid_is_alive(previous_pid):
                    yield False
                    return
            atomic_write_text(self.lock_path, str(os.getpid()))
            try:
                if previous is not None:
                    logger.warning("Recovered stale dream lock (PID %s)", previous_pid)
                yield True
            finally:
                self.lock_path.unlink(missing_ok=True)

    def run_once(self, *, plan_mode=False):
        if not self.enabled or plan_mode:
            return False
        with self._acquire_lock() as acquired:
            if not acquired:
                return False
            now = self.clock()
            if not self._elapsed(".last_consolidation", now, 86_400):
                return False
            if not self._elapsed(".last_scan", now, 600):
                return False
            files = self._memory_files()
            if not files:
                return False
            self._mark(".last_scan", now)
            sessions = [path for path in files if path.name.startswith("session-")]
            if len(sessions) < 5:
                return False
            ordered_files = self.orient(files)
            memories = self.gather(ordered_files)
            merged = self.consolidate(memories, now)
            self.prune(merged)
            self._mark(".last_consolidation", self.clock())
            for path in sessions:
                path.unlink(missing_ok=True)
            return True

    def orient(self, files):
        index = self.directory / "MEMORY.md"
        try:
            lines = index.read_text(encoding="utf-8").splitlines()
        except FileNotFoundError:
            lines = []
        by_name = {path.name: path for path in files}
        ordered_names = dict.fromkeys(line.partition(" — ")[0][2:] for line in lines if line.startswith("- "))
        return [by_name.pop(name) for name in ordered_names if name in by_name] + list(by_name.values())

    def gather(self, files):
        return [item for path in files for item in json.loads(path.read_text(encoding="utf-8"))]

    def consolidate(self, memories, now):
        by_text = {}
        for item in memories:
            text = " ".join(item["text"].split())
            expiry = item.get("expires_at")
            if not text or (expiry is not None and expiry <= now):
                continue
            key = text.casefold()
            previous = by_text.get(key)
            if previous is None or (
                previous["expires_at"] is not None and (expiry is None or expiry > previous["expires_at"])
            ):
                by_text[key] = {"text": text, "expires_at": expiry}
        merged = list(by_text.values())
        write_json(self.directory / "consolidated.json", merged)
        return merged

    def prune(self, memories):
        lines = ["# MEMORY"]
        lines.extend(f"- consolidated.json — {item['text'][:160]}" for item in memories[:199])
        atomic_write_text(self.directory / "MEMORY.md", "\n".join(lines) + "\n")


def record_session(directory: Path, text: str):
    directory.mkdir(parents=True, exist_ok=True)
    write_json(directory / f"session-{uuid4().hex}.json", [{"text": text}])


if __name__ == "__main__":
    from tempfile import TemporaryDirectory

    with TemporaryDirectory() as temp:
        memory = Path(temp)
        for number in range(5):
            record_session(memory, f"Session {number + 1} prefers concise reports.")
        dream = DreamConsolidator(memory, enabled=True)
        dream.start().result()
        print((memory / "MEMORY.md").read_text(encoding="utf-8"))
