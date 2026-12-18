# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Lead rulings for W3b repair 1; execution fixtures use receipts and no model calls."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.cognitive_bridge.metacognition import EvaluatedTrial, ProblemSignature
from g6.core import selector
from g6.core.ledger import digest
from g6.harness import outcome_history as h
from g6.harness import review_memory as rm
from tests.harness.test_learning_intake import CLAMP, check, rig  # noqa: F401

CONTEXT = ProblemSignature("software_engineering", "bug_fix", "patch", 1, 100)


def test_ranking_cannot_drop_a_check_when_its_guarded_symbol_disappears(monkeypatch):
    """Exercise retrieval without a temporary home: missing symbols are activity metadata, not a veto."""
    module = "src/g6/core/selector.py"
    row = {"repository_id": "a" * 64, "classification": "counterexample", "finding": "R",
           "modules": [module], "check": {"file": "test_clamp_kept.py", "source": CLAMP,
                                          "test": "test_clamp", "sha256": digest(CLAMP)},
           "custody": {"symbols": [{"key": "b" * 64, "module": module, "qualname": "clamp",
                                    "signature": "c" * 64}]}}
    monkeypatch.setattr(h, "learning_reason", lambda: "")
    monkeypatch.setattr(h, "read", lambda root: h.History(rows=(row,)))
    monkeypatch.setattr(rm._Tree, "defined", lambda self, name: {})
    change = SimpleNamespace(repo=Path.cwd(), files=[module])
    checks, origins, skipped = h.retained_checks(change, "R")
    assert len(checks) == 1, skipped
    assert skipped == []
    activity = origins[checks[0].id].about
    assert activity["missing_symbols"] == [module + "::clamp"]


@pytest.mark.parametrize("removed", ["symbol", "module"])
def test_removed_guard_is_rerun_and_its_receipt_counts(rig, removed):
    rig.outcomes[(CLAMP, False)] = "failed"
    rig.review([check("c-clamp", "test_clamp_kept.py", CLAMP, test="test_clamp")], files=("other.py",))
    if removed == "symbol":
        (rig.repo / "other.py").write_text("def clamp_v2(value):\n    return value\n", encoding="utf-8")
    else:
        (rig.repo / "other.py").unlink()
    start = len(rig.events)
    done = rig.review(files=("other.py",))
    assert len(done.retained) == 1, done.retained.skipped
    [activity] = done.search.activities
    assert activity["missing_symbols"] == ["other.py::clamp"]
    assert activity["result"] == "counterexample"
    assert [r["on"] for r in activity["runs"]] == ["base commit", "patch"]
    [reused] = [e.data for e in rig.events[start:] if e.kind == "memory_reused"]
    assert (reused["complete"], reused["result"]) == (True, "finding")
    [cost] = [e.data for e in rig.events[start:] if e.kind == "memory_cost"]
    assert (cost["distinct_executed"], cost["reused_findings"]) == (1, 1)
    # The replay's custody can no longer resolve the symbol. Its parent still names the guard.
    again = rig.review(files=("other.py",))
    assert again.search.activities[0]["missing_symbols"] == ["other.py::clamp"]


def test_a_missing_original_test_file_stays_stale_after_a_replay(monkeypatch):
    module = "src/g6/core/selector.py"
    first = {"classification": "counterexample", "finding": "R", "origin": "stated", "modules": [module],
             "check": {"file": "test_missing_original.py", "source": CLAMP, "test": "test_clamp",
                       "sha256": digest(CLAMP)}}
    replay = {**first, "origin": "retained", "custody": {"parent_row": digest(first)}}
    history = h.History(rows=(first, replay), root=Path.cwd())
    monkeypatch.setattr(h, "learning_reason", lambda: "")
    monkeypatch.setattr(h, "read", lambda root: history)
    checks, origins, skipped = h.retained_checks(SimpleNamespace(repo=Path.cwd(), files=[module]), "R")
    assert checks == [] and origins == {}
    assert skipped[0]["result"] == "stale"
    assert skipped[0]["reason"] == "test file gone: test_missing_original.py"
    assert history.learned()["stale_checks"] == 1


def mode_trials(pairs, *, fast_only=0, slow_only=0):
    found = []
    for variant in selector.mode_variants():
        cases = [f"pair-{i}" for i in range(pairs)]
        cases += [f"{variant.id}-only-{i}" for i in range(fast_only if variant.id == "fast" else slow_only)]
        for case in cases:
            found.append(EvaluatedTrial(digest(["trial", case, variant.id]), case, "tuning", CONTEXT.domain,
                                        CONTEXT.uncertainty, CONTEXT.claim_kind, variant.id, True,
                                        variant.estimated_cost, "tuning-harness", digest(["truth", case]),
                                        variant_digest=variant.definition_digest))
    return found


@pytest.mark.parametrize("pairs,fast_only,slow_only", [(0, 1, 1), (0, 30, 30), (1, 30, 30), (29, 1, 1)])
def test_policy_needs_the_acceptance_floor_of_paired_cases(pairs, fast_only, slow_only):
    assert selector.fit_mode_policy(mode_trials(pairs, fast_only=fast_only, slow_only=slow_only), CONTEXT,
                                    admit_trial=lambda t: True) is None


def test_policy_uses_only_paired_admitted_trials_for_its_fit_and_digest():
    paired = mode_trials(30)
    policy = selector.fit_mode_policy(paired, CONTEXT, admit_trial=lambda t: True)
    assert policy is not None and policy["trials"] == 60
    mixed = mode_trials(30, fast_only=1, slow_only=1)
    assert selector.fit_mode_policy(mixed, CONTEXT, admit_trial=lambda t: True) == policy
    assert selector.fit_mode_policy(list(reversed(mixed)), CONTEXT, admit_trial=lambda t: True) == policy
    assert selector.fit_mode_policy(paired, CONTEXT,
                                    admit_trial=lambda t: not (t.case_id == "pair-0" and t.variant_id == "slow")) is None


def test_repeated_pairs_do_not_fill_the_distinct_case_floor():
    trials = mode_trials(1)
    repeats = [EvaluatedTrial(**{**{name: getattr(t, name) for name in t.__dataclass_fields__},
                                "trial_id": digest([t.trial_id, i])}) for i in range(30) for t in trials]
    assert selector.fit_mode_policy(repeats, CONTEXT, admit_trial=lambda t: True) is None


@pytest.mark.parametrize("field,value", [("cohort_id", "other"), ("oracle_digest", "f" * 64),
                                        ("domain", "other"), ("variant_digest", "f" * 64), ("split", "shadow")])
def test_policy_does_not_pair_different_case_custody(field, value):
    trials = mode_trials(30)
    # The record API is frozen; construct another independently admitted trial with different custody.
    first = next(t for t in trials if t.case_id == "pair-0" and t.variant_id == "slow")
    changed = EvaluatedTrial(**{**{name: getattr(first, name) for name in first.__dataclass_fields__}, field: value})
    trials = [changed if t.trial_id == first.trial_id else t for t in trials]
    assert selector.fit_mode_policy(trials, CONTEXT, admit_trial=lambda t: True) is None
