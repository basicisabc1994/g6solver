# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Learning retrieval (1.0 wave 3, part W3b): which retained checks a review reruns, in what order, and what counts
as reuse. Same stand-ins as ``test_learning_intake`` (recorded runs with receipts, an in-memory event writer); the
formal case borrows ``test_learning_fu_review2_retention``'s. No confinement is exercised and no model is called."""
from __future__ import annotations

import hashlib
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.core.ledger import digest
from g6.harness import outcome_history as h
from g6.harness import review_memory as rm
from g6.harness import session_frame as sf
from g6.harness import verification_search as vs
from g6.harness.shared_budget import Ceilings, SharedBudget
from tests.harness.test_learning_fu_review2_retention import formal_case, retain, search
from tests.harness.test_learning_intake import ADD, BUG, CALC, CLAMP, OTHER, SCALE, check, rig  # noqa: F401

NOTES = "import json\n\n\ndef test_notes():\n    assert json.dumps(1) == '2'\n"
RESHAPED = BUG.replace("def add(a, b):\n    return a + b\n", "def add(a, b, c=0):\n    return a + b + c\n")


def four_rows(rig):
    """Four retained reproductions, oldest first: by symbol, by module, by structure, and one with no overlap."""
    rig.outcomes.update({(ADD, False): "failed", (CLAMP, False): "failed", (NOTES, False): "failed"})
    (rig.repo / "notes.py").write_text("X = 1\n", encoding="utf-8", newline="\n")
    rig.review([check("c-scale", "test_scale_kept.py", SCALE, test="test_scale")])
    rig.review([check("c-add", "test_add_kept.py", ADD, test="test_add")])
    rig.review([check("c-clamp", "test_clamp_kept.py", CLAMP, test="test_clamp")], files=("other.py",))
    rig.review([check("c-notes", "test_notes_kept.py", NOTES, test="test_notes")], files=("notes.py",))
    # The later change: add's signature is no longer the one its check was recorded against.
    (rig.repo / "calc.py").write_text(RESHAPED, encoding="utf-8", newline="\n")
    return {name: hashlib.sha256(source.encode()).hexdigest() for name, source in
            (("scale", SCALE), ("add", ADD), ("clamp", CLAMP), ("notes", NOTES))}


def test_exact_symbols_come_before_module_structure_and_recency(rig):
    """W3 test 3. Recency alone would put the newest row first; a name-only match would rank ``add`` as a symbol."""
    sha = four_rows(rig)
    change = rig.change(("calc.py",))
    with sf.use(rig.frame):
        ranked = rm.rank(h.read(rig.repo), change)
        again = rm.rank(h.read(rig.repo), change)
    assert [(item["row"]["check"]["sha256"], item["match"]) for item in ranked] == [
        (sha["scale"], "symbol"), (sha["add"], "module"), (sha["clamp"], "structure"), (sha["notes"], "none")]
    assert [item["digest"] for item in ranked] == [item["digest"] for item in again]
    assert 0 < ranked[2]["score"] <= 1 and ranked[3]["score"] == 0

    events = len(rig.events)
    done = rig.review()
    assert [one.source for one in done.retained] == [SCALE, ADD, CLAMP, NOTES]
    retrieved = [e.data for e in rig.events[events:] if e.kind == "memory_retrieved"]
    assert [(e["rank"], e["match"], e["admitted"], e["reason"]) for e in retrieved] == [
        (0, "symbol", True, "matched"), (1, "module", True, "matched"), (2, "structure", True, "matched"),
        (3, "none", True, "matched")]
    assert {e["scope_id"] for e in retrieved} == {rm.scope_id()}
    assert all(e["entry_sha256"] == item["digest"] for e, item in zip(retrieved, ranked))


def test_rows_of_one_class_tie_by_recency_then_digest(rig):
    rig.outcomes[(ADD, False)] = "failed"
    rig.review([check("c-scale", "test_scale_kept.py", SCALE, test="test_scale")])
    rig.review([check("c-add", "test_add_kept.py", ADD, test="test_add")])
    with sf.use(rig.frame):
        ranked = rm.rank(h.read(rig.repo), rig.change())
    assert [(item["row"]["check"]["source"], item["match"]) for item in ranked] == [(ADD, "symbol"),
                                                                                    (SCALE, "symbol")]


def test_a_check_whose_symbols_are_gone_is_stale_and_is_not_run(rig):
    rig.outcomes[(CLAMP, False)] = "failed"
    rig.review([check("c-clamp", "test_clamp_kept.py", CLAMP, test="test_clamp")], files=("other.py",))
    (rig.repo / "other.py").write_text("def bound(value):\n    return value\n", encoding="utf-8", newline="\n")
    runs = len(rig.runs)
    done = rig.review(files=("other.py",))
    # LEAD NOTE 2026-12-09 (w3b repair 2, ruling 1; repair 1 note 1 accepted): an absent guarded symbol never makes a
    # retained check stale by itself. The check is rerun within budget and its activity names what is absent.
    assert len(done.retained) == 1 and len(rig.runs) > runs, done.retained.skipped
    assert done.search.activities[0]["missing_symbols"] == ["other.py::clamp"]


def test_reuse_counts_only_a_completed_current_receipt(rig):
    """W3 test 4. An attempt is not an execution: without this run's own receipt nothing is counted as reused."""
    rig.review([check("c-scale", "test_scale_kept.py", SCALE, test="test_scale")])

    rig.outcomes[(SCALE, False)] = "no_receipt"
    start = len(rig.events)
    done = rig.review()
    assert done.search.activities[0]["origin"] == "retained" and len(rig.rows()) == 1
    [reused] = [e.data for e in rig.events[start:] if e.kind == "memory_reused"]
    assert (reused["complete"], reused["result"]) == (False, "error")
    [cost] = [e.data for e in rig.events[start:] if e.kind == "memory_cost"]
    assert (cost["distinct_retrieved"], cost["distinct_executed"], cost["reused_findings"]) == (1, 0, 0)
    assert cost["complete"] is False

    del rig.outcomes[(SCALE, False)]
    start = len(rig.events)
    rig.review()
    [reused] = [e.data for e in rig.events[start:] if e.kind == "memory_reused"]
    assert (reused["complete"], reused["result"], reused["origin_task_id"]) == (True, "finding", "a" * 64)
    retrieved = [e for e in rig.events[start:] if e.kind == "memory_retrieved"]
    checked = [e for e in rig.events[start:] if e.kind == "check_recorded" and e.data["side"] == "patch"]
    assert reused["retrieval_event"] == retrieved[0].result.event_id
    assert reused["check_event"] == checked[-1].result.event_id
    [cost] = [e.data for e in rig.events[start:] if e.kind == "memory_cost"]
    assert (cost["distinct_executed"], cost["reused_findings"], cost["repaired_same_check"], cost["new_checks"],
            cost["complete"]) == (1, 1, 0, 0, True)
    newest = rig.rows()[-1]
    assert newest["origin"] == "retained" and newest["custody"]["supersession"] == "replay"
    assert newest["custody"]["parent_row"] == digest(rig.rows()[0])   # a version with its parent; nothing rewritten

    (rig.repo / "calc.py").write_text(CALC, encoding="utf-8", newline="\n")   # the defect is repaired
    start = len(rig.events)
    rig.review()
    [reused] = [e.data for e in rig.events[start:] if e.kind == "memory_reused"]
    assert (reused["complete"], reused["result"]) == (True, "passed")
    [cost] = [e.data for e in rig.events[start:] if e.kind == "memory_cost"]
    assert (cost["reused_findings"], cost["repaired_same_check"]) == (0, 1)
    assert len(rig.failures()) == 1   # the repair is a tally, not another failure


def test_a_retained_formal_check_keeps_its_own_judge(monkeypatch):
    """W3 test 5. The origin's judge is restored and used; the generic pytest reading never stands in for it."""
    monkeypatch.setattr(h, "learning_reason", lambda: "")
    change, check_, placed, origin, mode = formal_case(monkeypatch, intent="change")
    first = search(change, [check_], {check_.id: origin})
    assert first.activities[0]["result"] == "counterexample"
    retain(change, first)

    found = rm.retained(change, None, requirement="R")
    [one] = found
    restored = found.origins[one.id]
    assert restored.label == "retained" and restored.judge is not None
    assert restored.keep_observations is True and restored.patch_only is True
    mode["calls"].clear()
    again = vs.search(change, [one], vs.placements(change.repo, [one]), deadline=vs._clock() + 60,
                      artifact="a" * 64, origins=found.origins, attempts=found.attempts)
    assert again.activities[0]["result"] == "counterexample" and mode["calls"] == [False]   # judged its own way

    monkeypatch.setattr(vs, "classify", lambda *args, **kwargs: pytest.fail("the generic reading judged it"))
    vs.search(change, [one], vs.placements(change.repo, [one]), deadline=vs._clock() + 60, artifact="a" * 64,
              origins=found.origins)


def test_a_formal_row_without_its_judge_is_listed_and_never_run(monkeypatch):
    monkeypatch.setattr(h, "learning_reason", lambda: "")
    source = "def test_kept():\n    assert True\n"
    row = {"classification": "counterexample", "finding": "R", "modules": [], "check": {
        "file": "test_kept.py", "source": source, "test": "test_kept", "sha256": digest(source), "intent": "preserve",
        "template_instance": {"template": "state_invariant.v1", "requirement_id": "R", "intent": "preserve",
                              "bindings": {}}}}
    monkeypatch.setattr(h, "read", lambda root: h.History("c" * 64, (row,)))
    found = rm.retained(SimpleNamespace(repo=Path.cwd(), files=[]), None, requirement="R")
    assert list(found) == [] and found.skipped[0]["reason"] == h.UNJUDGED
    assert [(c["admitted"], c["reason"]) for c in found.candidates] == [(False, "invalid")]


def two_retained(rig):
    rig.outcomes[(ADD, False)] = "failed"
    rig.review([check("c-scale", "test_scale_kept.py", SCALE, test="test_scale")])
    rig.review([check("c-add", "test_add_kept.py", ADD, test="test_add")])


def test_reuse_stops_at_ten_attempts(rig, monkeypatch):
    """W3 test 13. The allowance is asked before every run, so no retained run starts after it is spent."""
    two_retained(rig)
    monkeypatch.setattr(rm, "ATTEMPTS", 3)
    runs, rows = len(rig.runs), len(rig.rows())
    done = rig.review()
    assert len(rig.runs) == runs + 3 and done.retained.attempts.used == 3
    first, second = done.search.activities
    assert first["result"] == "counterexample"
    assert (second["result"], second["reason"]) == ("skipped", "budget")
    assert len(rig.rows()) == rows + 1   # the unfinished check recorded nothing
    assert rm.ATTEMPTS == 3 and h.CAP == 5


def test_reuse_draws_its_runs_from_the_budget_it_is_given(rig):
    """W3 test 13. With the review's meter passed in, reuse spends that meter's runs and its deadline."""
    two_retained(rig)
    change = rig.change()
    now = [0.0]
    with sf.use(rig.frame):
        budget = SharedBudget(Ceilings(300, 10, 3), rig.frame.boundary, clock=lambda: now[0])
        found = rm.retained(change, budget, requirement="R")
        runs = len(rig.runs)
        done = vs.search(change, list(found), vs.placements(change.repo, list(found)), deadline=vs._clock() + 60,
                         artifact="a" * 64, origins=found.origins, attempts=found.attempts)
        rm.after_execution(rig.frame, {"change": change, "search": done, "runs": [], "retrieval": found})
        assert budget.runs == 3 and len(rig.runs) == runs + 3
        assert [a["result"] for a in done.activities] == ["counterexample", "skipped"]

        late = SharedBudget(Ceilings(300, 10, 30), rig.frame.boundary, clock=lambda: now[0])
        now[0] = 301.0   # the review's deadline has passed before reuse begins
        found = rm.retained(change, late, requirement="R")
        runs = len(rig.runs)
        done = vs.search(change, list(found), vs.placements(change.repo, list(found)), deadline=vs._clock() + 60,
                         artifact="a" * 64, origins=found.origins, attempts=found.attempts)
        assert late.runs == 0 and len(rig.runs) == runs
        assert [a["result"] for a in done.activities] == ["skipped", "skipped"]
