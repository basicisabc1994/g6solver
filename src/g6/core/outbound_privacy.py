# SPDX-License-Identifier: Apache-2.0
"""Path privacy for text leaving the process through component replies."""

import os
import re
import stat
from urllib.parse import unquote

_STORAGE_PREFIX = "research scratch storage refused: "
_STORAGE_FALLBACK = _STORAGE_PREFIX + "the file system refused a scratch operation"
_WITHHELD = "[withheld: possible private path]"
# Conservatively include relative paths and drive-relative names, with only
# the absent, plain two-word label exception checked below.
_PATH_TEXT = re.compile(r"[\\/]|(?<!\w)[A-Za-z]:")
_OUTBOUND_FIELD_CHARS = 100_000
_DECODE_ROUNDS = 8


def _plain_slash_label(value: str) -> bool:
    """Allow two alphabetic words only when their relative path is absent.

    Inspect metadata without opening a file or traversing a reparse parent.
    Unavailable metadata stays private; no home lookup is needed.
    """
    if not re.fullmatch(r"[A-Za-z]+/[A-Za-z]+", value):
        return False
    parts = value.split("/")
    if any(part.casefold() in {"home", "user", "users", "root", "profile", "profiles", "userprofile",
                               "con", "prn", "aux", "nul"} for part in parts):
        return False
    try:
        parent = os.lstat(parts[0])
    except FileNotFoundError:
        return True
    except (OSError, ValueError):
        return False
    if (not stat.S_ISDIR(parent.st_mode) or stat.S_ISLNK(parent.st_mode)
            or getattr(parent, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        return False
    try:
        os.lstat(value)
    except FileNotFoundError:
        return True
    except (OSError, ValueError):
        pass
    return False


def outbound_text(value: str) -> str:
    """Scan decoded candidates only; retain original evidence or withhold it.

    Withholding a path-bearing field avoids guessing original byte positions
    across mixed encoding depths, and never changes serialized JSON syntax.
    No home or temporary-folder lookup is needed to serialize an answer.
    """
    fallback = _STORAGE_FALLBACK if value.startswith(_STORAGE_PREFIX) else _WITHHELD
    if len(value) > _OUTBOUND_FIELD_CHARS:
        return fallback
    decoded = value
    for _ in range(_DECODE_ROUNDS):
        if _PATH_TEXT.search(decoded) and not _plain_slash_label(decoded):
            return fallback
        plain = unquote(decoded)
        if plain == decoded:
            return value
        decoded = plain
    return fallback  # Unfinished decoding remains private, including at the cap.


def component_diagnostic_text(value: str) -> str:
    """Withhold path tokens while retaining diagnostic words, codes and HTTP help URLs."""
    fallback = _STORAGE_FALLBACK if value.startswith(_STORAGE_PREFIX) else _WITHHELD
    if len(value) > _OUTBOUND_FIELD_CHARS:
        return fallback

    def token(match: re.Match) -> str:
        original = match.group()
        decoded = original
        for _ in range(_DECODE_ROUNDS):
            plain = unquote(decoded)
            if plain == decoded:
                if decoded.startswith(("http://", "https://")):
                    return original
                if "/" in decoded or "\\" in decoded or decoded.startswith("~") or re.match(r"[A-Za-z]:", decoded):
                    return "[withheld path]"
                return original
            decoded = plain
        return "[withheld path]"  # Unfinished decoding remains private.

    return re.sub(r"[^\s\"'\[\](){}<>=]+", token, value)
