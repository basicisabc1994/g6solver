# SPDX-License-Identifier: Apache-2.0
"""One process lock per resolved Claude settings directory, entirely in G6_HOME."""
from contextlib import contextmanager
import hashlib
import os


@contextmanager
def settings_lock(target):
    from g6.core.storage import state_path

    directory = os.path.normcase(str(target.parent.resolve()))
    key = hashlib.sha256(directory.encode("utf-8")).hexdigest()
    path = state_path("setup", "statusline", key + ".lock")
    path.parent.mkdir(parents=True, exist_ok=True)
    flags = os.O_RDWR | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    if os.name == "nt":
        # Windows removes the exclusive name even on os._exit/process death.
        # Other openers cannot remove or reuse an active installer's lock.
        try:
            fd = os.open(path, flags | os.O_TEMPORARY, 0o600)
        except OSError as exc:
            raise ValueError("the status-line installer lock is busy or unavailable") from exc
    else:
        import fcntl

        try:
            fd = os.open(path, flags, 0o600)
        except FileExistsError:
            fd = os.open(path, os.O_RDWR)
        # Keep the inode named on POSIX: unlinking a flock lock lets waiters
        # lock an obsolete inode. The kernel releases flock on process death.
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            os.close(fd)
            raise ValueError("another status-line installer owns this settings directory") from exc
    try:
        yield
    finally:
        os.close(fd)
