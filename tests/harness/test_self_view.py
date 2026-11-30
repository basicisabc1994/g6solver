"""W2A first tests: pure session observations, bounds and content-free summaries."""
import hashlib
import importlib
from types import SimpleNamespace

import pytest

from g6.core.ledger import digest


def api():
    return importlib.import_module("g6.harness.self_view")


def event(kind, **data):
    if kind == "check_recorded":
        data.setdefault("side", "patch")
    if kind not in ("prediction", "hypothesis_reassessed"):
        data = dict(w_version=1, **data)
    return SimpleNamespace(kind=kind, data=data, event_id=digest([kind, data]), project="a" * 64)


def view(events=(), **kwargs):
    return api().self_view(events, clock=lambda: 0.0, **kwargs)


def test_same_record_same_bytes_changed_failed_prediction_changes_view():
    # LEAD NOTE 2026-11-30 (W2A-P2): the fixture is built with diagnose's own writers; a prediction with no
    # reassessment is not a failed prediction (W2A-P point 3). The assertions are unchanged.
    from g6.harness.workflow.diagnose import RULES, Explanation, reassess, record_predictions
    rule = next(one for one in RULES if one.name == "accepted_check_blocks")
    class MemoryRecord:
        project = "a" * 64
        def __init__(self):
            self.rows = [recorded("run_started", origin_kind="review_job")]
        def events(self, *, task):
            return tuple(one for one in self.rows if one.task == task)
        def append(self, one):
            self.rows.append(one)
            return True
    hypothesis = SimpleNamespace(id="b" * 32, why_code=rule.name, check=rule.check,
                                 explanations=tuple(Explanation(f"{n:016x}", code, expected)
                                                    for n, (code, expected) in enumerate(rule.explanations)))
    def record_with_result(result):
        record = MemoryRecord()
        record_predictions(record, "b" * 64, hypothesis, at="2026-11-30T00:00:00Z")
        check = recorded("check_observed", hypothesis=hypothesis.id, observable=rule.check["observable"],
                         result=result, at="2026-11-30T00:00:01Z")
        record.append(check)
        reassess(record, "b" * 64, hypothesis.id, [check], at="2026-11-30T00:00:02Z")
        return record.rows
    events = record_with_result("fails")
    first = view(events)
    assert first.canonical_bytes == view(events).canonical_bytes
    assert first.view_sha256 == hashlib.sha256(first.canonical_bytes).hexdigest()
    assert first.predictions.failed == 1
    assert first.predictions.failed_not_rechecked
    changed = record_with_result("passes")
    later_check = recorded("check_observed", hypothesis=hypothesis.id, observable=rule.check["observable"],
                           result="passes", at="2026-11-30T00:00:03Z")
    changed.append(later_check)
    assert first.canonical_bytes != view(changed).canonical_bytes
    assert view([*events, changed[-1]]).predictions.failed_not_rechecked == ()


def test_missing_inventory_is_unknown_and_partial():
    result = view()
    assert result.status == "partial" and result.requirements.total is None
    assert result.checks.executed is None and "requirements" in result.not_observed
    assert result.budget == "unknown"


def test_event_bound_reads_only_newest_two_thousand():
    events = [event("hook_observed", index=i) for i in range(2001)]
    result = view(events)
    assert result.status == "partial" and result.events_read == 2000
    assert "events" in result.bounds and events[0].event_id not in result.sources


def test_time_bound_and_errors_do_not_escape():
    ticks = iter([0.0, 0.0, 1.0])
    result = api().self_view([event("hook_observed"), event("hook_observed")], clock=lambda: next(ticks, 1.0))
    assert result.status == "partial" and "time" in result.bounds
    def broken(_):
        raise RuntimeError("secret")
    assert view([event("hook_observed")], history=broken).status == "unavailable"
    assert api().self_view(None, clock=lambda: 0.0).status == "unavailable"


def test_marker_cannot_reach_fixed_template_and_length_is_bounded():
    marker = "PLANTED_/private/test_secret.py_CONTENT"
    result = view([event("requirement_inventory", count=1, status="complete", text=marker),
                   event("intent_requirement", requirement_sha256="a" * 64, text=marker),
                   event("check_recorded", check_sha256="b" * 64, completed=True, verdict="failed", path=marker, name=marker, content=marker)])
    summary = api().summary(result)
    assert marker not in summary and len(summary) <= 600
    assert "verified" not in summary
    assert api().summary(view()) == (
        "G6's record of this session.\n"
        "Status partial. Requirements unknown; checked unknown; not established unknown.\n"
        "Predictions unknown; checked unknown; failed unknown; unrechecked unknown.\n"
        "Checks unknown; open unknown; repaired unknown; repeated unknown.\n"
        "Hypotheses standing unknown; refuted unknown. Retained retrieved unknown; executed unknown; findings unknown.\n"
        "Mode unknown; outside scope unknown; action unknown; budget unknown.\n"
        "Not observed: requirements,predictions,checks,hypotheses,retained,control,budget,tool_use."
    )


def test_counts_require_executions_and_trace_uses_existing_ids():
    req, check = "a" * 64, "b" * 64
    events = [event("requirement_inventory", count=1, status="complete"),
              event("intent_requirement", requirement_sha256=req),
              event("check_recorded", check_sha256=check, completed=True, verdict="passed"),
              event("authority_decision", requirement_sha256=req, check_sha256=check, disposition="positive", admitted=True,
                    patch_check_event="f" * 64),
              event("mode_selected", mode="fast"),
              event("competence_assessed", outside_scope=False, reason="measured"),
              event("budget_snapshot", scope="session", complete=True, max_requests=10, requests=9,
                    max_runs=10, runs=0, max_seconds=100, seconds=0)]
    result = view(events)
    assert result.requirements.with_executed_check == 0  # dangling evidence cannot establish anything
    events[3].data["patch_check_event"] = events[2].event_id
    result = view(events)
    assert result.requirements.with_executed_check == 1
    assert result.budget == "low" and result.mode == "fast" and result.outside_scope == "no"
    assert set(result.sources) <= {e.event_id for e in events}


def test_sources_cap_newest_first_and_writer_is_single_write():
    events = [event("memory_retrieved", entry_sha256=digest(i), admitted=True) for i in range(60)]
    result = view(events)
    assert len(result.sources) == 50 and result.truncated is True
    assert result.sources == tuple(e.event_id for e in reversed(events[-50:]))
    from g6.harness.workflow.typed_schema import validate
    calls, token = [], object()
    class Boundary:
        def write(self, kind, data):
            assert validate(kind, dict(data, w_version=1, session_id="c" * 64, seq=0, phase="repair")) == ()
            calls.append((kind, data))
            return token
    text = api().summary(result)
    assert api().write(Boundary(), result, point="review", delivered="none", summary=text) is token
    assert len(calls) == 1 and calls[0][0] == "self_view"
    assert calls[0][1]["summary_chars"] == 0 and "summary_sha256" not in calls[0][1]


def test_no_learning_or_cross_session_history_counts():
    events = [event("hook_observed")]
    first = view(events, history=lambda repository: ())
    second = view(events, history=lambda repository: [dict(secret="previous session", finding=True)])
    assert first.canonical_bytes == second.canonical_bytes
    assert api().summary(first) == api().summary(second)


@pytest.mark.parametrize("scope,expected", [("review", "unknown"), ("session", "exhausted")])
def test_only_latest_session_budget_is_used(scope, expected):
    result = view([event("budget_snapshot", scope=scope, complete=True, max_requests=1, requests=1,
                         max_runs=2, runs=0, max_seconds=5, seconds=0)])
    assert result.budget == expected


def test_mixed_sessions_are_unavailable_and_summary_cannot_be_forged():
    from dataclasses import replace
    assert view([event("hook_observed", session_id="a" * 64),
                 event("hook_observed", session_id="b" * 64)]).status == "unavailable"
    text = api().summary(replace(view(), mode="PLANTED", action="PLANTED", budget="PLANTED",
                                requirements=api().Requirements(total="PLANTED")))
    assert "PLANTED" not in text and len(text) <= 600


def test_delivered_summary_hash_and_unavailable_never_delivers():
    calls = []
    boundary = SimpleNamespace(write=lambda kind, data: calls.append((kind, data)))
    result = view()
    text = api().summary(result)
    api().write(boundary, result, point="prompt", delivered="prompt_context", summary=text)
    assert calls[-1][1]["summary_sha256"] == hashlib.sha256(text.encode()).hexdigest()
    assert calls[-1][1]["summary_chars"] == len(text)
    api().write(boundary, api().SelfView(), point="stop", delivered="stop_reason", summary=text)
    assert calls[-1][1]["delivered"] == "none"


def test_incomplete_budget_overrides_older_complete_budget():
    result = view([event("budget_snapshot", scope="session", complete=True, max_requests=10, requests=1,
                         max_runs=10, runs=0, max_seconds=100, seconds=0),
                   event("budget_snapshot", scope="session", complete=False)])
    assert result.budget == "unknown"


def test_real_typed_event_and_all_nonzero_sources_are_traceable():
    from g6.harness.workflow.record import Event, workflow_source
    data = dict(w_version=1, session_id="c" * 64, seq=0, phase="repair", mode="slow", router_kind="cold_rule",
                risk="unknown", novelty="unknown", competence_event="d" * 64, choice_reason="risk")
    real = Event(project="a" * 64, task="b" * 64, run="c" * 32, event_id="e" * 64,
                 kind="mode_selected", at="2026-11-30T00:00:00Z", provenance="host_observed",
                 sources=(workflow_source("a" * 64),), baseline_sha256="", artifact_sha256="", data=data)
    result = view([real])
    assert result.mode == "slow" and result.sources == (real.event_id,)


def recorded(kind, *, task="b" * 64, run="c" * 32, at="2026-11-30T00:00:00Z", **data):
    """Real record envelopes, without disk writes or a replacement record reader."""
    from g6.harness.workflow.record import Event, workflow_source
    return Event(project="a" * 64, task=task, run=run, kind=kind, at=at,
                 event_id=digest([task, run, kind, data, at]), provenance="rule_derived",
                 sources=(workflow_source("a" * 64),), baseline_sha256="", artifact_sha256="", data=data)


def prediction(hypothesis="b" * 32, **kwargs):
    data = dict(hypothesis=hypothesis, explanation="patch_wrong_for_case", rule="accepted_check_blocks",
                observable="accepted_check_at_base_commit", expected="passes")
    return recorded("prediction", **(data | kwargs))


def reassessed(result, hypothesis="b" * 32, **kwargs):
    standing = {"retained": "patch_wrong_for_case", "revised": "check_stale_or_wrong"}
    data = dict(hypothesis=hypothesis, result=result)
    if result in standing:
        data["standing"] = standing[result]
    return recorded("hypothesis_reassessed", **(data | kwargs))


def session_frame():
    return recorded("session_open", w_version=1, session_id="d" * 64, seq=0, phase="repair",
                    client="codex", author_family="codex", settings_sha256="e" * 64,
                    store_id="f" * 64, hooks_observed=True)


def observed_check(hypothesis, **kwargs):
    # The direct 32-hex path is historical; the hashed join is a real typed row.
    common = dict(w_version=1, session_id="d" * 64, seq=1, phase="repair") if len(hypothesis) == 64 else {}
    return recorded("check_observed", **(common | dict(hypothesis=hypothesis,
                    observable="accepted_check_at_base_commit", result="fails") | kwargs))


@pytest.mark.parametrize("result,checked,failed,standing,refuted", [
    ("retained", 1, 0, 1, 0), ("revised", 1, 1, 1, 0), ("retired", 1, 1, 0, 1),
    ("unresolved", 0, 0, 1, 0), (None, 0, 0, 1, 0),
])
def test_ruling_prediction_counts(result, checked, failed, standing, refuted):
    own = prediction()
    alternative = prediction(explanation="check_stale_or_wrong", expected="fails")
    events = [own, alternative] + ([reassessed(result)] if result else [])
    got = view(events)
    assert got.predictions.made == 1
    assert got.predictions.checked == checked
    assert got.predictions.failed == failed
    assert got.predictions.failed_not_rechecked == ((own.event_id,) if failed else ())
    assert got.hypotheses.standing == standing
    assert got.hypotheses.refuted == refuted


def test_ruling_two_hypotheses_mixed():
    first, second = prediction(), prediction("c" * 32)
    got = view([first, second, reassessed("retained"), reassessed("retired", "c" * 32)])
    assert got.predictions == api().Predictions(2, 2, 1, (second.event_id,))
    assert got.hypotheses == api().Hypotheses(1, 1)


@pytest.mark.parametrize("join,unrechecked", [("direct", False), ("sha256", False), ("foreign", True)])
def test_ruling_check_hypothesis_join(join, unrechecked):
    own = prediction()
    ident = {"direct": "b" * 32, "sha256": hashlib.sha256(("b" * 32).encode()).hexdigest(),
             "foreign": "e" * 64}[join]
    got = view([own, reassessed("revised"), observed_check(ident)])
    assert got.predictions.failed_not_rechecked == ((own.event_id,) if unrechecked else ())
    assert got.predictions.failed == 1


def test_ruling_latest_and_recheck_use_record_order():
    own = prediction()
    failed = reassessed("revised", at="2026-11-30T00:00:04Z")
    check = observed_check("b" * 32, at="2026-11-30T00:00:01Z")
    got = view([own, reassessed("retained", at="2026-11-30T00:00:05Z"), check, failed])
    assert got.predictions == api().Predictions(1, 1, 1, (own.event_id,))
    assert view([own, failed, check]).predictions.failed_not_rechecked == ()
    assert view([own, failed, reassessed("unresolved")]).hypotheses == api().Hypotheses(1, 0)


@pytest.mark.parametrize("foreign", [{"task": "e" * 64}, {"run": "e" * 32}])
def test_ruling_task_and_run_scope(foreign):
    # The frame, rather than the first legacy row, supplies the binding.
    got = view([prediction("c" * 32, **foreign), session_frame(), prediction(),
                reassessed("retired", "c" * 32, **foreign), reassessed("retained")])
    assert got.predictions == api().Predictions(1, 1, 0, ())
    assert got.hypotheses == api().Hypotheses(1, 0)
    # Foreign observations must not clear this run's unrechecked failure either.
    got = view([session_frame(), prediction(), reassessed("revised"), observed_check("b" * 32, **foreign)])
    assert got.predictions.failed_not_rechecked


def test_ruling_absence_stays_unknown_and_reassessment_alone_is_observed():
    empty = view([session_frame()])
    assert empty.predictions == api().Predictions() and empty.hypotheses == api().Hypotheses()
    assert "predictions" in empty.not_observed and "hypotheses" in empty.not_observed
    got = view([session_frame(), reassessed("unresolved")])
    assert got.predictions == api().Predictions(0, 0, 0, ())
    assert got.hypotheses == api().Hypotheses(0, 0)


@pytest.mark.parametrize("bad_kind,field", [
    ("prediction", "hypothesis"), ("prediction", "explanation"), ("prediction", "rule"),
    ("prediction", "observable"), ("prediction", "expected"),
    ("hypothesis_reassessed", "result"), ("hypothesis_reassessed", "standing"),
])
def test_ruling_unreadable_closed_value_is_not_counted(bad_kind, field):
    bad = prediction("c" * 32) if bad_kind == "prediction" else reassessed("retired")
    bad.data[field] = "PLANTED_OUTSIDE_LITERALS"
    got = view([prediction(), bad])
    assert got.predictions == api().Predictions(1, 0, 0, ())
    assert got.hypotheses == api().Hypotheses(1, 0)
    assert got.status == "partial"
    assert "predictions" in got.not_observed and "hypotheses" in got.not_observed
    assert bad.event_id not in got.sources


def test_ruling_prediction_markers_never_reach_bytes_or_summary():
    marker = "PLANTED_PRIVATE_PREDICTION_VALUE"
    bad_prediction, bad_standing = prediction("c" * 32, expected=marker), reassessed("retired", standing=marker)
    got = view([prediction(), bad_prediction, bad_standing])
    assert got.predictions.made == 1
    assert marker.encode() not in got.canonical_bytes and marker not in api().summary(got)
    assert "Predictions 1; checked 0; failed 0; unrechecked 0." in api().summary(got)
    assert len(api().summary(got)) <= 600


def test_ruling_failed_and_refuted_sources_newest_first_bounded():
    events = []
    for number in range(30):
        ident = f"{number:032x}"
        events.extend([prediction(ident), prediction(ident, explanation="check_stale_or_wrong", expected="fails"),
                       reassessed("retired", ident)])
    got = view(events)
    assert got.predictions.failed == 30 and got.hypotheses.refuted == 30
    assert got.sources == tuple(e.event_id for e in reversed(events[-50:]))
    assert got.truncated is True
    assert set(got.sources) <= {e.event_id for e in events}


def test_ruling_unrechecked_ids_are_event_ids_and_bounded():
    events = []
    for number in range(60):
        ident = f"{number:032x}"
        events.extend([prediction(ident), reassessed("revised", ident)])
    got = view(events)
    assert got.predictions.failed == 60
    assert len(got.predictions.failed_not_rechecked) == 50
    assert set(got.predictions.failed_not_rechecked) <= {e.event_id for e in events if e.kind == "prediction"}


@pytest.mark.parametrize("field", ["result", "standing"])
def test_ruling_unhashable_closed_value_is_partial(field):
    bad = reassessed("retired")
    bad.data[field] = ["PLANTED"]
    got = view([prediction(), bad])
    assert got.predictions.made == 1 and got.hypotheses.standing == 1
    assert got.status == "partial" and "hypotheses" in got.not_observed


def test_ruling_corrupt_inventory_prevents_complete_status():
    events = [session_frame(), prediction(),
              event("requirement_inventory", count=0, status="complete"), event("check_recorded", completed=False),
              event("memory_retrieved"), event("mode_selected", mode="fast"),
              event("budget_snapshot", scope="session", complete=False), event("protected_tool", status="observed")]
    for one in events:
        if not hasattr(one, "task"):
            one.task, one.run = "b" * 64, "c" * 32
    assert view(events).status == "complete"
    got = view([*events, prediction("c" * 32, expected="PLANTED")])
    assert got.status == "partial" and "predictions" in got.not_observed


def test_ruling_first_recorded_explanation_supplies_failed_prediction_id():
    alternative = prediction(explanation="check_stale_or_wrong", expected="fails")
    got = view([alternative, prediction(), reassessed("revised")])
    assert got.predictions.failed_not_rechecked == (alternative.event_id,)


def test_ruling_recheck_must_have_same_observable():
    got = view([prediction(), reassessed("revised"),
                observed_check("b" * 32, observable="next_review_after_answer")])
    assert got.predictions.failed_not_rechecked == (prediction().event_id,)


@pytest.mark.parametrize("rule_name,diagnose_observable,typed_observable", [
    ("g6_setup_blocks", "next_run_after_the_setup_is_changed", "next_run_after_setup_is_changed"),
    ("question_waits", "next_review_after_the_answer", "next_review_after_answer"),
    ("repair_repeats", "next_round_after_the_intent_is_stated", "next_round_after_intent_stated"),
])
def test_ruling2_observable_spellings_join_only_the_same_known_observation(
        rule_name, diagnose_observable, typed_observable):
    from g6.harness.workflow.diagnose import RULES
    from g6.harness.workflow.typed_schema import validate
    rule = next(one for one in RULES if one.name == rule_name)
    own = prediction(rule=rule_name, observable=diagnose_observable,
                     explanation=rule.explanations[0][0], expected=rule.explanations[0][1])
    failed = reassessed("revised", standing=rule.explanations[1][0])
    events = [session_frame(), own, failed]
    ident = hashlib.sha256(("b" * 32).encode("utf-8")).hexdigest()
    for observable in ("accepted_check_at_base_commit", "next_unknown_observation"):
        # Unknown strings can occur only on the legacy path; typed construction rejects them.
        check = observed_check("b" * 32, observable=observable, result=rule.explanations[0][1])
        assert view([*events, check]).predictions.failed_not_rechecked == (own.event_id,)
    typed = observed_check(ident, observable=typed_observable, result=rule.explanations[0][1])
    assert validate("check_observed", typed.data) == ()
    assert view([*events, typed]).predictions.failed_not_rechecked == ()
    legacy = observed_check("b" * 32, observable=diagnose_observable, result=rule.explanations[0][1])
    assert view([*events, legacy]).predictions.failed_not_rechecked == ()
    assert view([*events, typed]).predictions.failed == 1


@pytest.mark.parametrize("rule_name", ["accepted_check_blocks", "g6_setup_blocks", "question_waits", "repair_repeats"])
def test_ruling_reads_actual_diagnose_writers(rule_name):
    from g6.harness.workflow.diagnose import RULES, Explanation, reassess, record_predictions
    rule = next(one for one in RULES if one.name == rule_name)
    rows = [recorded("run_started", origin_kind="review_job")]
    class MemoryRecord:
        project = "a" * 64
        def events(self, *, task):
            return tuple(one for one in rows if one.task == task)
        def append(self, one):
            rows.append(one)
            return True
    record = MemoryRecord()
    hypothesis = SimpleNamespace(id="b" * 32, why_code=rule.name, check=rule.check,
                                 explanations=tuple(Explanation(f"{n:016x}", code, expected)
                                                    for n, (code, expected) in enumerate(rule.explanations)))
    assert record_predictions(record, "b" * 64, hypothesis, at="2026-11-30T00:00:00Z")
    check = recorded("check_observed", hypothesis="b" * 32, observable=rule.check["observable"],
                     result=rule.explanations[1][1], at="2026-11-30T00:00:01Z")
    assert reassess(record, "b" * 64, hypothesis.id, [check], at="2026-11-30T00:00:02Z") == "revised"
    got = view(rows)
    assert got.predictions == api().Predictions(1, 1, 1, (rows[1].event_id,))
    assert got.hypotheses == api().Hypotheses(1, 0)


def test_unobserved_findings_and_reuse_are_unknown_not_zero():
    result = view([event("check_recorded", check_sha256="a" * 64, completed=True, verdict="passed"),
                   event("memory_retrieved", entry_sha256="b" * 64)])
    assert result.checks.findings_open is None and result.retained.executed is None


def test_time_limit_also_covers_reduction():
    ticks = iter([0.0, 0.0, 0.0, 1.0])
    result = api().self_view([event("hook_observed")], clock=lambda: next(ticks, 1.0))
    assert result.status == "partial" and "time" in result.bounds


def test_latest_inventory_excludes_superseded_requirements():
    old = event("requirement_inventory", count=1, status="complete")
    new = event("requirement_inventory", count=1, status="complete", checkpoint_sha256="f" * 64)
    events = [old, event("intent_requirement", inventory_event=old.event_id, requirement_sha256="a" * 64),
              new, event("intent_requirement", inventory_event=new.event_id, requirement_sha256="b" * 64)]
    result = view(events)
    assert result.requirements.not_established == ("b" * 64,)
    assert old.event_id not in result.sources


def test_base_pass_cannot_repair_a_patch_finding():
    check = "a" * 64
    failed = event("check_recorded", check_sha256=check, side="patch", completed=True, verdict="failed")
    finding = event("authority_decision", check_sha256=check, patch_check_event=failed.event_id,
                    disposition="finding", admitted=True)
    base = event("check_recorded", check_sha256=check, side="base", completed=True, verdict="passed")
    result = view([failed, finding, base])
    assert result.checks.findings_open == 1 and result.checks.repaired == 0
    patch = event("check_recorded", check_sha256=check, side="patch", completed=True, verdict="passed")
    result = view([failed, finding, base, patch])
    assert result.checks.findings_open == 0 and result.checks.repaired == 1


def test_retained_execution_requires_matching_check_identity():
    retrieval = event("memory_retrieved", entry_sha256="a" * 64, check_sha256="b" * 64)
    check = event("check_recorded", check_sha256="c" * 64, completed=True, verdict="passed")
    reused = event("memory_reused", retrieval_event=retrieval.event_id, check_event=check.event_id,
                   check_sha256="b" * 64, complete=True, result="passed")
    assert view([retrieval, check, reused]).retained.executed == 0


def test_base_check_link_cannot_establish_a_patch_requirement():
    inventory = event("requirement_inventory", count=1, status="complete")
    req = "a" * 64
    requirement = event("intent_requirement", inventory_event=inventory.event_id, requirement_sha256=req)
    check = event("check_recorded", check_sha256="b" * 64, side="base", completed=True, verdict="passed")
    authority = event("authority_decision", requirement_sha256=req, check_sha256="b" * 64,
                      patch_check_event=check.event_id, admitted=True, disposition="positive")
    assert view([inventory, requirement, check, authority]).requirements.not_established == (req,)
