"""One process at a time, by an OS lock that disappears with its owner."""
import contextlib
import os
import sys
from pathlib import Path


class AlreadyRunning(RuntimeError):
    pass


def _acquire(fd):
    if sys.platform == "win32":
        import msvcrt

        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
    else:
        import fcntl

        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)


@contextlib.contextmanager
def single_instance(path):
    """Hold `path` for the life of the block. The kernel frees the lock when the process dies, so no stale files."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_RDWR | os.O_CREAT)
    try:
        try:
            _acquire(fd)
        except OSError as exc:
            raise AlreadyRunning(f"another instance holds {path}") from exc
        yield
    finally:
        os.close(fd)
