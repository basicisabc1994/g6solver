"""Review 1 of W2a (8a8a758d), self_view.py. Tests named test_finding_* fail on this commit for the reason in
their docstring; tests named test_control_* pass. Everything is synthetic, in memory and offline."""
import hashlib
import importlib
import importlib.util
import random
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.core.ledger import digest
from g6.harness.workflow import typed_schema

PROJECT, TASK, RUN, SESSION = "a" * 64, "b" * 64, "c" * 32, "d" * 64
MARKER = "PLANTED_/private/repo/tests/test_secret.py::test_name_CONTENT"


def api():
    return importlib.import_module("g6.harness.self_view")


def _fixture():
    path = Path(__file__).resolve().parents[1] / "workflow" / "w5_contract_fixture.py"
    spec = importlib.util.spec_from_file_location("_review_w2a_fixture", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


FIXTURE = _fixture()


def typed(kind, ident="", **changes):
    """A registry-valid typed row (every required field present), as the record's reader would hand it over."""
    data = FIXTURE.sample(kind)
    data.update(session_id=SESSION, phase="repair")
    data.update(changes)
    return SimpleNamespace(kind=kind, data=data, project=PROJECT, task=TASK, run=RUN,
                           event_id=digest(["review", kind, ident, sorted(data.items(), key=repr).__repr__()]))


def legacy(kind, ident="", **data):
    return SimpleNamespace(kind=kind, data=data, project=PROJECT, task=TASK, run=RUN,
                           event_id=digest(["review-legacy", kind, ident, sorted(data.items()).__repr__()]))


def prediction(hypothesis="b" * 32, **changes):
    data = dict(hypothesis=hypothesis, explanation="patch_wrong_for_case", rule="accepted_check_blocks",
                observable="accepted_check_at_base_commit", expected="passes")
    return legacy("prediction", **(data | changes))


def reassessed(result, hypothesis="b" * 32, ident="", **changes):
    data = dict(hypothesis=hypothesis, result=result)
    if result == "retained":
        data["standing"] = "patch_wrong_for_case"
    if result == "revised":
        data["standing"] = "check_stale_or_wrong"
    return legacy("hypothesis_reassessed", ident, **(data | changes))


def recheck(hypothesis="b" * 32, ident="", **changes):
    """W2b's typed check_observed: hypothesis is SHA-256 of the 32-character id."""
    hashed = hashlib.sha256(hypothesis.encode("utf-8")).hexdigest()
    return typed("check_observed", ident, **(dict(hypothesis=hashed, observable="accepted_check_at_base_commit",
                                                  result="fails") | changes))


REQ, CHECK = "1" * 64, "2" * 64


def complete_record():
    """One session in which every inventory was observed; every typed row passes the registry."""
    inventory = typed("requirement_inventory", count=1, status="complete")
    # LEAD NOTE 2026-11-30 (R-N2, D-18): the fixture's sample gives False for every boolean; a row marked
    # invalid is no longer a requirement, so the complete record's requirement is marked valid.
    requirement = typed("intent_requirement", inventory_event=inventory.event_id, requirement_sha256=REQ, valid=True)
    check = typed("check_recorded", check_sha256=CHECK, side="patch", completed=True, verdict="passed")
    authority = typed("authority_decision", check_sha256=CHECK, requirement_sha256=REQ, disposition="positive",
                      admitted=True, patch_check_event=check.event_id)
    return [typed("session_open"), inventory, requirement, check, authority,
            # LEAD NOTE 2026-11-30 (R-N1, D-18): a retrieval that was not admitted is not counted as retrieved.
            typed("memory_retrieved", check_sha256=CHECK, admitted=True), typed("mode_selected", mode="fast"),
            typed("competence_assessed", outside_scope=False, reason="measured"),
            typed("control_decision", action="advise"),
            typed("budget_snapshot", scope="session", complete=True, max_requests=10, requests=1, max_runs=10,
                  runs=1, max_seconds=100, seconds=1),
            typed("protected_tool", status="observed"), prediction(), reassessed("retained")]


def view(events=(), **kwargs):
    kwargs.setdefault("clock", lambda: 0.0)
    return api().self_view(events, **kwargs)


def summary(one):
    return api().summary(one)


# ---------------------------------------------------------------- the fixture itself

def test_control_fixture_rows_pass_the_registry_and_give_a_complete_view():
    events = complete_record()
    for one in events:
        if "w_version" in one.data:
            assert typed_schema.validate(one.kind, one.data) == (), one.kind
    got = view(events)
    assert got.status == "complete" and got.not_observed == () and got.bounds == ()
    assert got.events_read == len(events)
    assert got.requirements == api().Requirements(1, 1, ())
    # LEAD NOTE 2026-11-30 (R-S1, D-3): the view carries the full unrechecked count beside the capped id list.
    assert got.predictions == api().Predictions(1, 1, 0, (), 0) and got.hypotheses == api().Hypotheses(1, 0)
    assert got.checks == api().Checks(1, 0, 0, None) and got.retained == api().Retained(1, None, None)
    # LEAD NOTE 2026-12-11 (w2b-p2-fu4 r1): L4 leaves mode unknown without an effective review meter.
    assert (got.mode, got.outside_scope, got.action, got.budget) == ("unknown", "no", "advise", "ample")
    # LEAD NOTE 2026-12-11 (w2b-p2-fu4 r1): L4 reports the effective unknown mode in the summary.
    assert summary(got) == (
        "G6's record of this session.\n"
        "Status complete. Requirements 1; checked 1; not established 0.\n"
        "Predictions 1; checked 1; failed 0; unrechecked 0.\n"
        "Checks 1; open 0; repaired 0; repeated unknown.\n"
        "Hypotheses standing 1; refuted 0. Retained retrieved 1; executed unknown; findings unknown.\n"
        "Mode unknown; outside scope no; action advise; budget ample.\n"
        "Not observed: none.")


# ---------------------------------------------------------------- S1: a cut list presented as a count

def _failed(count):
    events = []
    for number in range(count):
        ident = f"{number:032x}"
        events += [prediction(ident), reassessed("revised", ident)]
    return events


def test_finding_s1_summary_gives_the_cap_of_fifty_as_the_unrechecked_count():
    """failed_not_rechecked is cut to 50 ids with no flag, and summary() prints the LENGTH of the cut tuple as the
    count. With 60 failed predictions, none rechecked, the agent is told 'failed 60; unrechecked 50', which reads
    as ten rechecks that never happened. No field says this list was cut (`truncated` describes `sources` only)
    and the status can be complete."""
    got = view([*complete_record(), *_failed(60)])
    assert got.predictions.failed == 60 and got.status == "complete"
    assert len(got.predictions.failed_not_rechecked) == 50
    text = summary(got)
    assert "unrechecked 50" not in text


def test_control_s1_counts_below_the_cap_are_exact():
    assert "failed 50; unrechecked 50." in summary(view(_failed(50)))
    events = _failed(3)
    assert "failed 3; unrechecked 2." in summary(view([*events, recheck(f"{1:032x}")]))
    assert view(_failed(60)).predictions.failed == 60


# ---------------------------------------------------------------- S2: a reassessment whose predictions are elsewhere

def test_finding_s2_a_retired_reassessment_without_its_predictions_reads_as_zero():
    """diagnose writes predictions to the task's latest run when they are made, and the reassessment to the latest
    run when it is made; the view reads ONE run. A `retired` reassessment (diagnose.reassess writes that result
    only when predictions exist) whose predictions are outside the supplied events is rendered as
    'Predictions 0; ... failed 0 ... refuted 0', and both inventories count as observed."""
    got = view([typed("session_open"), reassessed("retired")])
    assert got.predictions.made != 0 and got.predictions.failed != 0 and got.hypotheses.refuted != 0


def test_control_s2_with_its_prediction_the_same_reassessment_counts_and_no_rows_stay_unknown():
    got = view([typed("session_open"), prediction(), reassessed("retired")])
    # LEAD NOTE 2026-11-30 (R-S1, D-3): the view carries the full unrechecked count beside the capped id list.
    assert got.predictions == api().Predictions(1, 1, 1, (prediction().event_id,), 1)
    assert got.hypotheses == api().Hypotheses(0, 1)
    empty = view([typed("session_open")])
    assert empty.predictions == api().Predictions() and "predictions" in empty.not_observed


# ---------------------------------------------------------------- S3: the repeat count after the patch changed

def test_finding_s3_repeat_count_survives_a_newer_observation_that_the_patch_changed():
    """The contract: 'Repeated-unchanged count is the newest recorded loop repeats value'. The reducer skips every
    loop_observed with unchanged_patch=false, so after the patch changes the summary keeps the older
    'repeated 3' for the rest of the session."""
    check = typed("check_recorded", check_sha256=CHECK, completed=True, verdict="passed")
    old = typed("loop_observed", "old", unchanged_patch=True, repeats=3)
    new = typed("loop_observed", "new", unchanged_patch=False, repeats=0)
    assert typed_schema.validate("loop_observed", new.data) == ()
    assert view([check, old, new]).checks.repeated_unchanged != 3


def test_control_s3_newest_unchanged_observation_wins():
    check = typed("check_recorded", check_sha256=CHECK, completed=True, verdict="passed")
    old = typed("loop_observed", "old", unchanged_patch=True, repeats=3)
    assert view([check, old]).checks.repeated_unchanged == 3
    assert view([check, old, typed("loop_observed", "new", unchanged_patch=True, repeats=1)]).checks.repeated_unchanged == 1
    assert view([check]).checks.repeated_unchanged is None


# ---------------------------------------------------------------- S4: a requirement that regressed

def _regression():
    inventory = typed("requirement_inventory", count=1, status="complete")
    # LEAD NOTE 2026-11-30 (R-N2, D-18): as in complete_record.
    requirement = typed("intent_requirement", inventory_event=inventory.event_id, requirement_sha256=REQ, valid=True)
    passed = typed("check_recorded", "pass", check_sha256=CHECK, side="patch", completed=True, verdict="passed")
    positive = typed("authority_decision", "positive", check_sha256=CHECK, requirement_sha256=REQ,
                     disposition="positive", admitted=True, patch_check_event=passed.event_id)
    failed = typed("check_recorded", "fail", check_sha256=CHECK, side="patch", completed=True, verdict="failed")
    finding = typed("authority_decision", "finding", check_sha256=CHECK, requirement_sha256=REQ,
                    disposition="finding", admitted=True, patch_check_event=failed.event_id)
    return [inventory, requirement, passed, positive], [failed, finding]


def test_finding_s4_a_requirement_with_a_newer_open_finding_is_still_listed_as_established():
    """Once one admitted patch-side pass is recorded, the requirement stays established for the session. After a
    later run of the SAME check fails on the patch and an admitted finding is recorded against the SAME
    requirement, the view reports 'not established 0' beside 'open 1'."""
    before, after = _regression()
    got = view([*before, *after])
    assert got.checks.findings_open == 1
    assert got.requirements.not_established == (REQ,)


def test_control_s4_established_before_the_regression_and_never_by_a_base_pass():
    before, after = _regression()
    assert view(before).requirements == api().Requirements(1, 1, ())
    assert view(before[:2]).requirements.not_established == (REQ,)
    before[2].data["side"] = "base"
    assert view(before).requirements.not_established == (REQ,)


# ---------------------------------------------------------------- S5: the delivery fact is rewritten

class Boundary:
    def __init__(self):
        self.calls = []

    def write(self, kind, data):
        reasons = typed_schema.validate(kind, dict(data, w_version=1, session_id=SESSION, seq=0, phase="repair"))
        self.calls.append((kind, dict(data), reasons))
        return ("result", len(self.calls))


def test_finding_s5_a_delivery_with_other_text_is_recorded_as_no_delivery():
    """When the caller reports delivered=prompt_context with text that is not byte-equal to the template (for
    example W2's inventory text and the summary joined, or a newline difference), write() silently changes the
    caller's fact to delivered=none and stores it. The record then says nothing reached the agent's context."""
    boundary, got = Boundary(), view(complete_record())
    api().write(boundary, got, point="prompt", delivered="prompt_context", summary="W2 inventory\n" + summary(got))
    assert not any(data["delivered"] == "none" for _, data, _ in boundary.calls)


def test_control_s5_exact_summary_is_recorded_with_its_digest_and_none_stays_none():
    boundary, got = Boundary(), view(complete_record())
    text = summary(got)
    assert api().write(boundary, got, point="prompt", delivered="prompt_context", summary=text) == ("result", 1)
    kind, data, reasons = boundary.calls[-1]
    assert (kind, reasons, data["delivered"]) == ("self_view", (), "prompt_context")
    assert data["summary_sha256"] == hashlib.sha256(text.encode("utf-8")).hexdigest()
    assert data["summary_chars"] == len(text) and data["view_sha256"] == got.view_sha256
    api().write(boundary, got, point="stop", delivered="none", summary=None)
    kind, data, reasons = boundary.calls[-1]
    assert reasons == () and data["delivered"] == "none" and data["summary_chars"] == 0 and "summary_sha256" not in data
    # LEAD NOTE 2026-11-30 (R-S5, D-8): the writer never rewrites the caller's `delivered`. The exact summary of
    # an unavailable view is stored as the caller states it; text that is not the template is refused.
    unavailable = summary(api().SelfView())
    api().write(boundary, api().SelfView(), point="stop", delivered="stop_reason", summary=unavailable)
    assert boundary.calls[-1][1]["delivered"] == "stop_reason" and boundary.calls[-1][2] == ()
    assert boundary.calls[-1][1]["summary_sha256"] == hashlib.sha256(unavailable.encode("utf-8")).hexdigest()
    assert len(boundary.calls) == 3
    other = "W2 inventory\n" + text
    refused = api().write(boundary, got, point="prompt", delivered="prompt_context", summary=other)
    assert (refused.status, refused.missing) == ("missing", ("field_type",))
    assert len(boundary.calls) == 3


# ---------------------------------------------------------------- C1 (third writer): raises into the caller

@pytest.mark.parametrize("bad_view", [None, "unavailable", {"status": "partial"}], ids=["none", "str", "dict"])
def test_finding_c1_self_view_write_raises_into_the_caller(bad_view):
    """write() dereferences view.view_sha256 with no guard: a value that is not a SelfView raises AttributeError
    into the hook that called it instead of returning a refused result."""
    boundary = Boundary()
    api().write(boundary, bad_view, point="stop", delivered="none", summary=None)      # raises here
    assert len(boundary.calls) <= 1


# ---------------------------------------------------------------- S6: an observation of "unknown" counts as a recheck

def test_finding_s6_a_check_observed_with_result_unknown_clears_the_unrechecked_failure():
    """A later check_observed whose result is the literal `unknown` (the discriminator settled without an
    observation) removes the hypothesis from failed_not_rechecked, as if the failed prediction had been
    rechecked. An absent observation is read as a recheck."""
    own = prediction()
    got = view([own, reassessed("revised"), recheck(result="unknown")])
    assert got.predictions.failed == 1
    assert got.predictions.failed_not_rechecked == (own.event_id,)


def test_control_s6_a_real_result_clears_it_and_other_hypotheses_or_observables_do_not():
    own = prediction()
    assert view([own, reassessed("revised"), recheck(result="passes")]).predictions.failed_not_rechecked == ()
    assert view([own, recheck(result="passes"), reassessed("revised")]).predictions.failed_not_rechecked == (own.event_id,)
    assert view([own, reassessed("revised"), recheck("c" * 32)]).predictions.failed_not_rechecked == (own.event_id,)
    other = recheck(observable="next_review_after_answer")
    assert view([own, reassessed("revised"), other]).predictions.failed_not_rechecked == (own.event_id,)


# ---------------------------------------------------------------- S7: the record says facts were omitted

def test_finding_s7_complete_although_the_record_holds_a_storage_limit_marker():
    """The typed writer stores one limit_reached (category storage or events, action partial) when the session's
    bound is hit and refuses ordinary facts from then on. The view does not read it: a session whose record states
    that facts were omitted is still `complete`."""
    marker = typed("limit_reached", category="storage", action="partial", meter_source="g6")
    assert typed_schema.validate("limit_reached", marker.data) == ()
    assert view([*complete_record(), marker]).status == "partial"


def test_control_s7_a_missing_inventory_or_an_incomplete_inventory_is_partial():
    events = complete_record()
    assert view(events).status == "complete"
    for index, one in enumerate(events):
        if one.kind in ("requirement_inventory", "check_recorded", "memory_retrieved", "budget_snapshot",
                        "protected_tool"):
            assert view(events[:index] + events[index + 1:]).status == "partial", one.kind
    events[1].data["status"] = "partial"
    got = view(events)
    assert got.status == "partial" and "requirements" in got.not_observed and got.requirements.not_established is None


# ---------------------------------------------------------------- S8: wrong types

@pytest.mark.parametrize("not_events", ["", b""], ids=["str", "bytes"])
def test_finding_s8_an_empty_string_is_read_as_an_empty_record(not_events):
    """`isinstance(events, Sequence)` admits str and bytes. An empty one is not an error: the result is `partial`
    with events_read=0, the answer for a session with no events, instead of `unavailable`."""
    assert view(not_events).status == "unavailable"


JUNK_EVENTS = [None, 5, 1.5, object(), {"kind": "x"}, {1, 2}, (item for item in ()), "abc", b"abc", range(3),
               [None], [object()], [SimpleNamespace()], [SimpleNamespace(kind="mode_selected")],
               [SimpleNamespace(kind="mode_selected", data=None, event_id="e" * 64, project=PROJECT)],
               [SimpleNamespace(kind=None, data={}, event_id="e" * 64, project=PROJECT)],
               [SimpleNamespace(kind=["mode_selected"], data={"w_version": 1}, event_id="e" * 64, project=PROJECT)],
               [SimpleNamespace(kind="mode_selected", data={"w_version": 1, "mode": ["fast"]}, event_id="e" * 64,
                                project=PROJECT)],
               [SimpleNamespace(kind="mode_selected", data={"w_version": 1}, event_id="E" * 64, project=PROJECT)],
               [SimpleNamespace(kind="mode_selected", data={"w_version": 1}, event_id=None, project=PROJECT)],
               [SimpleNamespace(kind="budget_snapshot", project=PROJECT, event_id="e" * 64,
                                data={"w_version": 1, "scope": "session", "complete": True, "max_requests": 10 ** 400,
                                      "requests": float("nan"), "max_runs": float("inf"), "runs": -1,
                                      "max_seconds": 0, "seconds": 0})],
               [SimpleNamespace(kind="requirement_inventory", project=PROJECT, event_id="e" * 64,
                                data={"w_version": 1, "count": 10 ** 400, "status": MARKER})],
               [SimpleNamespace(kind="authority_decision", project=PROJECT, event_id="e" * 64,
                                data={"w_version": 1, "requirement_sha256": ["x"], "patch_check_event": ["y"]})],
               [SimpleNamespace(kind="check_observed", project=PROJECT, event_id="e" * 64,
                                data={"hypothesis": "b" * 32, "observable": "accepted_check_at_base_commit",
                                      "result": ["x"]})]]


@pytest.mark.parametrize("events", JUNK_EVENTS, ids=[f"junk{n}" for n in range(len(JUNK_EVENTS))])
def test_control_junk_input_never_raises_and_never_gives_complete(events):
    got = view(events)
    assert type(got) is api().SelfView and got.status in ("partial", "unavailable")
    text = summary(got)
    assert text.startswith("G6's record of this session.\n") and len(text) <= 600 and MARKER not in text
    assert MARKER.encode() not in got.canonical_bytes


def _raises(*_):
    raise RuntimeError(MARKER)


@pytest.mark.parametrize("kwargs", [
    dict(history=_raises), dict(history=None), dict(history=5), dict(clock=_raises), dict(clock=lambda: None),
    dict(clock=lambda: "now"), dict(clock=None)], ids=["history_raises", "history_none", "history_int", "clock_raises",
                                                       "clock_none", "clock_str", "no_clock"])
def test_control_broken_history_or_clock_is_unavailable_without_text(kwargs):
    got = view(complete_record(), **kwargs)
    assert got == api().SelfView() and got.status == "unavailable"
    assert MARKER not in summary(got) and MARKER.encode() not in got.canonical_bytes


@pytest.mark.parametrize("junk", [None, 5, "text", [MARKER], {"secret": MARKER}, (item for item in (MARKER,)),
                                  [dict(finding=True)] * 10_000], ids=lambda value: type(value).__name__)
def test_control_history_contents_never_change_the_bytes(junk):
    events = complete_record()
    seen = []
    first = view(events)
    second = view(events, history=lambda repository: (seen.append(repository), junk)[1])
    assert seen == [PROJECT]
    assert first.canonical_bytes == second.canonical_bytes and summary(first) == summary(second)
    assert first.view_sha256 == hashlib.sha256(first.canonical_bytes).hexdigest()


def test_control_mixed_projects_and_mixed_sessions_are_unavailable():
    events = complete_record()
    foreign = typed("hook_observed", "foreign")
    foreign.project = "f" * 64
    assert view([*events, foreign]).status == "unavailable"
    assert view([foreign, *events]).status == "unavailable"
    other = typed("hook_observed", "other", session_id="9" * 64)
    assert view([*events, other]).status == "unavailable"
    assert view([*events, typed("hook_observed", "same")]).status == "complete"


def _budget(**changes):
    data = dict(scope="session", complete=True, max_requests=10, requests=0, max_runs=10, runs=0, max_seconds=100,
                seconds=0)
    return view([typed("budget_snapshot", **(data | changes))]).budget


def test_control_budget_edges_and_incomplete_meters():
    assert _budget() == "ample"
    assert _budget(requests=7) == "ample" and _budget(requests=8) == "low" and _budget(requests=9) == "low"
    assert _budget(seconds=79.9) == "ample" and _budget(seconds=80.0) == "low"
    assert _budget(requests=10) == "exhausted" and _budget(runs=11) == "exhausted"
    assert _budget(max_input_tokens=100, input_tokens=80) == "low"
    assert _budget(max_output_tokens=100, output_tokens=100) == "exhausted"
    assert _budget(complete=False) == "unknown"                 # full meters, but the snapshot says incomplete
    assert _budget(complete=False, requests=10) == "unknown"
    assert _budget(scope="review", requests=10) == "unknown"
    older = typed("budget_snapshot", "older", scope="session", complete=True, max_requests=10, requests=10,
                  max_runs=10, runs=0, max_seconds=100, seconds=0)
    newer = typed("budget_snapshot", "newer", scope="session", complete=True, max_requests=10, requests=1,
                  max_runs=10, runs=0, max_seconds=100, seconds=0)
    assert view([older, newer]).budget == "ample" and view([newer, older]).budget == "exhausted"
    assert view([older, newer]).sources == (newer.event_id,)


def test_control_scope_reads_the_reason_before_the_boolean():
    for reason, outside, expected in (("unknown", False, "unknown"), ("version_mismatch", False, "unknown"),
                                      ("measured", False, "no"), ("unseen", True, "yes"), ("low_sample", True, "yes"),
                                      ("below_threshold", True, "yes")):
        one = typed("competence_assessed", outside_scope=outside, reason=reason)
        assert typed_schema.validate("competence_assessed", one.data) == ()
        assert view([one]).outside_scope == expected, reason


# ---------------------------------------------------------------- bounds

def test_control_only_the_newest_two_thousand_are_read(tmp_path, monkeypatch):
    oldest = typed("budget_snapshot", "oldest", scope="session", complete=True, max_requests=1, requests=1,
                   max_runs=1, runs=1, max_seconds=1, seconds=1)
    filler = [typed("hook_observed", str(n)) for n in range(2000)]
    exact = view([oldest, *filler[:1999]])
    assert exact.events_read == 2000 and exact.bounds == () and exact.budget == "exhausted"
    cut = view([oldest, *filler])
    assert cut.events_read == 2000 and cut.bounds == ("events",) and cut.status == "partial"
    assert cut.budget == "unknown" and oldest.event_id not in cut.sources
    # LEAD NOTE 2026-12-12 (w2b-p2-fu4 r1) completion: newest in-window effective review wins in both orders.
    from g6.harness.session_frame import effective_review_meters
    from g6.harness.shared_budget import FAST_REVIEW, SLOW_REVIEW
    from g6.harness.workflow import record, typed_writer

    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    held = record.ProjectRecord(PROJECT)
    task, session = TASK, SESSION
    run = held.start_run(task, "tool_calls", "n47-current-mode", baseline_sha256="")

    def write(kind, invocation, **data):
        payload = {key: value for key, value in typed(kind, **data).data.items()
                   if key not in typed_schema.COMMON}
        result = typed_writer.append_typed(held, task, run, kind, session_id=session, phase="repair",
                                           invocation_id=invocation, data=payload)
        assert result.status == "written", result
        return next(row for row in held.events(task=task, run=run) if row.event_id == result.event_id)

    entries = {}
    for name, mode, ceilings, invocation in (
            ("outside", "slow", SLOW_REVIEW, "3" * 64),
            ("slow", "slow", SLOW_REVIEW, "1" * 64), ("fast", "fast", FAST_REVIEW, "2" * 64)):
        decision = write("mode_selected", invocation, mode=mode, router_kind="cold_rule", risk="low",
                         novelty="seen", competence_event="f" * 64, choice_reason="fallback")
        meter = write("budget_snapshot", invocation, scope="review", meter_id=digest([name, invocation]),
                      max_seconds=ceilings.seconds, max_requests=ceilings.requests, max_runs=ceilings.runs,
                      requests=0, runs=0, seconds=0, complete=True)
        invoked = write("review_invoked", invocation, checkpoint_sha256="e" * 64, trigger="mcp",
                        budget_event=meter.event_id, mode_event=decision.event_id)
        entries[name] = [decision, meter, invoked]
    effective, status = effective_review_meters(held, task, run)
    assert status is None and {row.event_id for row in effective} == {rows[1].event_id for rows in entries.values()}
    assert view(entries["outside"]).mode == "slow"
    assert view(entries["slow"]).mode == "slow" and view(entries["fast"]).mode == "fast"
    prefix = [*entries["outside"], oldest, *filler]
    for rows, expected in (([*entries["slow"], *entries["fast"]], "fast"),
                           ([*entries["fast"], *entries["slow"]], "slow")):
        got = view([*prefix, *rows])
        assert got.mode == expected
        assert got.events_read == 2000 and got.bounds == ("events",)
        assert all(row.event_id not in got.sources for row in [*entries["outside"], oldest])
        assert rows[-3].event_id in got.sources and rows[-2].event_id in got.sources
    full = [*complete_record(), *filler]
    got = view(full)                        # every inventory row is now outside the window
    assert got.status == "partial" and got.bounds == ("events",) and got.requirements.total is None


def test_control_time_bound_is_named_wherever_the_clock_passes_it():
    events = complete_record()
    seen = set()
    for late_at in range(1, 120):           # the clock reads 0.0 for its first `late_at` calls, then 1.0
        count = [0]

        def clock():
            count[0] += 1
            return 0.0 if count[0] <= late_at else 1.0
        got = api().self_view(events, clock=clock)
        if count[0] <= late_at:             # the call ended before the clock passed the bound
            assert got.status == "complete", late_at
            seen.add("in time")
            continue
        seen.add("late")
        assert got.status == "partial" and "time" in got.bounds, late_at
        assert got.requirements.total is None and got.mode == "unknown"     # nothing half-read is presented
    assert seen == {"in time", "late"}
    backwards = iter([100.0])
    assert api().self_view(events, clock=lambda: next(backwards, 0.0)).status == "complete"
    jump = iter([0.0, 0.0, 5.0])            # late once, then the clock goes back
    got = api().self_view(events, clock=lambda: next(jump, 0.0))
    assert got.status == "partial" and "time" in got.bounds


def test_control_time_that_passes_after_the_last_checkpoint_is_still_named():
    """The clock here advances with the WORK done (reads of event_id), so the bound can be crossed in the tail of
    the reduction, after the last per-event check. The result must not be `complete`."""
    state = {"reads": 0, "late_from": float("inf")}

    class Row:
        def __init__(self, one):
            self.kind, self.data, self.project, self.task, self.run, self._id = (
                one.kind, one.data, one.project, one.task, one.run, one.event_id)

        @property
        def event_id(self):
            state["reads"] += 1
            return self._id

    def clock():
        return 1.0 if state["reads"] >= state["late_from"] else 0.0

    events = [Row(one) for one in complete_record()]
    assert api().self_view(events, clock=clock).status == "complete"
    total = state["reads"]
    state.update(reads=0, late_from=total)          # the very last read of an id crosses the bound
    got = api().self_view(events, clock=clock)
    assert state["reads"] == total
    assert got.status == "partial" and "time" in got.bounds and got.mode == "unknown"


def test_control_two_thousand_heavy_events_fit_the_real_one_second_bound():
    events = []
    for number in range(500):
        sha = f"{number:064x}"
        failed = typed("check_recorded", f"f{number}", check_sha256=sha, side="patch", completed=True, verdict="failed")
        events += [failed, typed("authority_decision", f"a{number}", check_sha256=sha, disposition="finding",
                                 admitted=True, patch_check_event=failed.event_id)]
    for number in range(500):
        ident = f"{number:032x}"
        events += [prediction(ident), reassessed("revised", ident)]
    assert len(events) == 2000
    began = time.perf_counter()
    got = api().self_view(events, clock=time.monotonic)
    elapsed = time.perf_counter() - began
    assert elapsed < 1.0 or "time" in got.bounds
    assert got.checks.findings_open == 500 and got.predictions.failed == 500
    assert len(got.sources) == 50 and got.truncated is True
    assert got.sources == tuple(one.event_id for one in reversed(events[-50:]))


# ---------------------------------------------------------------- leakage

def _variants():
    for kind, fields in typed_schema.REGISTRY.items():
        base = FIXTURE.sample(kind, optional=True)
        for key in fields:
            yield kind, key, {**base, key: MARKER}
        yield kind, "<extra>", {**base, "text": MARKER, "path": MARKER, "name": MARKER, "content": MARKER}
        yield kind, "<all strings>", {key: MARKER if isinstance(value, str) else value for key, value in base.items()}
    for kind, data in (("prediction", prediction().data), ("hypothesis_reassessed", reassessed("revised").data),
                       ("check_observed", dict(hypothesis="b" * 32, observable="accepted_check_at_base_commit",
                                               result="fails"))):
        for key in data:
            yield kind, key, {**data, key: MARKER}
        yield kind, "<extra>", {**data, "text": MARKER, "requirement": MARKER}


def test_control_no_planted_string_reaches_view_summary_or_event():
    checked = 0
    for kind, key, data in _variants():
        planted = SimpleNamespace(kind=kind, data=data, project=PROJECT, task=TASK, run=RUN,
                                  event_id=digest(["planted", kind, key]))
        for events in ([planted], [*complete_record(), planted], [planted, *complete_record()]):
            got = view(events)
            text = summary(got)
            boundary = Boundary()
            api().write(boundary, got, point="stop", delivered="stop_reason", summary=text)
            assert MARKER.encode() not in got.canonical_bytes, (kind, key)
            assert "PLANTED" not in text and "verified" not in text and len(text) <= 600, (kind, key)
            assert "PLANTED" not in repr(boundary.calls) and len(boundary.calls) == 1, (kind, key)
            assert boundary.calls[0][2] == (), (kind, key)
            checked += 1
    assert checked > 2000
    for field in ("kind", "project", "task", "run"):
        events = complete_record()
        for one in events:
            setattr(one, field, MARKER)
        got = view(events)
        assert MARKER.encode() not in got.canonical_bytes and "PLANTED" not in summary(got)


def test_control_forged_views_cannot_put_text_or_length_into_the_summary():
    from dataclasses import replace
    s = api()
    big = 2 ** 53 - 1
    forged = s.SelfView(status=MARKER, mode=MARKER, outside_scope=MARKER, action=MARKER, budget=MARKER,
                        requirements=s.Requirements(MARKER, [MARKER], (MARKER,)),
                        predictions=s.Predictions(-1, True, 1.5, [MARKER]), checks=s.Checks(big + 1, MARKER, None, {}),
                        hypotheses=s.Hypotheses(MARKER, MARKER), retained=s.Retained(MARKER, MARKER, MARKER),
                        not_observed=(MARKER, "requirements"), bounds=(MARKER,), sources=(MARKER,))
    text = summary(forged)
    assert "PLANTED" not in text and len(text) <= 600 and "verified" not in text
    widest = s.SelfView(status="unavailable", requirements=s.Requirements(big, big, ("a" * 64,) * 3000),
                        predictions=s.Predictions(big, big, big, ("a" * 64,) * 3000), checks=s.Checks(big, big, big, big),
                        hypotheses=s.Hypotheses(big, big), retained=s.Retained(big, big, big), mode="slow",
                        outside_scope="yes", action="cannot_complete", budget="exhausted")
    assert len(summary(widest)) <= 600
    for broken in (None, 5, MARKER, object(), replace(forged, requirements=None), replace(forged, not_observed=None)):
        text = summary(broken)
        assert text.startswith("G6's record of this session.\n") and len(text) <= 600 and "PLANTED" not in text


def test_control_seeded_random_records_never_raise_and_stay_closed():
    rng = random.Random(20261130)
    kinds = sorted(typed_schema.REGISTRY)
    pool = ["a" * 64, "b" * 64, CHECK, REQ, MARKER, None, True, False, 0, 1, 3, 2 ** 53, -1, 0.5, float("nan"),
            "fast", "slow", "session", "complete", "passed", "failed", "patch", "finding", "positive", ["x"], {}]
    statuses = set()
    for _ in range(300):
        events = complete_record() if rng.random() < 0.5 else []
        for number in range(rng.randrange(0, 40)):
            kind = rng.choice(kinds)
            data = FIXTURE.sample(kind, optional=rng.random() < 0.5)
            data["session_id"] = SESSION
            for key in list(data):
                if key not in ("w_version", "session_id") and rng.random() < 0.3:
                    data[key] = rng.choice(pool)
            ident = digest(["random", number, rng.random()])
            if events and rng.random() < 0.3:
                for key in ("patch_check_event", "retrieval_event", "check_event", "inventory_event"):
                    if key in data:
                        data[key] = rng.choice(events).event_id
            events.insert(rng.randrange(0, len(events) + 1),
                          SimpleNamespace(kind=kind, data=data, project=PROJECT, task=TASK, run=RUN, event_id=ident))
        got = view(events)
        text = summary(got)
        statuses.add(got.status)
        assert got.status in ("complete", "partial", "unavailable")
        assert "PLANTED" not in text and len(text) <= 600 and MARKER.encode() not in got.canonical_bytes
        assert set(got.sources) <= {one.event_id for one in events} and len(got.sources) <= 50
        assert got.canonical_bytes == view(list(events)).canonical_bytes
    assert statuses == {"complete", "partial", "unavailable"}
