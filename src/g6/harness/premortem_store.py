# SPDX-License-Identifier: Apache-2.0
"""Exact-task premortem proposals for the Stop review, never confirmed standards.

The retained payload carries the existing source custody and byte digest. A damaged
or missing proposal admits nothing; ordinary MCP reviews never read this store.
Hook task identity is the prompt with surrounding whitespace trimmed, shared by confirmation and this store.
"""
from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

from g6.core import cloud_consent as cloud
from g6.core.component_process import ContainmentFailure, ExecutionInterrupted
from g6.core.decoder_limits import json_value
from g6.core.storage import state_path
from g6.harness.question_store import task_identity
from g6.harness.verification_search import intent_contract
from g6.intent_engine.schema import IntentContract
from g6.workforce.receipt_store import _locked

LETS_THROUGH = (ExecutionInterrupted, ContainmentFailure)


class ProposalIntent(IntentContract):
    """Python-only custody marker; JSON contracts cannot grant themselves this type."""


def _path(root: Path, task: str) -> Path:
    return state_path("premortems", task_identity(root, task) + ".json")


def save(root: Path, task: str, contract: IntentContract) -> None:
    path = _path(root, task)
    body = {"task": task_identity(root, task), "intent": contract.model_dump(mode="json"),
            "sources": [asdict(source) for source in cloud.boundary_sources(carried=cloud.prompt_sources())]}
    raw = json.dumps(body).encode("utf-8")
    if len(raw) > 1024 * 1024:
        raise ValueError("premortem proposal exceeds the 1 MiB retention limit")
    with _locked(path):
        cloud.write_retained(path, raw)


def load(root: Path, task: str, *, provider: str = "", disclosures: list[dict] | None = None) -> ProposalIntent | None:
    path = _path(root, task)
    if not path.exists():
        return None
    try:
        with _locked(path):
            if path.stat().st_size > 1024 * 1024:
                raise ValueError("oversized proposal")
            expected = path.with_suffix(".sha256").read_text(encoding="ascii")
            held = json_value(cloud.read_retained(path, expected))
        if held["task"] != task_identity(root, task):
            raise ValueError("another task")
        sources = tuple(cloud.Source(**row) for row in held["sources"]) or (cloud.UNKNOWN,)
        contract = intent_contract(held["intent"])
        if provider:
            # Select optional context before recording it as review input. Use the existing
            # admission rule, including exact negatives and review-purpose grants; this
            # preview grants nothing and the eventual send still takes cloud.admission.
            decisions = cloud._written()
            missing = tuple(dict.fromkeys(source.source_id for source in sources
                if not cloud._basis(decisions, provider, source, (), True)))
            if missing:
                if disclosures is not None:
                    calls = [f'g6_cloud_grant(source="{source}", provider="{provider}")' for source in missing]
                    disclosures.append({"provider": provider, "sources": list(missing), "calls": calls,
                        "message": "A saved premortem was not sent because its source is not shared with the "
                                   f"reviewing provider ({provider}). To include it next time, call "
                                   + "; ".join(calls) + " and let the person answer in the client's dialog."})
                return None
        cloud.record_sources(sources)
        return ProposalIntent.model_validate(contract.model_dump())
    except LETS_THROUGH:
        raise
    except (OSError, ValueError, TypeError, KeyError, RecursionError, MemoryError):
        cloud.record_sources((cloud.UNKNOWN,))
        return None
