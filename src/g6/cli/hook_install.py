# SPDX-License-Identifier: Apache-2.0
"""An opt-in hook edit: insert bytes only, retain rollback outside the client home.

The client adapter owns event/configuration shapes. This module edits JSON objects
and arrays, without serialising the person's existing entries again. Removal
restores prior bytes on a match, otherwise removes only exactly matching groups.

Limit: after a stale receipt is set aside, the new receipt's `before` is the file without G6's older entries, so a
later removal leaves the file without them, not as it was before G6's first install.

Limit: a hard stop between removing the old receipt and writing the new one's last byte loses the old receipt.
Limit: if the cleanup's own removal of a partial file fails, that error is not reported and the partial file stays at the named path; the reply still gives the ruled line with the original error.
Limit: discard and restore act by path name, so a second setup that runs inside the first one's write window can lose its receipt when the first fails.
Limit: after a stop before the write, the ruled {what} text says the file was changed after G6 wrote it, although G6 never wrote it; the ruled wording is kept verbatim.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import shutil
import tempfile
from pathlib import Path

from g6.core.decoder_limits import decode as _decode


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _invalid(value):
    raise ValueError("non-finite JSON value")


class _Decoder:
    """Strict JSON (no duplicate key, no non-finite value) through G6's guarded decoder: a record past the decoder's
    limits is a ``ValueError`` (``UndecodableRecord``), never a ``RecursionError`` or ``MemoryError``."""

    @staticmethod
    def decode(text):
        return _decode(text, object_pairs_hook=_unique, parse_constant=_invalid)

    @staticmethod
    def raw_decode(text, start=0):
        return _decode(text, partial=True, start=start, object_pairs_hook=_unique, parse_constant=_invalid)


DECODER = _Decoder()


class RejectedKeys(ValueError):
    """A well-formed file whose top-level keys Codex rejects in full."""

    def __init__(self, value):
        self.value = value
        self.keys = rejected_keys(value)
        super().__init__(f"top-level key(s) {', '.join(repr(key) for key in self.keys)}; "
                         "Codex rejects the whole file until it is corrected")


def rejected_keys(value: dict) -> tuple[str, ...]:
    return tuple(sorted(value.keys() - {"description", "hooks"}))


def document(data: bytes) -> dict:
    text = data.decode("utf-8-sig")
    result = DECODER.decode(text)
    if not isinstance(result, dict) or ("hooks" in result and not isinstance(result["hooks"], dict)):
        raise ValueError("hook configuration must be a JSON object with a hooks object")
    if any(not isinstance(entries, list) for entries in result.get("hooks", {}).values()):
        raise ValueError("hook events must hold arrays")
    if rejected_keys(result):
        raise RejectedKeys(result)
    return result


def _white(text: str, start: int) -> int:
    return re.compile(r"\s*").match(text, start).end()


def _members(text: str) -> dict[str, tuple[int, int]]:
    """Value spans in an already validated JSON object, relative to its substring."""
    start = _white(text, 0) + 1
    spans = {}
    while text[start := _white(text, start)] != "}":
        key, stop = DECODER.raw_decode(text, start)
        begin = _white(text, _white(text, stop) + 1)  # colon, then value
        _, end = DECODER.raw_decode(text, begin)
        spans[key] = begin, end
        start = _white(text, end)
        if text[start] == ",":
            start += 1
    return spans


def _insert_object(text: str, changes: dict[str, str]) -> str:
    spans = _members(text)
    edits, additions = [], []
    for key, replacement in changes.items():
        if key in spans:
            edits.append((*spans[key], replacement))
        else:
            additions.append(json.dumps(key) + ":" + replacement)
    if additions:
        close = text.rfind("}")
        edits.append((close, close, ("," if spans else "") + ",".join(additions)))
    for begin, end, replacement in sorted(edits, reverse=True):
        text = text[:begin] + replacement + text[end:]
    return text


def _same_value(left, right) -> bool:
    """JSON equality that keeps booleans, integers and floats distinct at every depth."""
    if type(left) is not type(right):
        return False
    if isinstance(left, dict):
        return left.keys() == right.keys() and all(_same_value(value, right[key]) for key, value in left.items())
    if isinstance(left, list):
        return len(left) == len(right) and all(_same_value(a, b) for a, b in zip(left, right))
    return left == right


def merge(data: bytes | None, config: dict) -> bytes:
    """Insert absent entries; every original byte remains in place and order."""
    before = document(data) if data is not None else {}
    if data is None:
        return (json.dumps(config, indent=2) + "\n").encode("utf-8")
    bom = b"\xef\xbb\xbf" if data.startswith(b"\xef\xbb\xbf") else b""
    text = data[len(bom):].decode("utf-8")
    root_spans = _members(text)
    hook_text = text[slice(*root_spans["hooks"])] if "hooks" in root_spans else "{}"
    spans = _members(hook_text)
    changes = {}
    for event, entries in config["hooks"].items():
        earlier = before.get("hooks", {}).get(event, [])
        added = [one for one in entries if not any(_same_value(one, other) for other in earlier)]
        if not added:
            continue
        array = hook_text[slice(*spans[event])] if event in spans else "[]"
        close = array.rfind("]")
        changes[event] = (array[:close] + ("," if earlier else "")
                          + ",".join(json.dumps(one, separators=(",", ":")) for one in added) + array[close:])
    if not changes:
        return data
    return bom + _insert_object(text, {"hooks": _insert_object(hook_text, changes)}).encode("utf-8")


def installed(data: bytes | None, config: dict) -> bool:
    if data is None:
        return False
    return contains(document(data), config)


def subtract(data: bytes, hooks: dict) -> tuple[bytes, dict]:
    """Remove matching array elements and their commas; keep all other bytes in order."""
    before = document(data)
    bom = b"\xef\xbb\xbf" if data.startswith(b"\xef\xbb\xbf") else b""
    text = data[len(bom):].decode("utf-8")
    root = _members(text)
    if "hooks" not in root:
        return data, {}
    offset, end = root["hooks"]
    events = _members(text[offset:end])
    edits, removed = [], {}
    for event, entries in before.get("hooks", {}).items():
        start, end = events[event]
        array = text[offset + start:offset + end]
        spans, commas, at = [], [], _white(array, 1)
        while array[at] != "]":
            value, stop = DECODER.raw_decode(array, at)
            spans.append((at, stop, value))
            at = _white(array, stop)
            if array[at] == ",":
                commas.append(at)
                at = _white(array, at + 1)
        matched = []
        for index, (begin, stop, value) in enumerate(spans):
            if not any(_same_value(value, other) for other in hooks.get(event, [])):
                continue
            removed.setdefault(event, []).append(value)
            matched.append(index)
        runs = []
        for index in matched:
            if runs and index == runs[-1][1] + 1:
                runs[-1] = runs[-1][0], index
            else:
                runs.append((index, index))
        for first, last in runs:
            begin, stop = spans[first][0], spans[last][1]
            if first:
                begin = commas[first - 1]
            elif last < len(spans) - 1:
                stop = commas[last] + 1
            edits.append((offset + start + begin, offset + start + stop))
    merged = []
    for begin, end in sorted(edits):
        if merged and begin <= merged[-1][1]:
            merged[-1] = merged[-1][0], max(end, merged[-1][1])
        else:
            merged.append((begin, end))
    for begin, end in reversed(merged):
        text = text[:begin] + text[end:]
    return bom + text.encode("utf-8"), removed


def peek(target: Path) -> bytes | None:
    """Read for doctor, independently of the checks required before writing."""
    try:
        return target.read_bytes()
    except FileNotFoundError:
        return None


def contains(value: dict, config: dict) -> bool:
    """Whether the parsed bytes hold G6's exact definitions, separately from validity."""
    return all(any(_same_value(one, other) for other in value.get("hooks", {}).get(event, []))
               for event, entries in config["hooks"].items() for one in entries)


def _receipt(target: Path) -> Path:
    from g6.core.storage import state_path

    name = hashlib.sha256(os.path.normcase(str(target.absolute())).encode("utf-8")).hexdigest()
    return state_path("hook_install", name + ".json")


def _receipt_version(receipt: Path) -> tuple[int, int, int, int]:
    status = receipt.lstat()
    return status.st_dev, status.st_ino, status.st_size, status.st_mtime_ns


def _checked(target):
    from g6.cli.setup import _LeftAlone, _read

    # Check ancestors without opening any other client-home file. A linked home
    # cannot redirect this edit into another folder.
    import stat
    for parent in target.parents:
        try:
            status = parent.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(status.st_mode) or getattr(status, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise _LeftAlone("its folder is a link or reparse point")
    return _read(target)


def _replace(target, seen, content, say):
    """Stage in G6_HOME: no temporary or backup file in the client's home."""
    from g6.cli.setup import _LeftAlone, _remove

    if _checked(target) != seen:
        raise _LeftAlone("it changed while setup waited")
    if content is None:
        target.unlink()
        return
    staging = _receipt(target).parent
    staging.mkdir(parents=True, exist_ok=True, mode=0o700)
    name, identity = None, None
    try:
        fd, name = tempfile.mkstemp(dir=staging, prefix=".hook-")
        with os.fdopen(fd, "wb") as stream:
            status = os.fstat(stream.fileno())
            identity = status.st_dev, status.st_ino
            stream.write(content)
        if seen is not None:
            shutil.copymode(target, name)
        target.parent.mkdir(parents=True, exist_ok=True)
        if _checked(target) != seen:
            raise _LeftAlone("it changed while setup waited")
        # Cross-volume replacement refuses; no partial write fallback.
        os.replace(name, target)
        name = None
    finally:
        if name is not None:
            _remove(name, say, identity)


def offer(target: Path, config: dict, ask, say, *, code: str, trust: str, remove: bool = False) -> bool:
    from g6.cli.setup import _LeftAlone, _terminal

    def refused(why):
        say(f"[{code}] G6 left {target} as it was: {why}.")

    def discard():
        try:
            receipt.unlink()
        except OSError as exc:
            say(f"G6 could not remove its installation receipt {receipt} ({type(exc).__name__}); "
                "the next g6 setup sets it aside because it no longer matches the file.")
            return False
        return True

    receipt_restore_failure = ""
    try:
        seen = _checked(target)
        data = seen[2] if seen else None
        receipt = _receipt(target)
        has_receipt = receipt.exists()
        receipt_status = _receipt_version(receipt) if has_receipt else None
        record, held, matches = {}, None, False
        if has_receipt:
            try:
                held = _checked(receipt)
                record = _decode(held[2])
                if not isinstance(record, dict):
                    raise TypeError("receipt must hold an object")
                restored = base64.b64decode(record["before"], validate=True) if record["before"] is not None else None
                matches = data is not None and hashlib.sha256(data).hexdigest() == record["installed_sha256"]
            except (_LeftAlone, OSError, ValueError, KeyError, TypeError):
                record = record if isinstance(record, dict) else {}
                matches = False
        what = "the file is absent" if data is None else "the file was changed after G6 wrote it"
        selected = config
        if remove:
            if matches:
                updated = restored
            else:
                own = {event: list(entries) for event, entries in config["hooks"].items()}
                earlier = record.get("hooks", {})
                if isinstance(earlier, dict):
                    for event, entries in earlier.items():
                        if isinstance(entries, list):
                            own.setdefault(event, []).extend(entries)
                updated, groups = subtract(data, own) if data is not None else (None, {})
                if not groups:
                    if has_receipt:
                        if discard():
                            say(f"[{code}] G6 found none of its hook commands in {target} ({what}); nothing was written. "
                                f"G6 removed its installation receipt {receipt}, which no longer matched the file.")
                    else:
                        refused("none of G6's hook commands are in it")
                    return False
                selected = {"hooks": groups}
        else:
            updated = merge(data, config)
            if updated == data:
                say(f"G6's hook commands are installed in {target}. {trust}")
                return False
            if matches:
                refused(f"an earlier installation receipt exists at {receipt} for other hook commands "
                        "(another Python or other timeouts); run g6 setup --remove-codex-hooks, then "
                        "g6 setup --client codex again")
                return False
            rollback = data
            own = {event: list(entries) for event, entries in config["hooks"].items()}
            earlier = record.get("hooks", {})
            if has_receipt and data is not None and isinstance(earlier, dict):
                earlier = {event: entries for event, entries in earlier.items() if isinstance(entries, list)}
                # Carry ownership forward without restoring old commands on a later rollback.
                rollback, retained = subtract(data, earlier)
                for event, entries in retained.items():
                    known = own.setdefault(event, [])
                    known.extend(one for one in entries if not any(_same_value(one, other) for other in known))
            if has_receipt:
                say(f"G6's installation receipt {receipt} no longer matches {target}: {what}. If you answer yes, "
                    "G6 sets it aside and keeps a new one for this write.")
        shown = json.dumps(selected, indent=2)
        say(f"G6 can {'remove' if remove else 'install'} these hook commands in {target}:\n\n{shown}\n")
        say("G6 keeps rollback bytes in G6_HOME. Removal restores them only while this file matches G6's write.")
        if remove and matches:
            say("Removal will restore these earlier bytes:\n" + (updated.decode("utf-8-sig") if updated else "(file absent)"))
        elif remove:
            why = "the file was changed after G6 wrote it" if has_receipt else "no installation receipt is available"
            say(f"{target} does not match G6's write ({why}); G6 removes only the entries above "
                "and leaves every other byte as it is.")
        if ask is input and not _terminal():
            refused("no terminal is attached to answer; nothing was written")
            return False
        try:
            answer = ask("Write this change? Replacing a file does not keep Windows attributes, access rules or extra "
                         "NTFS data streams. [y/N] ")
        except (EOFError, OSError):
            answer = ""
        if answer.strip().lower() not in ("y", "yes"):
            say(f"Nothing was written to {target}.")
            return False
        if _checked(target) != seen:
            raise _LeftAlone("it changed while setup waited")
        if not remove:
            if has_receipt:
                # A receipt changed during the question belongs to the concurrent writer.
                if _receipt_version(receipt) != receipt_status or (held is not None and _checked(receipt) != held):
                    raise _LeftAlone("its installation receipt changed while setup waited")
                receipt.unlink()
        fd = None
        try:
            if not remove:
                receipt.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                record = {"before": base64.b64encode(rollback).decode("ascii") if rollback is not None else None,
                          "installed_sha256": hashlib.sha256(updated).hexdigest(), "hooks": own}
                fd = os.open(receipt, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
                with os.fdopen(fd, "wb") as stream:
                    stream.write((json.dumps(record) + "\n").encode("utf-8"))
            _replace(target, seen, updated, say)
        except (_LeftAlone, OSError, ValueError, TypeError, KeyError, RecursionError):
            if not remove:
                if fd is not None:
                    discard()
                if has_receipt and held is not None:
                    fd = None
                    try:
                        fd = os.open(receipt, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
                        with os.fdopen(fd, "wb") as stream:
                            stream.write(held[2])
                    except (OSError, ValueError, TypeError):
                        if fd is not None:
                            try:
                                receipt.unlink(missing_ok=True)
                            except OSError:
                                pass
                        receipt_restore_failure = f"; G6's record of its earlier entries could not be put back at {receipt}"
            raise
        say(f"G6's hook commands {'were removed from' if remove else 'were written to'} {target}.")
        if remove:
            if has_receipt:
                discard()
        else:
            say(trust)
        return True
    except RejectedKeys as exc:
        refused(str(exc))
    except (_LeftAlone, OSError, ValueError, TypeError, KeyError, RecursionError) as exc:
        refused((str(exc) if isinstance(exc, _LeftAlone) else f"the hook edit could not finish ({type(exc).__name__})")
                + receipt_restore_failure)
    return False
