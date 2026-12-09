# SPDX-License-Identifier: Apache-2.0
"""One process lock per filesystem Claude settings directory, entirely in G6_HOME."""
from contextlib import contextmanager
import hashlib
import os


IDENTITY_ERROR = "G6_E_STATUSLINE_IDENTITY"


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


def identity_operator_step(target):
    return (f"Check access to {target.parent} and inspect the status-line "
            "records in G6_HOME/setup/statusline by hand before retrying.")


def identity_refusal(target):
    return ValueError(f"{IDENTITY_ERROR}: the settings directory identity or its old installation evidence "
                      f"cannot be safely established. {identity_operator_step(target)}")


def directory_key(target):
    try:
        device, inode = _directory_identity(target.parent)
        if not inode:
            raise ValueError("no file index")
    except (OSError, ValueError):
        raise identity_refusal(target) from None
    return hashlib.sha256(f"directory:{device}:{inode}".encode("ascii")).hexdigest()


@contextmanager
def settings_lock(target):
    from g6.core.storage import state_path

    key = directory_key(target)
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
