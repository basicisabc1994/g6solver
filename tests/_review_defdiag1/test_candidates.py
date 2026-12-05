"""Review candidates, not reproduced here: pytest's owner-only basetemp is denied.

All repository and executor I/O below is synthetic. Save tests write only beneath
pytest's --basetemp, which the review command must place under .review/.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from g6.harness import discriminate, patch_review, verification_search as vs
from g6.mcp import review_reply
from g6.workforce import repo_tests
from tests.harness.test_discriminate import _attributed_stage, _restored_race

pytestmark = pytest.mark.usefixtures("declared_mcp_grants")


def _reply(*, predictions: bool) -> dict:
    assessment = {"outcome": "insufficient_evidence", "report": "synthetic review"}
    if predictions:
        assessment["explanations"] = [discriminate.read(
            discriminate.explanations(copy.deepcopy(discriminate.CHECK["explanations"]), "change"),
            "not_refuted", check="discriminate", requirement="diagnosis", intent="change")]
    return {"ok": True, "completion_state": "qualified-draft", "assessment": assessment}


def _save(monkeypatch, tmp_path: Path, *, predictions: bool) -> dict:
    from g6.core import storage

    monkeypatch.setattr(storage, "state_path", lambda *parts: tmp_path.joinpath(*parts))
    saved = review_reply.save(_reply(predictions=predictions), "review-candidate")
    assert saved is not None, "control: saving the synthetic review must succeed"
    return json.loads(Path(saved).read_text(encoding="utf-8"))


def test_candidate_predictions_do_not_enter_saved_review(monkeypatch, tmp_path):
    """Candidate P1: excluding a ProposedCheck field does not exclude reply predictions."""
    saved = _save(monkeypatch, tmp_path, predictions=True)
    assert '"predicts"' not in json.dumps(saved), "request-local predictions persisted in the saved review"


def test_control_plain_review_is_saved_without_predictions(monkeypatch, tmp_path):
    saved = _save(monkeypatch, tmp_path, predictions=False)
    assert saved == _reply(predictions=False)
    assert '"predicts"' not in json.dumps(saved)


def _protected(reply: dict) -> dict:
    assessment = reply["assessment"]
    return {"completion_state": reply["completion_state"],
            "reliability_label": reply["reliability_label"],
            "warning_card": reply["warning_card"], "gate": reply["gate"],
            **{key: assessment[key] for key in ("outcome", "reasons", "requirements", "card")}}


def _compare_predictions(monkeypatch, *, raced: bool):
    args, race, _, _, _, _ = _restored_race(monkeypatch)
    # Keep the collector out of a fixture that records actual check executions.
    monkeypatch.setattr(repo_tests, "collect", lambda *a, **kw: {"status": "uncertain", "reason": "synthetic"})
    race[0] = raced
    plain = copy.deepcopy(args)
    del plain["proposed_checks"][0]["explanations"]
    return patch_review.review_patch(**plain), patch_review.review_patch(**args)


def test_candidate_prediction_presence_does_not_change_card_or_reasons_on_copy_race(monkeypatch):
    """Candidate P2: diagnosis-only binding must not change ordinary assessment."""
    plain, predicted = _compare_predictions(monkeypatch, raced=True)
    assert _protected(predicted) == _protected(plain)


def test_control_prediction_presence_preserves_clean_assessment(monkeypatch):
    plain, predicted = _compare_predictions(monkeypatch, raced=False)
    assert _protected(predicted) == _protected(plain)
    assert predicted["assessment"]["explanations"][0]["consistent_with"] == ["check_stale_or_wrong"]


def _unlisted_capture(monkeypatch, *, raced: bool):
    """A clean tracked dependency is absent from the sparse snapshot.

    Its transient bytes are held by both the full manifest and copy, while each
    sparse snapshot sees the restored tree. Only marker.py is the real change.
    bind_execution, _run_check, search and the full assessment adapter are real.
    """
    real_bind, real_manifest = vs.bind_execution, vs._copy_manifest
    args, race, executions, live, reviewed, sha = _restored_race(monkeypatch)
    reviewed["marker.py"] = sha("new\n")
    live.update(reviewed)
    sparse = {"marker.py": reviewed["marker.py"]}
    root = Path(args["repo"])
    change = repo_tests.Change(root, "HEAD", "a" * 40, "a" * 40,
                              ("marker.py",), {"marker.py": "old\n"}, {"marker.py": "new\n"},
                              ("marker.py",), ())
    monkeypatch.setattr(repo_tests, "change", lambda *a, **kw: change)
    monkeypatch.setattr(repo_tests, "snapshot", lambda *a, **kw: dict(sparse))
    monkeypatch.setattr(patch_review, "_closing", lambda *a, **kw: ({}, [], dict(sparse)))
    monkeypatch.setattr(repo_tests, "collect", lambda *a, **kw: {"status": "uncertain", "reason": "synthetic"})
    monkeypatch.setattr(vs, "bind_execution", real_bind)
    race[0] = raced

    def capture(change, *, deadline, artefact=None, state=None):
        if artefact is not None:
            return real_manifest(change, deadline=deadline, artefact=artefact)
        held = dict(reviewed)
        if state is not None:
            # LEAD NOTE 2026-12-02 (ruling CDD-3): the real capture fills `state` with an independent whole-tree
            # baseline read before the manifest (verification_search._copy_manifest). This replacement capture took
            # `state` and left it empty, so nothing could tell the clean dependency from the raced one. It now holds
            # the reviewed tree; the raced case still differs, because its manifest holds the transient calc.py.
            state.update(reviewed)
        if raced:
            held["calc.py"] = sha("def add(a, b):\n    return a - b\n")
        return held

    monkeypatch.setattr(vs, "_copy_manifest", capture)
    got = patch_review.review_patch(**args)
    assert live == reviewed, "control: the live tree was restored"
    assert not any(r["stage"] == "integrity" for r in got["assessment"]["reasons"])
    assert len(executions) == 1, "control: only the proposed patch check was executed"
    return got["assessment"]["explanations"][0]


def test_candidate_transient_clean_dependency_cannot_decide_a_reading(monkeypatch):
    """Candidate P3: snapshot absence must not authenticate arbitrary manifest bytes."""
    reading = _unlisted_capture(monkeypatch, raced=True)
    assert reading["consistent_with"] == [], reading
    assert {row["reading"] for row in reading["explanations"]} == {"not_decided"}


def test_control_clean_unlisted_dependency_allows_reading(monkeypatch):
    reading = _unlisted_capture(monkeypatch, raced=False)
    assert reading["observed"] == "not_refuted"
    assert reading["consistent_with"] == ["check_stale_or_wrong"]


def test_control_full_adapter_reads_two_admitted_checks_independently(monkeypatch):
    """CDD-1 follow-up: exercise _assess too, rather than construct readings by hand."""
    args, _, _, _, _, _ = _restored_race(monkeypatch)
    monkeypatch.setattr(repo_tests, "collect", lambda *a, **kw: {"status": "uncertain", "reason": "synthetic"})
    first = args["proposed_checks"][0]
    other_source = "def test_other():\n    assert True\n"
    second = {**copy.deepcopy(first), "id": "other", "file": "tests/test_other.py", "source": other_source}
    args["proposed_checks"].append(second)
    stage = _attributed_stage(monkeypatch, {
        first["source"]: {"patch": "failed", "base": "passed"},
        other_source: {"patch": "passed", "base": "passed"}})
    got = patch_review.review_patch(**args)
    assert len(stage.calls) == 4
    assert [row["observed"] for row in got["assessment"]["explanations"]] == [
        "unconfirmed_failure", "not_refuted"]
    assert [row["consistent_with"] for row in got["assessment"]["explanations"]] == [
        ["patch_wrong_for_case"], ["check_stale_or_wrong"]]


@pytest.mark.parametrize("kind", ["same", "unknown", "excess"])
def test_control_invalid_predictions_refused_with_stable_code_before_execution(monkeypatch, kind):
    args, _, executions, _, _, _ = _restored_race(monkeypatch)
    stated = args["proposed_checks"][0]["explanations"]
    if kind == "same":
        stated[1]["predicts"] = stated[0]["predicts"]
    elif kind == "unknown":
        stated[1]["predicts"] = "no_such_classification"
    else:
        stated.extend({**stated[0], "id": f"extra-{i}"} for i in range(3))
    got = patch_review.review_patch(**args)
    assert got["completion_state"] == "blocked-escalated"
    assert got["warning_card"]["code"] == "G6_E_INPUT_VALIDATION"
    assert executions == []
