# SPDX-License-Identifier: Apache-2.0
"""An opt-in hook edit: insert bytes only, retain rollback outside the client home.

The client adapter owns event/configuration shapes. This module edits JSON objects
and arrays, without serialising the person's existing entries again. Removal only
restores the exact prior bytes when the file still matches G6's recorded write.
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


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _invalid(value):
    raise ValueError("non-finite JSON value")


DECODER = json.JSONDecoder(object_pairs_hook=_unique, parse_constant=_invalid)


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
        added = [one for one in entries if one not in earlier]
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


def contains(value: dict, config: dict) -> bool:
    """Whether the parsed bytes hold G6's exact definitions, separately from validity."""
    return all(one in value.get("hooks", {}).get(event, []) for event, entries in config["hooks"].items() for one in entries)


def _receipt(target: Path) -> Path:
    from g6.core.storage import state_path

    name = hashlib.sha256(os.path.normcase(str(target.absolute())).encode("utf-8")).hexdigest()
    return state_path("hook_install", name + ".json")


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
    staging.mkdir(parents=True, exist_ok=True)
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


def offer(target: Path, config: dict, ask, say, *, code: str, trust: str, remove: bool = False) -> None:
    from g6.cli.setup import _LeftAlone, _terminal

    def refused(why):
        say(f"[{code}] G6 left {target} as it was: {why}.")

    try:
        seen = _checked(target)
        data = seen[2] if seen else None
        receipt = _receipt(target)
        if remove:
            if not receipt.exists():
                refused("no G6 installation receipt is available; G6 cannot claim these bytes")
                return
            held = _checked(receipt)
            record = json.loads(held[2])
            if data is None or hashlib.sha256(data).hexdigest() != record["installed_sha256"]:
                refused("the file no longer matches G6's write; removal would replace bytes G6 did not write")
                return
            updated = base64.b64decode(record["before"], validate=True) if record["before"] is not None else None
        else:
            updated = merge(data, config)
            if updated == data:
                say(f"G6's hook commands are installed in {target}. {trust}")
                return
            if receipt.exists():
                refused("an earlier installation receipt exists; remove that installation before updating")
                return
        shown = json.dumps(config, indent=2)
        say(f"G6 can {'remove' if remove else 'install'} these hook commands in {target}:\n\n{shown}\n")
        say("G6 keeps rollback bytes in G6_HOME. Removal restores them only while this file matches G6's write.")
        if remove:
            say("Removal will restore these earlier bytes:\n" + (updated.decode("utf-8-sig") if updated else "(file absent)"))
        if ask is input and not _terminal():
            refused("no terminal is attached to answer; nothing was written")
            return
        try:
            answer = ask("Write this change? Replacing a file does not keep Windows attributes, access rules or extra "
                         "NTFS data streams. [y/N] ")
        except (EOFError, OSError):
            answer = ""
        if answer.strip().lower() not in ("y", "yes"):
            say(f"Nothing was written to {target}.")
            return
        if _checked(target) != seen:
            raise _LeftAlone("it changed while setup waited")
        if not remove:
            receipt.parent.mkdir(parents=True, exist_ok=True)
            record = {"before": base64.b64encode(data).decode("ascii") if data is not None else None,
                      "installed_sha256": hashlib.sha256(updated).hexdigest()}
            with receipt.open("xb") as stream:
                stream.write((json.dumps(record) + "\n").encode("utf-8"))
        _replace(target, seen, updated, say)
        if remove:
            receipt.unlink()
        say(f"G6's hook commands {'were removed from' if remove else 'were written to'} {target}.")
        if not remove:
            say(trust)
    except RejectedKeys as exc:
        refused(str(exc))
    except (_LeftAlone, OSError, ValueError, TypeError, KeyError, RecursionError) as exc:
        refused(str(exc) if isinstance(exc, _LeftAlone) else f"the hook edit could not finish ({type(exc).__name__})")
