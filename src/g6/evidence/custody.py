# SPDX-License-Identifier: Apache-2.0
"""Evidence custody: whether a run or a checker decision a record cites is one G6 observed itself.

A record names the runs it rests on (its own execution, each control's run and a passing reference) by a receipt id in
G6's host run store and the digest of the bytes the run began on (``RunReference``); a formal record names the exact
checker request (``FormalRequest``). ``resolve`` reads that store and answers the stored observation and its position
there, or None. A missing, forged or edited reference, one for other bytes, a store that cannot be read and a store
that cannot be reached all answer None, so the record reads as caller-declared, never as G6's own run. Ingestion only
reads the store: G6's own runners write it (``g6.workforce.custody_runs``).

The store is reached at run time through the component registry, never by an import: evidence declares no dependency
on workforce, which depends on evidence (owner ruling 2026-11-27, the run-time seam wire-ground set). When the
workforce component, or its ``custody_store``, cannot be reached, custody abstains: nothing resolves.

Limit: the store is a file owned by the same user as G6 (``g6.workforce.receipt_store``'s limit). Custody defends
against records a caller hands in, not against code running as that user, which can write the store itself.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

from g6.core.component_process import ContainmentFailure, ExecutionInterrupted
from g6.core.ledger import digest
from g6.core.registry import get_registry

#: The host store's custody-only schemas (``g6.workforce.receipt_store.RUN_SCHEMA`` and ``CHECKER_SCHEMA``): a run
#: G6 observed, and a decision of G6's formal checker. A test receipt's own ``observed`` part reads as a run.
RUN_SCHEMA = "g6.observed_run/1"
CHECKER_SCHEMA = "g6.checker_run/1"
#: An operator stop and unconfirmed cleanup always reach the caller, never read as "not resolved".
LETS_THROUGH = (ExecutionInterrupted, ContainmentFailure)


@dataclass(frozen=True)
class RunReference:
    """A run in G6's host store: its receipt id, and the digest of the bytes the run began on."""

    receipt_id: str
    artifact_sha256: str


@dataclass(frozen=True)
class FormalRequest:
    """The exact checker question and its subject; empty premise lists remain explicit."""

    statement: str
    checker: str
    version: str
    definitions: tuple[str, ...]
    axioms: tuple[str, ...]
    encoding: str
    subject: str
    standard: str
    predicates: tuple[str, ...]
    check_id: str
    check_sha256: str
    environment_sha256: str

    def __post_init__(self) -> None:
        text = (self.statement, self.checker, self.version, self.encoding, self.subject, self.standard,
                self.check_id, self.check_sha256, self.environment_sha256)
        lists = (self.definitions, self.axioms, self.predicates)
        if (not all(type(value) is str and value.strip() for value in text)
                or not all(type(value) is tuple and all(type(part) is str and part.strip() for part in value)
                           for value in lists) or not self.predicates):
            raise ValueError("a checker request has explicit text fields and tuple premises and predicates")

    @property
    def sha256(self) -> str:
        return digest(asdict(self))


def _host():
    """G6's host run store, resolved at run time through the registry (no declared import of workforce)."""
    store = getattr(get_registry().get_module("workforce"), "custody_store", None)
    if not callable(getattr(store, "held", None)):
        raise TypeError("the workforce component has no custody store")
    return store


def resolve(ref: RunReference | None) -> tuple[dict, int] | None:
    """The stored observation ``ref`` names and its host-store position, or None. No caller ledger is accepted: only
    G6's own store, and only an exact ``RunReference`` whose run began and ended on the bytes it names."""
    if type(ref) is not RunReference or type(ref.receipt_id) is not str or type(ref.artifact_sha256) is not str:
        return None
    try:
        held = _host().held(ref.receipt_id, ref.artifact_sha256)
    except LETS_THROUGH:
        raise
    except Exception:   # an unreachable or unreadable store vouches for nothing
        return None
    if (type(held) is not tuple or len(held) != 2 or type(held[0]) is not dict or type(held[1]) is not int
            or held[0].get("schema") not in (RUN_SCHEMA, CHECKER_SCHEMA)
            or held[0].get("source_after") != ref.artifact_sha256):
        return None
    return held


def run_position(ref: RunReference | None, *, check_id: str, check_sha256: str,
                 environment_sha256: str, result: str, subject: str | None = None) -> int | None:
    """The host-store position of the run ``ref`` names when it observed exactly this check (its code's SHA-256), with
    this result, in this environment and (when ``subject`` is given) on these bytes; else None."""
    held = resolve(ref)
    if held is None or (subject is not None and ref.artifact_sha256 != subject):
        return None
    body, position = held
    checks = body.get("checks")
    if (body.get("environment_sha256") != environment_sha256 or type(checks) is not dict
            or checks.get(check_id) != {"sha256": check_sha256, "result": result}):
        return None
    return position


def checker_matches(request: FormalRequest | None, receipt: str, *, subject: str, standard: str,
                    predicates: tuple[str, ...], check_id: str, check_sha256: str, environment_sha256: str,
                    model_sha256: str, result: str) -> bool:
    """Whether G6's own checker decided exactly ``request`` on ``subject`` with ``result``, by its stored receipt."""
    if type(request) is not FormalRequest or model_sha256 != request.sha256:
        return False
    if (request.subject, request.standard, request.predicates, request.check_id, request.check_sha256,
            request.environment_sha256) != (subject, standard, predicates, check_id, check_sha256, environment_sha256):
        return False
    held = resolve(RunReference(receipt, subject)) if type(receipt) is str else None
    return bool(held and held[0].get("schema") == CHECKER_SCHEMA
                and held[0].get("request") == json_request(request)
                and held[0].get("result") == result and result in ("pass", "fail"))


def json_request(request: FormalRequest) -> dict:
    """A request as its stored receipt holds it: canonical JSON has arrays where the immutable request keeps tuples."""
    return {**asdict(request), "definitions": list(request.definitions), "axioms": list(request.axioms),
            "predicates": list(request.predicates)}


__all__ = ["CHECKER_SCHEMA", "RUN_SCHEMA", "FormalRequest", "RunReference", "checker_matches", "json_request",
           "resolve", "run_position"]
