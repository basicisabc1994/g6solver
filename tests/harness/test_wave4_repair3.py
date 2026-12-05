"""Repair 3: retained early exits keep spent time and latched hold reasons."""
from types import SimpleNamespace

import pytest

from g6.core import component_process
from g6.core.ledger import digest
from g6.harness import outcome_history as history, session_frame
from g6.harness import verification_search as vs
from g6.workforce import repo_tests

SOURCE = "def test_kept():\n    assert True\n"
HELD = "Learning held: G6_LEARNING=off; no retained checks reused."


def scenario(monkeypatch, tmp_path, *, stop="held", tail="retained", expire=False):
    """Script terminal readings only; search, classification and activity accounting are real."""
    calls, activities = [], []
    state = {"held": False, "now": 0.0}
    checks = [vs.ProposedCheck(id=ident, requirement_id="R", intent="preserve", file="test_kept.py",
                              source=SOURCE, test="test_kept") for ident in ("first", "later")]
    origins = {one.id: vs.Origin(label="retained", retained_check=one,
                                retained_digest=digest(one.model_dump()),
                                note_only=stop in {"error", "reading-error", "observer-error"})
               for one in checks if one.id == "first" or tail == "retained"}
    original_activity = vs._activity

    def activity(one, placed, origin):
        if one.id == "later" and expire:
            state["now"] = 120.0
        found = original_activity(one, placed, origin)
        activities.append(found)
        return found

    def run(*a, **kw):
        calls.append(kw["at_base"])
        if len(calls) == 1:
            state["held"] = stop == "held"
            if stop == "deadline":
                state["now"] = 120.0
        elif len(calls) == 2:
            if stop == "error":
                raise ValueError("scripted patch error")
            if stop == "refusal":
                raise repo_tests.RepoRefused("G6_E_ISOLATION_UNAVAILABLE", "scripted refusal")
            if stop == "interrupted":
                raise component_process.ExecutionInterrupted("scripted stop")
            if stop == "containment":
                raise component_process.ContainmentFailure("scripted cleanup failure")
        return {"seconds": 0.25}

    def reading(raw, node):
        if stop == "reading-error" and len(calls) == 2:
            raise ValueError("scripted reading error")
        return {"result": "passed", "verdict": repo_tests.PASSED, "detail": "scripted terminal run",
                "seconds": raw["seconds"], "tree_digest": "a" * 64}

    def observe(raw):
        if stop == "observer-error" and len(calls) == 2:
            raise ValueError("scripted observer error")

    monkeypatch.setattr(history, "learning_reason", lambda: HELD if state["held"] else "")
    monkeypatch.setattr(session_frame, "check_observer", lambda *a, **kw: observe)
    monkeypatch.setattr(vs, "_clock", lambda: state["now"])
    monkeypatch.setattr(vs, "_activity", activity)
    monkeypatch.setattr(vs, "_run_check", run)
    monkeypatch.setattr(vs, "reading", reading)
    monkeypatch.setattr(vs, "_guarded", lambda change, raw, found: found)
    monkeypatch.setattr(vs, "_found", lambda *a: None)

    def execute():
        return vs.search(SimpleNamespace(repo=tmp_path, base_commit="b" * 40), checks,
                         {one.id: "test_kept.py" for one in checks}, deadline=120.0,
                         artifact="c" * 64, origins=origins,
                         attempts=(lambda: not calls) if stop == "budget" else None)

    return execute, calls, activities


@pytest.mark.parametrize("stop", ["held", "budget", "deadline", "error"])
def test_started_retained_run_keeps_time_on_early_exit(monkeypatch, tmp_path, stop):
    execute, calls, _ = scenario(monkeypatch, tmp_path, stop=stop)
    first = execute().activities[0]
    assert calls[:1] == [True]
    assert first["runs"][0]["seconds"] == 0.25
    assert first["seconds"] == 0.25
    assert first["result"] == ("error" if stop == "error" else "skipped")
    if stop == "held":
        assert first["reason"] == HELD and calls == [True]
    elif stop == "budget":
        assert first["reason"] == "budget" and calls == [True]
    elif stop == "deadline":
        assert first["reason"] == vs.OUT_OF_TIME and calls == [True]


@pytest.mark.parametrize("stop, raised", [("refusal", repo_tests.RepoRefused),
    ("interrupted", component_process.ExecutionInterrupted),
    ("containment", component_process.ContainmentFailure)])
def test_propagated_stop_preserves_completed_retained_time(monkeypatch, tmp_path, stop, raised):
    execute, calls, activities = scenario(monkeypatch, tmp_path, stop=stop)
    with pytest.raises(raised):
        execute()
    assert calls == [True, False]
    assert activities[0]["runs"][0]["seconds"] == 0.25
    assert activities[0]["seconds"] == 0.25


@pytest.mark.parametrize("stop", ["reading-error", "observer-error"])
def test_terminal_run_time_survives_a_later_interpretation_error(monkeypatch, tmp_path, stop):
    execute, calls, _ = scenario(monkeypatch, tmp_path, stop=stop)
    first = execute().activities[0]
    assert calls[:2] == [True, False]
    assert first["result"] == "error"
    assert first["runs"][0]["seconds"] == 0.25
    assert first["seconds"] == 0.5


@pytest.mark.parametrize("tail", ["retained", "proposal"])
def test_deadline_after_latched_hold_names_each_applicable_cause(monkeypatch, tmp_path, tail):
    execute, calls, _ = scenario(monkeypatch, tmp_path, tail=tail, expire=True)
    first, later = execute().activities
    assert calls == [True] and first["reason"] == HELD
    assert later["result"] == "skipped" and later["seconds"] == 0.0 and later["runs"] == []
    assert vs.OUT_OF_TIME in later["reason"]
    assert (HELD in later["reason"]) is (tail == "retained")


def test_hold_stays_latched_after_permission_returns(monkeypatch, tmp_path):
    execute, calls, _ = scenario(monkeypatch, tmp_path)
    readings = iter(["", HELD, ""])
    monkeypatch.setattr(history, "learning_reason", lambda: next(readings))
    done = execute()
    assert calls == [True]
    assert all(one["result"] == "skipped" and one["reason"] == HELD for one in done.activities)


def test_unheld_completed_and_deadline_controls(monkeypatch, tmp_path):
    execute, calls, _ = scenario(monkeypatch, tmp_path, stop="never", expire=True)
    first, later = execute().activities
    assert calls == [True, False]
    assert first["result"] == vs.NOT_REFUTED and first["seconds"] == 0.5
    assert later["reason"] == vs.OUT_OF_TIME and later["seconds"] == 0.0
