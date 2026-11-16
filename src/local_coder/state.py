"""Cross-process state: job lock and last-used timestamp."""
from __future__ import annotations

import contextlib
import msvcrt
import os
import threading
import time
from pathlib import Path


class Busy(RuntimeError):
    pass


def _lock_path(state_dir: Path, name: str) -> Path:
    state_dir = Path(state_dir)
    state_dir.mkdir(parents=True, exist_ok=True)
    return state_dir / name


@contextlib.contextmanager
def file_lock(state_dir: Path, name: str, wait_s: float = 0.0):
    """Exclusive lock on `state_dir/name`. Raises Busy if not acquired within wait_s."""
    fd = os.open(_lock_path(state_dir, name), os.O_RDWR | os.O_CREAT)
    deadline = time.time() + wait_s
    try:
        while True:
            try:
                os.lseek(fd, 0, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                break
            except OSError:
                if time.time() >= deadline:
                    raise Busy("another local-coder job is running; try again later") from None
                time.sleep(0.5)
        try:
            yield
        finally:
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    finally:
        os.close(fd)


def job_lock(state_dir: Path):
    return file_lock(state_dir, "job.lock", wait_s=0.0)


def touch_last_used(state_dir: Path) -> None:
    """Atomically record 'now' (write a temp file, then replace), so readers never see a half-written file."""
    target = _lock_path(state_dir, "last_used")
    tmp = target.with_name(f"last_used.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(str(time.time()), encoding="utf-8")
    for _ in range(20):
        try:
            os.replace(tmp, target)
            return
        except PermissionError:      # Windows: a reader has the file open for a moment
            time.sleep(0.01)
    tmp.unlink(missing_ok=True)


def read_last_used(state_dir: Path) -> float:
    """Last-use timestamp. 0.0 only if never used; an unreadable file counts as 'just used' so the idle
    watchdog errs on the side of keeping a possibly-busy server alive."""
    p = Path(state_dir) / "last_used"
    if not p.exists():
        return 0.0
    for _ in range(5):
        try:
            return float(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            time.sleep(0.01)
    return time.time()
