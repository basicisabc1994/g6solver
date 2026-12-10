# SPDX-License-Identifier: Apache-2.0
"""Filesystem presence probes that never turn unreadable metadata into absence.

Only lstat ENOENT/ENOTDIR means absent. Other errors propagate to the caller's
existing unreadable/refusal boundary; a failed follow-up stat also propagates.
"""
from __future__ import annotations

import errno
import os
import stat
from pathlib import Path


def on_disk(path: Path) -> Path:
    """Use the listed spelling of a Windows name, without resolving links or inventing absence."""
    # Concrete paths need an OS directory lookup; path adapters keep their own
    # spelling and I/O semantics and need not expose a parent directory.
    if os.name != "nt" or not isinstance(path, Path):
        return path
    try:
        return next((entry for entry in path.parent.iterdir()
                     if os.path.normcase(entry.name) == os.path.normcase(path.name)), path)
    except (FileNotFoundError, NotADirectoryError):
        return path


def named(path: str | os.PathLike[str]) -> os.stat_result | None:
    """Metadata for the name itself, including dangling links; None only for explicit absence."""
    try:
        return os.lstat(path)
    except OSError as failure:
        if failure.errno in (errno.ENOENT, errno.ENOTDIR):
            return None
        raise


def exists(path: str | os.PathLike[str]) -> bool:
    return named(path) is not None


def _mode(path: str | os.PathLike[str], *, follow_symlinks: bool) -> int:
    info = named(path)
    if info is None:
        return 0
    if follow_symlinks and (stat.S_ISLNK(info.st_mode)
                           or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        return os.stat(path).st_mode
    return info.st_mode


def is_file(path: str | os.PathLike[str], *, follow_symlinks: bool = True) -> bool:
    return stat.S_ISREG(_mode(path, follow_symlinks=follow_symlinks))


def is_dir(path: str | os.PathLike[str], *, follow_symlinks: bool = True) -> bool:
    return stat.S_ISDIR(_mode(path, follow_symlinks=follow_symlinks))
