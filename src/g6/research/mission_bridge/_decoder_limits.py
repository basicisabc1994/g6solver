# SPDX-License-Identifier: Apache-2.0
# Generated from src/g6/_decoder_limits.py; run tools/sync_decoder_limits.py --write.
# SPDX-License-Identifier: Apache-2.0
"""A JSON record past the decoder's limits, or not in its expected shape: unreadable, never passed over for another.

``json.loads`` raises ``RecursionError`` on a record nested too deeply, ``MemoryError`` on one too large, and a plain
``ValueError`` on an integer longer than the interpreter converts (``sys.get_int_max_str_digits``). Most of G6's readers
turn these into ``json.JSONDecodeError``, so that the module's own refusal of malformed input handles them. A reader
whose malformed-record handler passes over the record and goes on to another (the result a program printed last, the
latest audit in a log, the first object in a model's reply, a stored list a gate reads) must not: the record it could
not read may be the one that decides, and passing over it lets an earlier, older or nested one decide in its place.
Such a reader decodes through :func:`decode`. Its :class:`UndecodableRecord` is a ``ValueError`` but not a
``json.JSONDecodeError``, so the passing-over handler does not catch it, and the reader's caller refuses or abstains.

A record that decodes is not yet readable: :func:`shaped` reads it only when the fields a decision takes are present
with exactly their types (a bool is ``True`` or ``False``, never ``"false"`` or ``0``; an int or a float is never a
bool). A record that is not in its shape is as unknown as one that does not decode.
"""
from __future__ import annotations

import json
import sys
from typing import Any, NamedTuple


def _is_refusal_type(kind: type) -> bool:
    return (issubclass(kind, ValueError)
            and getattr(kind, "__g6_decoder_refusal__", None) == "g6.decoder.refusal.v1")


def is_undecodable_record(error: BaseException) -> bool:
    """Recognize the fixed refusal declaration on a decoder copy's exception type.

    Copies cannot import each other across purity boundaries. Handlers catch
    ``ValueError`` and re-raise unless this predicate (or their existing malformed
    JSON policy) applies. An attribute on an exception instance is insufficient.
    """
    return _is_refusal_type(type(error))


class _RefusalType(type):
    """Keep isinstance/issubclass clients consistent with the handler predicate.

    Python's except matching bypasses these hooks; it must use the predicate.
    """

    def __instancecheck__(cls, instance: Any) -> bool:
        return super().__instancecheck__(instance) or (cls is UndecodableRecord and is_undecodable_record(instance))

    def __subclasscheck__(cls, subclass: type) -> bool:
        return super().__subclasscheck__(subclass) or (cls is UndecodableRecord and _is_refusal_type(subclass))


class UndecodableRecord(ValueError, metaclass=_RefusalType):
    """A JSON record past the decoder's limits (nested too deeply, too large, or an integer too long to convert): no
    other record stands in for it."""

    __g6_decoder_refusal__ = "g6.decoder.refusal.v1"


class _HookRefusal(Exception):
    """A decoder hook's deliberate refusal, retained outside the native decoder's failure translation."""

    def __init__(self, error: ValueError) -> None:
        self.error = error


def _hook(function: Any) -> Any:
    def call(*args: Any) -> Any:
        try:
            return function(*args)
        except ValueError as exc:
            raise _HookRefusal(exc) from None
    return call


def _integer(digits: str) -> int:
    limit = sys.get_int_max_str_digits()
    if limit and len(digits.lstrip("-")) > limit:
        raise UndecodableRecord("a JSON record holds an integer too long to convert")
    return int(digits)


def decode(text: str | bytes | bytearray, *, partial: bool = False, start: int = 0, **options: Any) -> Any:
    """``json.loads(text)``; a record past the decoder's limits raises :class:`UndecodableRecord`, and a malformed one
    ``json.JSONDecodeError`` as before. Only failures inside the decoder are caught here, never a later
    ``ValueError``. Decoder hooks retain their site's policy. A site's own ``parse_int`` replaces the default integer
    conversion (which refuses an integer longer than the interpreter converts); such a hook takes that policy over.
    With ``partial``, return ``(value, end)`` from the object beginning at ``start``, preserving the caller's existing
    raw-decoder semantics."""
    try:
        options = {name: _hook(value) if name in {"parse_int", "parse_float", "parse_constant", "object_hook",
                                                  "object_pairs_hook"}
                   and callable(value) else value for name, value in options.items()}
        options.setdefault("parse_int", _integer)
        if partial:
            return json.JSONDecoder(**options).raw_decode(text, start)
        return json.loads(text, **options)
    except json.JSONDecodeError:
        raise
    except _HookRefusal as exc:
        raise exc.error from None
    except (ValueError, RecursionError, MemoryError) as exc:
        raise UndecodableRecord(f"a JSON record cannot be decoded ({type(exc).__name__})") from None


def json_value(text: str | bytes | bytearray, **options: Any) -> Any:
    """Decode through :func:`decode` for a site's ordinary malformed-JSON refusal.

    Use ``decode`` directly where passing over an unreadable record could let another record decide. This adapter
    retains the existing ``JSONDecodeError`` handlers at sites that refuse or read the input as unknown.
    """
    try:
        return decode(text, **options)
    except ValueError as exc:
        if not is_undecodable_record(exc):
            raise
        raise json.JSONDecodeError("a JSON record cannot be decoded", "", 0) from None


class ListOf(NamedTuple):
    """A list whose every item is of ``item`` (a type or a tuple of types, read as :func:`shaped` reads them)."""

    item: Any

    __g6_decoder_list_of__ = "g6.decoder.list-of.v1"


def _is(value: Any, kind: Any) -> bool:
    if (isinstance(kind, tuple) and len(kind) == 1
            and getattr(type(kind), "__g6_decoder_list_of__", None) == "g6.decoder.list-of.v1"):
        return isinstance(value, list) and all(_is(one, kind.item) for one in value)
    if isinstance(kind, tuple):
        return any(_is(value, one) for one in kind)
    if kind is None or kind is type(None):
        return value is None
    if kind is bool:
        return isinstance(value, bool)
    if kind is int:
        return isinstance(value, int) and not isinstance(value, bool)
    if kind is float:
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    return isinstance(value, kind)


def shaped(record: Any, required: dict[str, Any], optional: dict[str, Any] | None = None) -> bool:
    """Whether ``record`` is a dict holding every ``required`` field, each ``required`` and present ``optional`` field
    of exactly its type: ``bool`` only ``True`` or ``False``; ``int`` never a bool; ``float`` an int or a float, never a
    bool; ``None`` only ``None``; a tuple any of its kinds; :class:`ListOf` a list of that kind. Other fields are not
    read."""
    return (isinstance(record, dict)
            and all(name in record and _is(record[name], kind) for name, kind in required.items())
            and all(name not in record or _is(record[name], kind) for name, kind in (optional or {}).items()))


__all__ = ["ListOf", "UndecodableRecord", "decode", "is_undecodable_record", "json_value", "shaped"]
