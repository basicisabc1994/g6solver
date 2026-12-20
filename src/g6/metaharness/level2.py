# SPDX-License-Identifier: Apache-2.0
"""Level 2: learn which proposer strategy to use (META_HARNESS_PLAN.md Phase 7; CR section C5, Level 2).

A bandit over the strategies a user gives it, credited only by promotions a person approved: a strategy's credit is the
number of its proposals that became an ``activate`` row in the profile store, out of the number it proposed. A
recommendation nobody approved earns nothing, and neither does a demoted version. There is no level 3: nothing here
learns how this credit is computed, and the strategies stay data the user wrote.

The choice is an upper-confidence bound (UCB1) on the approval rate, with untried strategies first; it is deterministic,
so a run can be replayed.
"""
from __future__ import annotations

import json
import math
from collections.abc import Sequence
from typing import Any

from g6.metaharness.propose import Strategy
from g6.metaharness.store import _resolve


def credit(mh: Any) -> dict[str, dict[str, int]]:
    """Per strategy: proposals made, and proposals a person activated (and the monitor has not demoted since)."""
    from g6.core.decoder_limits import json_value
    from g6.core.ledger import digest
    from g6.metaharness.api import confirmations_path, versions_path
    from g6.metaharness import credit_ledger

    proposals = mh.ledger.rows("proposal")
    versions = mh.store.versions()
    history = credit_ledger.history(mh.workspace)
    summaries, revoked = history if history is not None else ({}, set())
    # a demote row names where it moved to; the demoted version is the one the head stood for just before it
    demoted = {_resolve(versions, i - 1)["version"] for i, v in enumerate(versions) if v["kind"] == "demote" and i}
    activated_digests = set()
    project_id = confirmations_path(mh.workspace).stem
    workflow_digest = mh.workflow.digest()
    try:
        recorded = json_value(versions_path(mh.workspace).read_text(encoding="utf-8"))
        anchors = {(row[0], row[1], row[2]) for row in recorded if isinstance(row, list) and len(row) == 3
                   and isinstance(row[0], int) and isinstance(row[1], str) and isinstance(row[2], str)}
    except (OSError, ValueError, TypeError, RecursionError, MemoryError):
        anchors = set()
    for v in versions:
        if (history is not None and v["kind"] == "activate" and v["version"] not in demoted
                and digest(v) not in revoked
                and v.get("project_id") == project_id and v.get("workflow_digest") == workflow_digest
                and mh._approved_here(v["version"])
                and (v["version"], v["profile_digest"], digest(v)) in anchors):
            decision, refused = mh._recorded("decision", v["decision_digest"])
            if (not refused and decision and decision.workflow_digest == workflow_digest
                    and decision.candidate_digest == v["profile_digest"]):
                activated_digests.add(decision.proposal_digest)
    out: dict[str, dict[str, int]] = {}
    for row in proposals:
        entry = out.setdefault(row.get("strategy", "?"), {"proposed": 0, "approved": 0})
        entry["proposed"] += 1
        try:
            content = mh.ledger.get("candidate", row["_id"]) if mh.ledger.has("candidate", row["_id"]) else {}
            summary = mh.ledger.get("proposal", row["_id"])
        except (RecursionError, MemoryError):
            raise json.JSONDecodeError("a JSON record exceeds decoder limits", "", 0) from None
        bound = summaries.get(row["_id"]) == credit_ledger.proposal_record(summary, content)
        entry["approved"] += bound and row["_id"] in activated_digests
    return out


def choose(strategies: Sequence[Strategy], mh: Any) -> Strategy:
    """The strategy to try next: an untried one first, else the highest UCB1 bound on its approval rate."""
    table = credit(mh)
    total = sum(v["proposed"] for v in table.values()) or 1
    best, best_score = strategies[0], -math.inf
    for strategy in strategies:
        row = table.get(strategy.name, {"proposed": 0, "approved": 0})
        if row["proposed"] == 0:
            return strategy
        score = row["approved"] / row["proposed"] + math.sqrt(2 * math.log(total) / row["proposed"])
        if score > best_score:
            best, best_score = strategy, score
    return best
