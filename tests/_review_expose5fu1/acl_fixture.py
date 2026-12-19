"""Test-owned ACL fixture helpers: deny ACEs only on folders a test created, always removed."""
import csv
import subprocess


def icacls(*args):
    return subprocess.run(["icacls", *map(str, args)], stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL, timeout=30).returncode


def control_rights():
    identity = subprocess.check_output(["whoami", "/user", "/fo", "csv", "/nh"], text=True, timeout=30)
    sid = next(csv.reader(identity.splitlines()))[1]
    assert sid.startswith("S-1-")
    return f"*{sid}:(RC,WDAC)"


def deny(path, rights, control):
    assert icacls(path, "/grant", control) == 0, "Cannot retain fixture control"
    assert icacls(path, "/deny", "*S-1-1-0:" + rights) == 0, "Cannot deny fixture rights"


def assert_no_deny(path):
    """Inspect ACE types without relying on localized icacls text."""
    import ctypes
    from ctypes import wintypes

    class ACL(ctypes.Structure):
        _fields_ = [("revision", wintypes.BYTE), ("reserved", wintypes.BYTE),
                    ("size", wintypes.WORD), ("count", wintypes.WORD), ("reserved2", wintypes.WORD)]

    security = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    security.GetNamedSecurityInfoW.argtypes = [wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD,
                                              ctypes.c_void_p, ctypes.c_void_p,
                                              ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p,
                                              ctypes.POINTER(ctypes.c_void_p)]
    security.GetNamedSecurityInfoW.restype = wintypes.DWORD
    security.GetAce.argtypes = [ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p)]
    security.GetAce.restype = wintypes.BOOL
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    dacl, descriptor = ctypes.c_void_p(), ctypes.c_void_p()
    result = security.GetNamedSecurityInfoW(str(path), 1, 4, None, None,
                                          ctypes.byref(dacl), None, ctypes.byref(descriptor))
    try:
        assert result == 0, f"Cannot inspect fixture DACL: {result}"
        assert dacl.value
        acl = ctypes.cast(dacl, ctypes.POINTER(ACL)).contents
        for index in range(acl.count):
            ace = ctypes.c_void_p()
            assert security.GetAce(dacl, index, ctypes.byref(ace))
            assert ctypes.c_ubyte.from_address(ace.value).value not in {1, 6, 10, 12}, "DENY ACE remains"
    finally:
        if descriptor.value:
            kernel.LocalFree(descriptor)


def restore(paths, control):
    """Remove every fixture deny ACE (all bodies run), then assert none remains."""
    errors = []
    for path in paths:
        try:
            icacls(path, "/grant", control)
            assert icacls(path, "/remove:d", "*S-1-1-0") == 0, "Cannot remove fixture deny ACE"
            assert_no_deny(path)
        except BaseException as exc:  # keep restoring the rest
            errors.append(exc)
    if errors:
        raise errors[0]
