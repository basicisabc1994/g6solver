"""Review 2 of W2a (ba25040e): the builder's new contract sentences, word for word, against the code.
test_finding_* fail on this commit for the reason in their docstring; test_control_* pass. In memory, offline."""
import hashlib
import importlib
import importlib.util
from collections.abc import Mapping
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.core.ledger import digest
from g6.harness.workflow import typed_schema

PROJECT, TASK, RUN, SESSION = "a" * 64, "b" * 64, "c" * 32, "d" * 64


def sv():
    return importlib.import_module("g6.harness.self_view")


def cd():
    return importlib.import_module("g6.harness.control_data")


def _fixture():
    path = Path(__file__).resolve().parents[1] / "workflow" / "w5_contract_fixture.py"
    spec = importlib.util.spec_from_file_location("_review_w2a2_fixture", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


FIXTURE = _fixture()


def typed(kind, ident="", **changes):
    data = FIXTURE.sample(kind)
    data.update(session_id=SESSION, phase="repair")
    data.update(changes)
    return SimpleNamespace(kind=kind, data=data, project=PROJECT, task=TASK, run=RUN,
                           event_id=digest(["review2", kind, ident, sorted(data.items(), key=repr).__repr__()]))


def legacy(kind, ident="", **data):
    return SimpleNamespace(kind=kind, data=data, project=PROJECT, task=TASK, run=RUN,
                           event_id=digest(["review2-legacy", kind, ident, repr(sorted(data.items(), key=repr))]))


def prediction(hypothesis="b" * 32):
    return legacy("prediction", hypothesis=hypothesis, explanation="patch_wrong_for_case",
                  rule="accepted_check_blocks", observable="accepted_check_at_base_commit", expected="passes")


REQ, CHECK = "1" * 64, "2" * 64


def complete_record(*, retained="retained"):
    inventory = typed("requirement_inventory", count=1, status="complete")
    requirement = typed("intent_requirement", inventory_event=inventory.event_id, requirement_sha256=REQ, valid=True)
    check = typed("check_recorded", check_sha256=CHECK, side="patch", completed=True, verdict="passed")
    authority = typed("authority_decision", check_sha256=CHECK, requirement_sha256=REQ, disposition="positive",
                      admitted=True, patch_check_event=check.event_id)
    reassessment = dict(hypothesis="b" * 32, result=retained)
    if retained == "retained":
        reassessment["standing"] = "patch_wrong_for_case"
    return [typed("session_open"), inventory, requirement, check, authority,
            typed("memory_retrieved", check_sha256=CHECK, admitted=True), typed("mode_selected", mode="fast"),
            typed("competence_assessed", outside_scope=False, reason="measured"),
            typed("control_decision", action="advise"),
            typed("budget_snapshot", scope="session", complete=True, max_requests=10, requests=1, max_runs=10,
                  runs=1, max_seconds=100, seconds=1),
            typed("protected_tool", status="observed"), prediction(),
            legacy("hypothesis_reassessed", **reassessment)]


def view(events, clock=lambda: 0.0):
    return sv().self_view(events, clock=clock)


def unknown_counts(got):
    S = sv()
    return (got.requirements == S.Requirements() and got.predictions == S.Predictions() and
            got.checks == S.Checks() and got.hypotheses == S.Hypotheses() and got.retained == S.Retained() and
            (got.mode, got.outside_scope, got.action, got.budget) == ("unknown",) * 4)


# ---------------------------------------------------------------- L1: the new Limit on non-text check results

def test_control_l1_fixture_is_complete_and_unhashable_results_make_it_unavailable():
    assert view(complete_record()).status == "complete"
    for value in ([], {}, ["fails"]):
        for row in (legacy("check_observed", hypothesis="b" * 32, observable="accepted_check_at_base_commit",
                           result=value),
                    typed("check_observed", hypothesis="e" * 64, result=value)):
            assert view([*complete_record(), row]) == sv().SelfView()


@pytest.mark.parametrize("value", [0, None, 1.5, True], ids=["zero", "none", "float", "bool"])
def test_finding_l1_a_hashable_non_text_check_result_leaves_the_view_complete(value):
    """Contract (Limit, under failed_not_rechecked): 'a `check_observed` row whose result is not text makes the view
    partial when the result can be hashed (such as `0` or `None`)'. self_view.py:165 tests `result in observations`
    and silently skips the row; no branch adds a bound or an unreadable inventory, so status stays `complete`."""
    row = legacy("check_observed", hypothesis="b" * 32, observable="accepted_check_at_base_commit", result=value)
    got = view([*complete_record(), row])
    assert got.status == "partial"


# ---------------------------------------------------------------- B1: the budget sentence

def _budget(**meters):
    data = dict(scope="session", complete=True, max_requests=10, requests=1, max_runs=10, runs=1, max_seconds=100,
                seconds=1)
    data.update(meters)
    row = typed("budget_snapshot", **data)
    for key in [key for key, value in data.items() if value is None]:
        del row.data[key]
    assert typed_schema.validate("budget_snapshot", row.data) == ()      # a row the typed writer accepts
    return view([row]).budget


def test_control_b1_complete_meters_and_the_order_independent_cases():
    assert _budget() == "ample"
    assert _budget(requests=8) == "low"
    assert _budget(requests=10) == "exhausted"
    assert _budget(max_output_tokens=10, output_tokens=10) == "exhausted"
    # An incomplete token meter makes the reading unknown when the exhausted meter comes after it in code order.
    assert _budget(max_input_tokens=100, max_output_tokens=10, output_tokens=10) == "unknown"
    assert _budget(max_input_tokens=100, requests=9) == "unknown"
    # latest incomplete snapshot after a complete one
    first = typed("budget_snapshot", scope="session", complete=True, max_requests=10, requests=1, max_runs=10,
                  runs=1, max_seconds=100, seconds=1)
    second = typed("budget_snapshot", "2", scope="session", complete=False, max_requests=10, requests=1,
                   max_runs=10, runs=1, max_seconds=100, seconds=1)
    assert view([first, second]).budget == "unknown"


def test_finding_b1_an_exhausted_meter_beside_an_incomplete_meter_is_exhausted_not_unknown():
    """Contract: 'uses the maximum used/cap ratio ... Missing/incomplete meters are unknown'. self_view.py:113
    returns `exhausted` at the first meter at or over its cap, before later meters are checked, so a cap with no
    reading (max_input_tokens without input_tokens, which the registry allows) reads `exhausted` when the
    exhausted meter is requests, runs or seconds, and `unknown` when it is output tokens (control above)."""
    assert _budget(max_input_tokens=100, requests=10) == "unknown"


# ---------------------------------------------------------------- W1: "no writer raises"

def _boundary():
    calls = []
    token = object()
    return SimpleNamespace(write=lambda kind, data: (calls.append((kind, data)), token)[1], calls=calls), token


def test_control_w1_writers_given_junk_in_their_declared_parameters_never_raise():
    from g6.harness.workflow.typed_writer import WriteResult
    C, S = cd(), sv()
    boundary, token = _boundary()
    junk = (None, 5, "x", [], {}, object(), float("nan"), b"\xff")
    internal = WriteResult("missing", missing=("internal_error",))
    for one in junk:
        for result in (C.write_competence(boundary, one, one), C.write_confidence(boundary, one, one, one, one, one),
                       C.write_mode(boundary, one, one, one, competence_event=one, self_view_event=one),
                       S.write(boundary, one, point=one, delivered=one, summary=one)):
            assert result is token or result == internal or (result.status, result.missing) == (
                "missing", ("field_type",))
    broken = SimpleNamespace(write=lambda *a: (_ for _ in ()).throw(RecursionError()))
    assert C.write_confidence(broken, "none", "repair", "codex", "a" * 64, None) == internal


@pytest.mark.parametrize("call", ["frame_competence", "frame_mode", "mode_without_event", "view_positional"])
def test_finding_w1_a_writer_called_in_the_frames_present_shape_raises_typeerror(call):
    """Contract lines 5-6: 'A writer given an argument it cannot use returns ... `internal_error` ...; no writer
    raises an exception derived from `Exception`.' A call with a missing or extra argument raises TypeError before
    the guarded body runs. The session frame's present calls (brief X2: `write_competence(boundary, cell_inputs)`,
    `write_mode(boundary, competence.event_id)`) are such calls."""
    C, S = cd(), sv()
    boundary, _ = _boundary()
    calls = {
        "frame_competence": lambda: C.write_competence(boundary, ("python", "function", "yes", "low", 1)),
        "frame_mode": lambda: C.write_mode(boundary, "e" * 64),
        "mode_without_event": lambda: C.write_mode(boundary, "low", {"reason": "measured"}, False),
        "view_positional": lambda: S.write(boundary, S.SelfView(), "prompt", "none", None),
    }
    try:
        calls[call]()
        raised = None
    except Exception as error:      # the sentence is about exactly this class
        raised = type(error).__name__
    # LEAD NOTE 2026-12-02 (ruling W1): the contract now promises no raise only for a writer called with its declared
    # parameters; a call in another shape raises TypeError, and the frame's own calls change in W4 (R-C6). Pin both.
    from pathlib import Path
    contract = (Path(__file__).resolve().parents[2] / "docs" / "product_global_specs"
                / "w2_control_contract.md").read_text(encoding="utf-8")
    assert "A writer called with its declared parameters" in " ".join(contract.split())
    assert raised == "TypeError"


# ---------------------------------------------------------------- the other named sentences (controls)

def test_control_bound_order_events_time_record_storage_record_events():
    filler = [typed("hook_observed", str(n)) for n in range(2000)]
    markers = [typed("limit_reached", "e", category="events"), typed("limit_reached", "s", category="storage")]
    rows = [*filler, *markers]
    assert view(rows).bounds == ("events", "record_storage", "record_events")
    reads = [0]

    def counting():
        reads[0] += 1
        return 0.0
    view(rows, counting)
    total = reads[0]
    seen = [0]

    def late_at_the_last_read():
        seen[0] += 1
        return 0.0 if seen[0] < total else 5.0
    got = view(rows, late_at_the_last_read)
    assert got.bounds == ("events", "time", "record_storage", "record_events") and unknown_counts(got)


def test_control_a_nonfinite_reading_anywhere_makes_every_inventory_count_unknown():
    rows = complete_record()
    reads = [0]

    def counting():
        reads[0] += 1
        return 0.0
    assert view(rows, counting).status == "complete"
    total = reads[0]
    for bad in (float("nan"), float("inf"), float("-inf")):
        for at in range(1, total + 1):
            seen = [0]

            def clock():
                seen[0] += 1
                return bad if seen[0] == at else 0.0
            got = view(rows, clock)
            assert got.status == "partial" and "time" in got.bounds and unknown_counts(got), (bad, at)
            assert sv().summary(got).count("unknown") >= 19


def test_control_advice_exception_and_none_sentences():
    C = cd()
    good = C.confidence("supported_within_scope", "repair", "codex", "a" * 64, dict(
        version=1, target=C.TARGET, cells=[dict(outcome="supported_within_scope", phase="repair", family="codex",
                                                candidate="a" * 64, n=25, correct=19)]))
    assert C.advice(good, False, False)["action"] == "slow"               # 0.76 measured, below threshold

    class Raising(Mapping):
        def __init__(self, bad):
            self.bad = bad
        def __getitem__(self, key):
            if key == self.bad:
                raise RuntimeError
            return good[key]
        def __iter__(self):
            return iter(good)
        def __len__(self):
            return len(good)
    for key in ("available", "reason", "n", "table_sha256", "confidence_correct"):
        got = C.advice(Raising(key), False, False)
        assert (got["action"], got["needed"]) == ("advise", "unknown"), key

    class Bad:
        def __bool__(self):
            raise ValueError
    assert (C.advice(None, False, Bad())["action"], C.advice(None, False, Bad())["needed"]) == ("slow", "execution")
    assert C.advice(None, False, None)["action"] == "advise"
    assert C.advice(good, False, None)["action"] == "slow"               # the number, not None, decides
    assert C.advice(None, "yes", None)["action"] == "advise"             # only `outside_scope is True`
    # "reads a number only from a mapping": an object that is no Mapping but answers `get` gives no number.
    assert C.advice(SimpleNamespace(get=dict(good).get), False, False)["action"] == "advise"


def test_control_novelty_never_raises_and_reads_only_an_exact_reason():
    C = cd()

    class ClassRaises:
        @property
        def __class__(self):
            raise RuntimeError

    class GetRaises(dict):
        def get(self, *a):
            raise RuntimeError

    class Text(str):
        pass
    for junk in (None, 5, "measured", "seen", [], ClassRaises(), GetRaises(reason="measured"),
                 {"reason": Text("measured")}, {"reason": 1}, {}, SimpleNamespace(reason="measured")):
        assert C.novelty(junk) == "unknown"
    assert C.novelty({"reason": "measured"}) == "seen" and C.novelty({"reason": "unseen"}) == "unseen"


def test_control_summary_must_be_a_plain_string():
    S = sv()
    boundary, token = _boundary()
    got = view(complete_record())
    text = S.summary(got)

    class Text(str):
        pass
    refused = S.write(boundary, got, point="prompt", delivered="prompt_context", summary=Text(text))
    assert (refused.status, refused.missing) == ("missing", ("field_type",)) and boundary.calls == []
    assert S.write(boundary, got, point="prompt", delivered="prompt_context", summary=text) is token
    assert boundary.calls[-1][1]["summary_sha256"] == hashlib.sha256(text.encode()).hexdigest()


def test_control_repair_keeps_determinism_for_clock_offsets():
    rows = complete_record()
    first = view(rows)
    assert first.canonical_bytes == view(list(rows)).canonical_bytes == view(rows, lambda: 1e9).canonical_bytes


def test_control_the_current_mode_is_the_newest_mode_selected(tmp_path, monkeypatch):
    """W2A.md: 'control: current mode'. Review 1's real-record node pinned this through `second.mode == "fast"`
    after an earlier slow mode; the lead's correction (A6) makes every mode in that node slow."""
    # LEAD NOTE 2026-12-12 (w2b-p2-fu4 r1) completion: newest effective review wins in both entry orders.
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
    slow, fast = entries["slow"][0], entries["fast"][0]
    slow_then_fast = [*entries["slow"], *entries["fast"]]
    fast_then_slow = [*entries["fast"], *entries["slow"]]
    assert view(entries["slow"]).mode == "slow" and view(entries["fast"]).mode == "fast"
    assert view(slow_then_fast).mode == "fast" and view(fast_then_slow).mode == "slow"
    assert slow.event_id not in view(slow_then_fast).sources and fast.event_id in view(slow_then_fast).sources
