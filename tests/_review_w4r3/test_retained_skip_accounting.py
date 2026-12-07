"""Review-3 candidates: real search control flow, scripted executions and clock.

No host, model, confinement or receipt authenticity is claimed. Each candidate
has a control using the same executor seam. Files are self-contained for importlib.
"""
from types import SimpleNamespace

from g6.core.ledger import digest
from g6.harness import outcome_history as history, session_frame
from g6.harness import verification_search as vs

SOURCE = "def test_kept():\n    assert True\n"
HELD = "Learning held: G6_LEARNING=off; no outcomes recorded or retained checks reused."


def search(tmp_path, monkeypatch, *, revoke, expire_tail=False):
    allowed, now = [True], [0.0]
    calls = []
    checks = [vs.ProposedCheck(id=ident, requirement_id="R", intent="preserve",
                              file="test_kept.py", source=SOURCE, test="test_kept")
              for ident in ("first", "later")]
    origins = {one.id: vs.Origin(label="retained", retained_check=one,
        retained_digest=digest(one.model_dump()), about={"origin": "retained"}) for one in checks}
    monkeypatch.setattr(history, "learning_reason", lambda: "" if allowed[0] else HELD)
    monkeypatch.setattr(session_frame, "check_observer", lambda *a, **kw: lambda raw: None)
    monkeypatch.setattr(vs, "_clock", lambda: now[0])

    def run(*a, **kw):
        calls.append(kw["at_base"])
        if revoke and len(calls) == 1:
            allowed[0] = False
        return {}

    def read(raw, node):
        return {"result": "passed", "verdict": "passed", "detail": "scripted terminal run",
                "seconds": 0.25, "tree_digest": "a" * 64}

    monkeypatch.setattr(vs, "_run_check", run)
    monkeypatch.setattr(vs, "reading", read)
    monkeypatch.setattr(vs, "_guarded", lambda change, raw, found: found)
    monkeypatch.setattr(vs, "_found", lambda *a: None)
    original_activity = vs._activity

    def activity(one, placed, origin):
        if expire_tail and one.id == "later":
            now[0] = 120.0
        return original_activity(one, placed, origin)

    monkeypatch.setattr(vs, "_activity", activity)
    done = vs.search(SimpleNamespace(repo=tmp_path, base_commit="b" * 40), checks,
                     {one.id: "test_kept.py" for one in checks}, deadline=120.0,
                     artifact="c" * 64, origins=origins)
    return done, calls


def test_hold_before_patch_keeps_started_runs_elapsed_time(tmp_path, monkeypatch):
    done, calls = search(tmp_path, monkeypatch, revoke=True)
    activity = done.activities[0]
    assert calls == [True]
    assert activity["result"] == "skipped" and activity["reason"] == HELD
    assert activity["runs"] == [{"on": "base commit", "result": "passed", "verdict": "passed",
        "detail": "scripted terminal run", "seconds": 0.25, "tree_digest": "a" * 64}]
    assert activity["seconds"] == 0.25, "a learning-held skip reports zero time for its executed base run"


def test_control_allowed_runs_keep_elapsed_time(tmp_path, monkeypatch):
    done, calls = search(tmp_path, monkeypatch, revoke=False)
    assert calls == [True, False, True, False]
    assert all(a["seconds"] == 0.5 for a in done.activities)
    assert all(a["result"] == vs.NOT_REFUTED for a in done.activities)


def test_latched_hold_is_not_lost_on_a_later_deadline_skip(tmp_path, monkeypatch):
    done, calls = search(tmp_path, monkeypatch, revoke=True, expire_tail=True)
    assert calls == [True] and done.activities[0]["reason"] == HELD
    assert done.activities[1]["result"] == "skipped"
    assert "Learning held:" in done.activities[1]["reason"], "the later skip conceals the search's latched hold"


def test_control_unheld_deadline_skip_names_time(tmp_path, monkeypatch):
    done, calls = search(tmp_path, monkeypatch, revoke=False, expire_tail=True)
    assert calls == [True, False]
    assert done.activities[1]["result"] == "skipped"
    assert done.activities[1]["reason"] == vs.OUT_OF_TIME
