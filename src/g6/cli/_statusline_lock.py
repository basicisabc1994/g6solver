# SPDX-License-Identifier: Apache-2.0
"""One process lock per filesystem Claude settings directory, entirely in G6_HOME."""
from contextlib import contextmanager
from contextvars import ContextVar
import errno
import hashlib
import os


IDENTITY_ERROR = "G6_E_STATUSLINE_IDENTITY"
DIRECTORY_CHANGED = "G6_E_STATUSLINE_DIRECTORY_CHANGED"
BUSY = "G6_E_STATUSLINE_BUSY"
_held_directory = ContextVar("statusline_directory", default=None)


class _LockBusy(ValueError):
    """Contention is retryable, even when the OS reports it as a sharing error."""

    def __init__(self):
        super().__init__(f"{BUSY}: the status-line installer lock is busy; wait for the other operation "
                         "to finish, then retry.")


def _directory_identity(directory):
    """Volume/device and file index/inode read from an opened directory handle."""
    if os.name != "nt":
        fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
        try:
            info = os.stat(fd)
            return info.st_dev, info.st_ino
        finally:
            os.close(fd)
    # Windows CRT directory opens are unavailable. These are the same volume
    # serial/file-index fields exposed as st_dev/st_ino by os.stat on Windows.
    import ctypes
    from ctypes import wintypes

    class FileInformation(ctypes.Structure):
        _fields_ = [("attributes", wintypes.DWORD), ("creation", wintypes.FILETIME),
                    ("access", wintypes.FILETIME), ("write", wintypes.FILETIME),
                    ("volume", wintypes.DWORD), ("size_high", wintypes.DWORD),
                    ("size_low", wintypes.DWORD), ("links", wintypes.DWORD),
                    ("index_high", wintypes.DWORD), ("index_low", wintypes.DWORD)]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                       wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    create.restype = wintypes.HANDLE
    query = kernel.GetFileInformationByHandle
    query.argtypes = (wintypes.HANDLE, ctypes.POINTER(FileInformation))
    query.restype = wintypes.BOOL
    close = kernel.CloseHandle
    close.argtypes = (wintypes.HANDLE,)
    close.restype = wintypes.BOOL
    handle = create(str(directory), 0x80, 7, None, 3, 0x02000000, None)
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        info = FileInformation()
        if not query(handle, ctypes.byref(info)):
            raise ctypes.WinError(ctypes.get_last_error())
        return info.volume, (info.index_high << 32) | info.index_low
    finally:
        close(handle)


def display_path(path, *, state=False):
    """Name a file lexically under a public root, without probing the filesystem."""
    import ntpath
    import posixpath
    from pathlib import Path, PurePosixPath, PureWindowsPath

    raw = os.fspath(path)
    windows = bool(PureWindowsPath(raw).drive) or raw.startswith("\\")
    flavour, paths = (PureWindowsPath, ntpath) if windows else (PurePosixPath, posixpath)

    def lexical(value):
        return flavour(paths.normpath(paths.abspath(os.fspath(value))))

    named = lexical(raw)
    if state:
        raw_root = os.environ.get("G6_HOME")
        roots = [(Path(raw_root).expanduser() if raw_root else None, "$G6_HOME")]
    else:
        roots = [(os.environ.get("CLAUDE_CONFIG_DIR"), "$CLAUDE_CONFIG_DIR")]
    roots.append((Path.home(), "~"))
    for root, label in roots:
        if root:
            try:
                tail = named.relative_to(lexical(root))
            except ValueError:
                continue
            return label if not tail.parts else label + "/" + tail.as_posix()
    # A foreign path carries no permission to disclose its parents or root.
    return named.name or "settings directory"


def identity_operator_step(target):
    from pathlib import Path
    from g6.core.storage import g6_home

    return (f"Check access to the settings directory {display_path(Path(target).parent)} "
            f"and inspect the status-line records in {display_path(g6_home() / 'setup' / 'statusline', state=True)} "
            "by hand before retrying.")


def identity_refusal(target):
    return ValueError(f"{IDENTITY_ERROR}: the settings directory identity or its old installation evidence "
                      f"cannot be safely established. {identity_operator_step(target)}")


def directory_identity(target):
    try:
        device, inode = _directory_identity(target.parent)
        if not inode:
            raise ValueError("no file index")
    except (OSError, ValueError):
        raise identity_refusal(target) from None
    return device, inode


def identity_key(identity):
    device, inode = identity
    return hashlib.sha256(f"directory:{device}:{inode}".encode("ascii")).hexdigest()


def directory_replaced(target):
    return ValueError(f"{DIRECTORY_CHANGED}: the settings directory was replaced; "
                      f"G6 stopped writing. {identity_operator_step(target)}")


def directory_unreadable(target):
    return ValueError(f"{DIRECTORY_CHANGED}: the settings directory identity cannot be read; "
                      f"G6 stopped writing. {identity_operator_step(target)}")


def check_directory():
    """Every mutation stays bound to the directory for which the lock was taken."""
    held = _held_directory.get()
    if held is not None:
        target, identity, failed = held
        if failed:
            raise failed
        try:
            same = directory_identity(target) == identity
        except ValueError:
            held[2] = directory_unreadable(target)
            raise held[2] from None
        if not same:
            held[2] = directory_replaced(target)
            raise held[2]


def bound_identity(target):
    held = _held_directory.get()
    if held is not None and target.parent == held[0].parent:
        check_directory()
        return held[1]
    return directory_identity(target)


def directory_key(target):
    check_directory()
    return identity_key(bound_identity(target))


@contextmanager
def settings_lock(target, *, expected_identity=None):
    from g6.core.storage import state_path

    # Creation is inside the lock helper, before taking the identity. Read-only
    # setup/doctor/remove no-ops never enter here for an absent directory.
    if expected_identity is None:
        target.parent.mkdir(parents=True, exist_ok=True)
    try:
        identity = directory_identity(target)
    except ValueError:
        if expected_identity is not None:
            raise directory_unreadable(target) from None
        raise
    if expected_identity is not None and identity != expected_identity:
        raise directory_replaced(target)
    key = identity_key(identity)
    token = _held_directory.set([target, identity, False])
    fd = None
    try:
        path = state_path("setup", "statusline", key + ".lock")
        check_directory()
        path.parent.mkdir(parents=True, exist_ok=True)
        flags = os.O_RDWR | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
        if os.name == "nt":
            # Windows removes the exclusive name even on os._exit/process death.
            # Other openers cannot remove or reuse an active installer's lock.
            try:
                check_directory()
                fd = os.open(path, flags | os.O_TEMPORARY, 0o600)
            except OSError as exc:
                # CRT os.open may expose a sharing violation as EACCES without a
                # winerror. An existing exclusive lock name is still contention.
                if (isinstance(exc, FileExistsError) or getattr(exc, "winerror", None) in (32, 33, 80, 183)
                        or (exc.errno == errno.EACCES and path.exists())):
                    raise _LockBusy() from None
                raise ValueError("the status-line installer lock is busy or unavailable") from exc
        else:
            import fcntl

            try:
                check_directory()
                fd = os.open(path, flags, 0o600)
            except FileExistsError:
                check_directory()
                fd = os.open(path, os.O_RDWR)
            # Keep the inode named on POSIX: unlinking a flock lock lets waiters
            # lock an obsolete inode. The kernel releases flock on process death.
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                os.close(fd)
                fd = None
                if exc.errno in (errno.EACCES, errno.EAGAIN):
                    raise _LockBusy() from None
                raise ValueError("another status-line installer owns this settings directory") from exc
        check_directory()
        yield
    finally:
        _held_directory.reset(token)
        if fd is not None:
            os.close(fd)
