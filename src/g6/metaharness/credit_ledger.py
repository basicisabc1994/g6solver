# SPDX-License-Identifier: Apache-2.0
"""Host credit history, separate from the replayable project store and run ledger.

Only a new store initializes it. Reads never create or repair history. A checkpoint detects a
missing/truncated tail; unreadable history forfeits credit. Demotion revocation must be durable
before a store demotion is appended, including when a caller uses the store directly.
This has the same trusted-host boundary as confirmation and activation anchors.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from g6.core.decoder_limits import json_value
from g6.core.ledger import ChainLedger, LedgerError, digest


class CreditHistoryUnavailable(LedgerError):
    """A required revocation cannot be persisted; no store demotion may follow."""


def paths(workspace: Path) -> tuple[Path, Path]:
    from g6.metaharness.api import confirmations_path

    confirmation = confirmations_path(workspace)
    ledger = confirmation.parent.parent / "credit" / (confirmation.stem + ".jsonl")
    return ledger, ledger.with_suffix(".head.json")


def _rules(kind: str, ident: str, body: dict, seen: Any) -> list[str]:
    if kind == "initial" and not seen and ident == "initial" and body == {"format": 1}:
        return []
    if ("initial", "initial") not in seen:
        return ["credit history has no initial record"]
    if kind == "proposal" and set(body) == {"summary_digest", "content_digest"}:
        if all(isinstance(v, str) and len(v) == 64 for v in body.values()):
            return []
    if kind == "demotion" and body == {"activation_digest": ident} and len(ident) == 64:
        return []
    return ["invalid credit history record"]


def _open(workspace: Path) -> ChainLedger:
    ledger, checkpoint = paths(workspace)
    head = json_value(checkpoint.read_text(encoding="utf-8"))
    if not isinstance(head, str) or len(head) != 64 or not ledger.is_file():
        raise ValueError("credit history is unavailable")
    try:
        chain = ChainLedger(ledger, expect_head=head, validate=_rules)
        entries = chain.entries()
    except (RecursionError, MemoryError):
        # A record past the decoder limits is malformed JSON to every caller, never a bare refusal of its own.
        raise json.JSONDecodeError("credit history is unavailable", "", 0) from None
    if not entries:
        raise ValueError("credit history is empty")
    return chain


def _checkpoint(workspace: Path, chain: ChainLedger) -> None:
    from g6.metaharness.api import _write_state

    try:
        head = chain.head()
    except (RecursionError, MemoryError):
        # A record past the decoder limits is malformed JSON to every caller, never a bare refusal of its own.
        raise json.JSONDecodeError("credit history is unavailable", "", 0) from None
    _write_state(paths(workspace)[1], head)


def initialize(workspace: Path) -> None:
    """Start history for a genuinely new store; never overwrite any existing host history."""
    try:
        ledger, checkpoint = paths(workspace)
        if ledger.exists() or checkpoint.exists():
            return
        ledger.parent.mkdir(parents=True, exist_ok=True)
        chain = ChainLedger(ledger, validate=_rules)
        chain.append("initial", "initial", {"format": 1})
        _checkpoint(workspace, chain)
    except (OSError, ValueError, TypeError, RecursionError, MemoryError):
        pass  # confirmation may proceed without credit; history() will return None


def record(workspace: Path, kind: str, ident: str, body: dict, *, required: bool = False) -> None:
    """Append before a demotion reaches the store; absence/corruption is never repaired implicitly."""
    try:
        chain = _open(workspace)
        if any(row["kind"] == kind and row["id"] == ident and row["body"] == body for row in chain.entries()):
            return
        chain.append(kind, ident, body)
        _checkpoint(workspace, chain)
    except (OSError, ValueError, TypeError, RecursionError, MemoryError):
        if required:
            raise CreditHistoryUnavailable(
                "demotion credit history could not be recorded; no store demotion was appended") from None


def history(workspace: Path) -> tuple[dict[str, dict], set[str]] | None:
    """None means no approvals can earn credit. A clean empty demotion set requires valid history."""
    try:
        entries = _open(workspace).entries()
        summaries = {row["id"]: row["body"] for row in entries if row["kind"] == "proposal"}
        demoted = {row["body"]["activation_digest"] for row in entries if row["kind"] == "demotion"}
        return summaries, demoted
    except (OSError, ValueError, TypeError, RecursionError, MemoryError):
        return None


def proposal_record(summary: dict, content: dict) -> dict[str, str]:
    """Both complete bodies, including fields a schema rebuilder might otherwise discard."""
    return {"summary_digest": digest(summary), "content_digest": digest(content)}
