"""The certificate's single JSON serialization and strict UTF-8 validation."""
from __future__ import annotations

import json
from typing import Any


def canonical_json(value: Any) -> bytes:
    """The format's exact serialization. Callers validate strings before accepting it."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("utf-8")


def strict_utf8(value: Any) -> None:
    """Reject lone surrogates in every string, including nested object keys.

    ASCII escaping alone cannot establish this: it preserves lone surrogates.
    Values at this boundary are JSON trees, with no cycles or custom objects.
    """
    pending = [value]
    while pending:
        item = pending.pop()
        if isinstance(item, str):
            item.encode("utf-8", errors="strict")
        elif isinstance(item, dict):
            pending.extend(item)
            pending.extend(item.values())
        elif isinstance(item, list):
            pending.extend(item)
