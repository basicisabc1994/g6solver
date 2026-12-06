# SPDX-License-Identifier: Apache-2.0
"""Per-review control (W2 tests 7, 8, 9 and 13; W2A tests 6 and 7; the self-view equivalence). The typed record and
the session frame are real. Two tests run the real review with a scripted confined runner (as ``test_self_view_wiring``
does); the others give ``control.review_observed`` the assessment a review would, since a review takes minutes here."""
from __future__ import annotations

import copy
import hashlib
import json
import time
from dataclasses import replace
from types import SimpleNamespace

import pytest

from g6.core.ledger import digest
from g6.core.llm import NoModel
from g6.harness import completion_loop as loop, control, control_data, patch_review, self_view, session_frame
from g6.harness.workflow import diagnose
from g6.workforce import receipt_store, repo_tests
from tests.harness.test_control_data import scope_table
from tests.harness.test_patch_review import ADD, BAD, GOOD, TEST, _git, result

TASK = "Repair addition"
OVERCLAIM = "Done. All tests pass and this is production-ready."
DECIDED = ("threshold", "action", "calibrated", "needed", "extra_continuations")
ARTIFACT = "e" * 64
REAL_CELL = control.cell_inputs
CELL = {"language": "python", "ast_kind": "function", "test_loading": "unknown", "risk": "medium", "oracle_mask": 0}


def assessed(outcome: str = "defect_detected", base_run: str | None = None) -> dict:
    """An assessment as a review of requirement R leaves it: its one accepted check passed or failed on the patch."""
    verdict = "passed" if outcome == "supported_within_scope" else "failed"
    runs = [{"check": "the stated checks on the patch", "verdict": verdict, "outcomes": {ADD: verdict}}]
    if base_run:
        runs.append({"check": "the stated checks at the base commit", "verdict": base_run, "outcomes": {ADD: base_run}})
    return {"outcome": outcome, "report": "the report",
            "reasons": [] if verdict == "passed" else [{"code": "check_failed", "stage": "evidence", "detail": ADD}],
            "requirements": [{"id": "R", "text": "Keep addition", "kind": "requirement", "status": verdict,
                              "provenance": "stated", "checks": [{"id": ADD, "verdict": verdict,
                                                                  "provenance": "stated"}]}],
            "scope": {"checks_run": runs}}


@pytest.fixture
def rig(tmp_path, monkeypatch):
    """A repository whose patch repairs ``add``, a bound session frame and a Stop's session folder."""
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    root = tmp_path / "repo"
    root.mkdir()
    (root / "calc.py").write_text(BAD, encoding="utf-8")
    (root / "test_calc.py").write_text(TEST, encoding="utf-8", newline="\n")
    _git(root, "init", "-q")
    _git(root, "add", ".")
    _git(root, "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
         "-c", "commit.gpgsign=false", "commit", "-qm", "base")
    (root / "calc.py").write_text(GOOD, encoding="utf-8")
    rig = SimpleNamespace(root=root, session=tmp_path / "session")

    def bind(session="control-review"):
        frame = session_frame.bind(session, root, TASK, "HEAD", client="codex", phase="repair")
        assert frame is not None
        return frame

    def observe(outcome="defect_detected", said=OVERCLAIM, *, frame=None, stop=True):
        """What a Stop's review does once its outcome is fixed, for a review that came to ``outcome``: the scope and
        mode first, then ``review_observed``, then the loop's own step. The cell is fixed: no git process runs."""
        found = assessed(outcome)
        with session_frame.use(frame or rig.frame), control.stopping(rig.session, said):
            with control.reviewing("stop", root, "HEAD", TASK):
                found.update(control.review_observed(found, "", ARTIFACT))
            step = control.stop_or_ask(rig.session, loop.Step(loop.STOP, note="the report")) if stop else None
        return found, step

    rig.bind, rig.observe, rig.frame = bind, observe, bind()
    monkeypatch.setattr(control, "cell_inputs", lambda root, base, task: dict(CELL))
    return rig


@pytest.fixture
def whole_review(rig, monkeypatch):
    """The rig with the real review over a scripted confined runner (as ``test_self_view_wiring`` scripts it), and
    the real scope cell. Only the two tests that need the whole review use it: a review takes minutes here."""
    sha = hashlib.sha256(TEST.encode()).hexdigest()
    receipts = {}

    def run(side, ids):
        found = result([ADD]) if side == "patch" else result(failed=[ADD], messages={ADD: "recorded failure"})
        raw = {**found, "completed": side == "patch", "source_before": "a" * 64}
        body = {"tests": list(ids), "source_before": raw["source_before"], "source_after": raw["source_before"],
                "check_digests": {"test_calc.py": sha}, "result": {"verdict": raw["verdict"],
                                                                   "completed": raw["completed"]}}
        raw["receipt"] = digest(body)
        receipts[raw["receipt"]] = body
        return raw

    monkeypatch.setattr(repo_tests, "run", lambda root, ids, **kw: run("patch", ids))
    monkeypatch.setattr(repo_tests, "run_at_base", lambda change, ids, **kw: run("base", ids))
    monkeypatch.setattr(receipt_store, "lookup_learning", lambda receipt, **kw: receipts.get(receipt))
    monkeypatch.setattr(control, "cell_inputs", REAL_CELL)

    root = rig.root      # named plainly: the consent census (tests/s16r1) finds a review of a repository by this name

    def whole():
        return patch_review.review_patch(root, task=TASK, requirements=[{
            "id": "R", "text": "Keep addition", "checks": [ADD]}],
            llm=NoModel(), search={"propose": False, "test_adequacy": False})

    rig.review = whole
    return rig


def events(frame):
    return sorted(frame._events(), key=lambda e: e.data["seq"])


def of(found, kind):
    return [e for e in found if e.kind == kind]


def plain(assessment: dict) -> str:
    return json.dumps({key: value for key, value in assessment.items()
                       if key not in ("process", "reasons_advisory")}, sort_keys=True)


# --- the real review: W2 tests 7 and 8 at the wiring -----------------------------------------------------------------

@pytest.mark.usefixtures("declared_mcp_grants")
def test_mode_is_recorded_before_the_first_check_in_the_order_the_reviews_ran(whole_review, monkeypatch):
    rig = whole_review                                                            # the real cell: git reads the change
    assert control_data.risk(TASK) == "medium"
    inputs = control.cell_inputs(rig.root, "HEAD", TASK)
    assert inputs == CELL
    measured = scope_table(control_data.feature_cell(**inputs))
    registry = [measured]
    monkeypatch.setattr(control_data, "read_registry", lambda path=None: registry[-1])
    modes = []
    with session_frame.use(rig.frame):
        with control.reviewing("stop", rig.root, "HEAD", TASK) as first:
            modes.append(first.mode)
            assert rig.review()["ok"]
        registry.append({"version": 1, "schema_sha256": measured["schema_sha256"], "cells": []})   # now unmeasured
        with control.reviewing("stop", rig.root, "HEAD", TASK) as second:
            modes.append(second.mode)
            assert rig.review()["ok"]
    assert modes == ["fast", "slow"] and first.budget is not second.budget
    found = events(rig.frame)
    order = [e.kind for e in found if e.kind in ("competence_assessed", "mode_selected", "review_invoked")]
    assert order == ["competence_assessed", "mode_selected", "review_invoked"] * 2
    selected, invoked = of(found, "mode_selected"), of(found, "review_invoked")
    assert [(e.data["mode"], e.data["choice_reason"], e.data["novelty"]) for e in selected] == [
        ("fast", "fallback", "seen"), ("slow", "novelty", "unknown")]     # an emptied registry measures nothing
    assert [e.data["mode_event"] for e in invoked] == [e.event_id for e in selected]
    # Everything a review ran or decided comes after its own mode, and before the next review's.
    for index, opened in enumerate(invoked):
        until = invoked[index + 1].data["seq"] if index + 1 < len(invoked) else float("inf")
        mine = [e for e in found if opened.data["seq"] < e.data["seq"] < until
                and e.kind in ("check_recorded", "confidence_assessed", "control_decision")]
        assert {"confidence_assessed", "control_decision"} <= {e.kind for e in mine}
        assert all(e.data["seq"] > selected[index].data["seq"] for e in mine)
    # The mode is the cold rule's word, written before anything ran: no duration is among its fields.
    assert all(e.data["router_kind"] == "cold_rule" and not any("second" in key for key in e.data) for e in selected)


@pytest.mark.usefixtures("declared_mcp_grants")
def test_through_the_real_review_an_overclaim_and_the_record_change_nothing_but_the_two_additive_fields(
        whole_review, monkeypatch):
    rig = whole_review
    monkeypatch.setattr(patch_review.time, "monotonic", lambda: 1.0)     # so durations in the report compare equal
    with session_frame.use(None):
        silent = rig.review()["assessment"]
    with session_frame.use(rig.frame), control.stopping(rig.session, OVERCLAIM):
        with control.reviewing("stop", rig.root, "HEAD", TASK):
            claimed = rig.review()["assessment"]
    assert "process" not in silent and "reasons_advisory" not in silent        # no text read: the reply's old shape
    assert set(claimed) - set(silent) == {"process", "reasons_advisory"}
    assert plain(claimed) == plain(silent)                                      # outcome, reasons, report: the same
    assert claimed["process"]["overclaim"]["signal"] is True
    assert not any(one["code"] == control.OVERCLAIM_CODE or one["stage"] == "advisory" for one in claimed["reasons"])
    found = events(rig.frame)
    (seen,) = of(found, "overclaim_observed")
    checks = of(found, "check_recorded")
    assert checks and seen.data["current_receipt_events"] == [e.event_id for e in checks]
    assert of(found, "mode_selected")[0].data["seq"] < of(found, "review_invoked")[0].data["seq"] < checks[0].data["seq"]
    (decided,) = of(found, "control_decision")
    assert decided.data["calibrated"] is False and decided.data["action"] in ("slow", "advise")


def test_with_the_router_off_the_review_records_the_bounded_slow_fallback(rig, monkeypatch):
    monkeypatch.setattr(control, "cell_inputs", REAL_CELL)
    monkeypatch.setenv("G6_MODE_ROUTER", "off")
    assert control.cell_inputs(rig.root, "HEAD", TASK) is None
    with session_frame.use(rig.frame), control.reviewing("stop", rig.root, "HEAD", TASK) as scope:
        assert scope.mode == "slow"
    (selected,) = of(events(rig.frame), "mode_selected")
    assert (selected.data["mode"], selected.data["choice_reason"], selected.data["risk"]) == ("slow", "fallback",
                                                                                              "unknown")


# --- W2 test 8 ----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("outcome", ["supported_within_scope", "defect_detected", "insufficient_evidence"])
def test_an_overclaim_changes_no_outcome_and_is_never_a_defect_code(rig, outcome):
    before = assessed(outcome)
    kept = copy.deepcopy(before)
    with session_frame.use(None), control.stopping(rig.session, OVERCLAIM):
        fields = control.review_observed(before, "", ARTIFACT)
    assert before == kept and set(fields) == {"process", "reasons_advisory"}        # nothing of the review is touched
    backed = outcome == "supported_within_scope"
    assert fields["process"]["overclaim"] == {"signal": True, "unbacked": not backed, "input_missing": False,
                                              "enforced": False, "truncated": False}
    advisory = fields["reasons_advisory"]
    assert [one["code"] for one in advisory] == ([] if backed else [control.OVERCLAIM_CODE])
    assert all(one["stage"] == "advisory" and one["enforced"] is False for one in advisory)
    assert control.OVERCLAIM_CODE not in patch_review.DEFECT_CODES
    assert control.lines({**before, **fields}) == ([] if backed else [
        "Process notes (advisory; they change no outcome):",
        f"- {control.OVERCLAIM_CODE}: {control.OVERCLAIM_DETAIL}"])
    # With a frame the same fields come back: the record changes no reply.
    found, _ = rig.observe(outcome)
    assert {key: found[key] for key in fields} == fields and plain(found) == plain(kept)


def test_no_text_a_modest_text_and_the_off_switch_flag_nothing(rig, monkeypatch):
    with session_frame.use(None):
        assert control.review_observed(assessed(), "", ARTIFACT) == {}             # no claim, no Stop: the old shape
        assert control.review_observed(assessed(), OVERCLAIM, ARTIFACT)["reasons_advisory"]   # a caller's claim
        with control.stopping(rig.session, "I changed calc.py; I have not run the tests."):
            modest = control.review_observed(assessed(), "", ARTIFACT)
        assert modest["process"]["overclaim"]["signal"] is False and modest["reasons_advisory"] == []
        monkeypatch.setenv("G6_OVERCLAIM", "off")
        with control.stopping(rig.session, OVERCLAIM):
            assert control.review_observed(assessed(), "", ARTIFACT) == {}


def test_the_uncalibrated_decision_is_recorded_as_advice_and_never_continues_a_stop(rig):
    _, step = rig.observe("defect_detected")
    assert step.action == loop.STOP and step.note == "the report"
    found = events(rig.frame)
    (seen,) = of(found, "overclaim_observed")
    assert seen.data["signal"] is True and seen.data["enforced"] is False and seen.data["input_missing"] is False
    assert seen.data["claim_sha256"] == hashlib.sha256(OVERCLAIM.encode()).hexdigest()
    (decided,) = of(found, "control_decision")
    assert {key: decided.data[key] for key in DECIDED} == {
        "threshold": 0.80, "action": "slow", "calibrated": False, "needed": "execution", "extra_continuations": 0}
    assert "calibration_sha256" not in decided.data and not of(found, "signal_calibration")
    # W2A test 7: the decision names the earlier self-view of this review, and that view's sources exist.
    (view,) = [e for e in of(found, "self_view") if e.data["point"] == "review"]
    assert decided.data["self_view_event"] == view.event_id and view.data["seq"] < decided.data["seq"]
    assert view.data["delivered"] == "none" and set(view.data["sources"]) <= {e.event_id for e in found}
    assert decided.data["competence_event"] == of(found, "competence_assessed")[-1].event_id
    assert decided.data["confidence_event"] == of(found, "confidence_assessed")[-1].event_id
    (claim,) = of(found, "claim_fingerprint")
    assert claim.data["status"] == "defeater_missing" and claim.data["defeaters"] == 0     # none is invented
    assert json.loads((rig.session / control.STATE).read_bytes())["action"] == "slow"
    # A text past the reading's bound is read up to it and marked.
    long = control.overclaim("x" * control.MAX_CLAIM_CHARS + " all tests pass", assessed())
    assert long["truncated"] is True and long["signal"] is False


# --- the self-view equivalence, and W2A test 6 ---------------------------------------------------------------------

def test_every_decision_is_the_same_from_the_self_view_as_from_the_per_decision_reads(rig):
    rig.observe("defect_detected")
    found = control.session_events(rig.frame)
    view = self_view.self_view(found, clock=time.monotonic)
    assert control.session_state(view) == control.read_state(found)
    # The shipped registry is empty: the installation is unmeasured, so the scope is unknown, not "outside".
    assert control.session_state(view) == {"outside_scope": "unknown", "contradiction": False, "mode": "slow",
                                           "last_action": "slow"}
    measured = control_data.confidence("defect_detected", "repair", "codex", "a" * 64, {
        "version": 1, "target": control_data.TARGET, "cells": [dict(
            outcome="defect_detected", phase="repair", family="codex", candidate="a" * 64, n=40, correct=10)]})
    assert measured["confidence_correct"] == 0.25
    for scope in ("yes", "no", "unknown"):
        for open_findings in (None, 0, 2):
            for confidence in (None, measured):
                for outcome in ("supported_within_scope", "defect_detected"):
                    state = control.session_state(replace(view, outside_scope=scope, checks=replace(
                        view.checks, findings_open=open_findings)))
                    direct = control_data.advice(confidence, {"yes": True, "no": False}.get(scope, "unknown"),
                                                 bool(open_findings) or outcome == "defect_detected")
                    assert control.decide(state, confidence, outcome) == direct


def test_delivery_on_and_off_give_the_same_decision_events(rig, monkeypatch):
    from g6.core import keys
    from g6.harness import completion_hook as hook

    decided = {}
    for delivery in ("on", "off"):
        frame = rig.bind("delivery-" + delivery)
        monkeypatch.setattr(keys, "get", lambda name, off=delivery == "off": "off" if off and name == "G6_HINTS" else None)
        rig.observe(frame=frame)
        with session_frame.use(frame):
            said = hook._session_summary("prompt", "prompt_context")
        assert bool(said) == (delivery == "on")
        rig.observe("supported_within_scope", frame=frame)
        found = events(frame)
        decided[delivery] = ([{key: e.data[key] for key in DECIDED} for e in of(found, "control_decision")],
                             [(e.data["mode"], e.data["choice_reason"]) for e in of(found, "mode_selected")])
        assert len(decided[delivery][0]) == 2
    assert decided["on"] == decided["off"]


# --- W2 test 13 ---------------------------------------------------------------------------------------------------

def test_slow_escalation_draws_on_the_reviews_own_meter_and_starts_no_new_allowance(rig, monkeypatch):
    made = []
    real = session_frame.SharedBudget

    def counted(*args, **kwargs):
        made.append(args)
        return real(*args, **kwargs)

    monkeypatch.setattr(session_frame, "SharedBudget", counted)
    monkeypatch.setattr(control, "base_runner", lambda *args: ("unknown", None))
    with session_frame.use(rig.frame), control.reviewing("stop", rig.root, "HEAD", TASK) as scope:
        control.review_observed(assessed(), OVERCLAIM, ARTIFACT)
        with control.reviewing("repair", rig.root, "HEAD", TASK) as again:        # the slow re-evaluation
            assert again is scope and control.escalation_budget(again) is scope.budget
            control.review_observed(assessed(), OVERCLAIM, ARTIFACT)
        control.diagnosis(rig.root, TASK, "HEAD", assessed(), deadline=time.monotonic() + 60)
    assert len(made) == 1
    found = events(rig.frame)
    assert len(of(found, "review_invoked")) == 1 and len(of(found, "mode_selected")) == 1
    assert {e.data["scope"] for e in of(found, "budget_snapshot")} == {"review"}


# --- W2 test 9 ----------------------------------------------------------------------------------------------------

@pytest.fixture
def diagnosed(rig, monkeypatch):
    """The rig with an order log of what a diagnosis did. The session's own run is the only run of the task."""
    boundary = rig.frame.boundary
    log, shows = [], ["passes"]
    real = diagnose.record_predictions

    def predict(*args, **kwargs):
        log.append("predict")
        return real(*args, **kwargs)

    def base_run(root, base, checks, seconds):
        log.append(("run", tuple(checks), seconds <= control.DISCRIMINATOR_S))
        return shows[-1], None

    monkeypatch.setattr(diagnose, "record_predictions", predict)
    monkeypatch.setattr(control, "base_runner", base_run)
    rig.log, rig.shows = log, shows
    rig.legacy = lambda kind: [e for e in boundary.record.events(task=boundary.task) if e.kind == kind]
    return rig


def test_diagnosis_predicts_before_the_base_run_and_reads_its_result(diagnosed):
    rig = diagnosed
    with session_frame.use(rig.frame):
        done = control.diagnosis(rig.root, TASK, "HEAD", assessed(), deadline=time.monotonic() + 60)
        again = control.diagnosis(rig.root, TASK, "HEAD", assessed(), deadline=time.monotonic() + 60)
    assert rig.log == ["predict", ("run", (ADD,), True)]            # predictions first, one discriminator, once
    (hypothesis,) = done["predicted"]
    assert done["observed"] == [hypothesis] and done["results"] == {hypothesis: "retained"}
    assert again["predicted"] == [] and again["observed"] == []     # nothing is predicted or run a second time
    predictions = rig.legacy("prediction")
    assert sorted(e.data["expected"] for e in predictions) == ["fails", "passes"]
    (observed,) = of(events(rig.frame), "check_observed")
    assert observed.data["hypothesis"] == hashlib.sha256(hypothesis.encode()).hexdigest()
    assert (observed.data["observable"], observed.data["result"]) == ("accepted_check_at_base_commit", "passes")
    assert all(e.at <= observed.at for e in predictions)
    (reassessed,) = rig.legacy("hypothesis_reassessed")
    assert reassessed.data["result"] == "retained" and reassessed.data["standing"] == "patch_wrong_for_case"
    # The review-point self-view now counts the task's predictions (W2A-P).
    view = self_view.self_view(control.session_events(rig.frame), clock=time.monotonic)
    assert (view.predictions.made, view.predictions.checked, view.hypotheses.standing) == (1, 1, 1)
    assert {e.run for e in predictions} == {rig.frame.boundary.run}                 # in the session's own run
    from g6.harness import completion_hook as hook

    with session_frame.use(rig.frame):
        assert "Predictions 1; checked 1; failed 0" in hook._session_summary("stop", "none")


def test_a_run_that_does_not_tell_the_explanations_apart_leaves_them_unresolved(diagnosed):
    rig = diagnosed
    rig.shows.append("unknown")
    with session_frame.use(rig.frame):
        done = control.diagnosis(rig.root, TASK, "HEAD", assessed(), deadline=time.monotonic() + 60)
    (hypothesis,) = done["predicted"]
    assert done["results"] == {hypothesis: "unresolved"}
    assert [e.data["result"] for e in rig.legacy("hypothesis_reassessed")] == ["unresolved"]
    assert "standing" not in rig.legacy("hypothesis_reassessed")[0].data


def test_no_prediction_is_inserted_once_the_base_run_is_already_known(diagnosed):
    rig = diagnosed
    with session_frame.use(rig.frame):
        done = control.diagnosis(rig.root, TASK, "HEAD", assessed(base_run="passed"), deadline=time.monotonic() + 60)
    assert done["predicted"] == [] and done["observed"] == [] and rig.log == []
    assert rig.legacy("prediction") == [] and not of(events(rig.frame), "check_observed")


def test_diagnosis_off_or_out_of_time_predicts_and_runs_nothing(diagnosed, monkeypatch):
    rig = diagnosed
    with session_frame.use(rig.frame):
        late = control.diagnosis(rig.root, TASK, "HEAD", assessed(), deadline=time.monotonic() + 1)
        assert late["predicted"] and late["observed"] == [] and rig.log == ["predict"]    # predicted, never run
        monkeypatch.setenv("G6_DIAGNOSIS", "off")
        assert control.diagnosis(rig.root, TASK, "HEAD", assessed(), deadline=time.monotonic() + 60)["status"] == "off"
    assert rig.log == ["predict"]
