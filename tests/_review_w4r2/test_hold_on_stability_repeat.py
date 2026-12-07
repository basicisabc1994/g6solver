"""Candidate only: a learning hold must not be described as a time limit.

The real retained-search classification and disclosure consume scripted run
readings. No runner, host program or model is started.
"""
from types import SimpleNamespace

from g6.core.ledger import digest
from g6.harness import outcome_history as history, session_frame, verification_search as vs


SOURCE = "def test_kept():\n    assert True\n"


def search(tmp_path, monkeypatch, *, revoke):
    monkeypatch.setenv("G6_LEARNING", "on")
    monkeypatch.setattr(session_frame, "current", lambda: SimpleNamespace(learning_allowed=lambda: True))
    monkeypatch.setattr(vs, "_clock", lambda: 0.0)
    calls = []
    one = vs.ProposedCheck(id="kept", requirement_id="R", intent="preserve",
                           file="test_kept.py", source=SOURCE, test="test_kept")
    origin = vs.Origin(label="retained", template="differential.v1", refuted_by_difference=True,
                       about={"origin": "retained"}, retained_check=one,
                       retained_digest=digest(one.model_dump()))

    def run(*a, **kwargs):
        at_base = kwargs["at_base"]
        calls.append(at_base)
        if revoke and not at_base:
            monkeypatch.setenv("G6_LEARNING", "off")
        return {"at_base": at_base}

    monkeypatch.setattr(vs, "_run_check", run)
    monkeypatch.setattr(vs, "reading", lambda raw, node: {
        "result": "passed", "verdict": "passed", "detail": "1 test passed", "seconds": 0.25,
        "tree_digest": ("a" if raw["at_base"] else "b") * 64,
        "observations": [{"input": "x", "output": 1 if raw["at_base"] else 2}]})
    monkeypatch.setattr(vs, "_guarded", lambda change, raw, found: found)
    done = vs.search(SimpleNamespace(repo=tmp_path, base_commit="c" * 40), [one],
                     {one.id: "test_kept.py"}, deadline=120.0, artifact="d" * 64,
                     origins={one.id: origin})
    return done, calls


def test_repeat_refused_by_learning_is_reported_as_held(tmp_path, monkeypatch):
    done, calls = search(tmp_path, monkeypatch, revoke=True)
    assert calls == [True, False]  # Both already-started runs retain their evidence.
    activity = done.activities[0]
    assert len(activity["runs"]) == 3 and activity["runs"][-1]["result"] == "skipped"
    assert "held" in activity["runs"][-1]["reason"].lower(), "learning revocation was reported as a time limit"
    assert "held" in str(activity).lower()


def test_control_allowed_stability_repeat_executes(tmp_path, monkeypatch):
    done, calls = search(tmp_path, monkeypatch, revoke=False)
    assert calls == [True, False, True]
    assert done.activities[0]["result"] == vs.COUNTEREXAMPLE
    assert all(run["result"] == "passed" for run in done.activities[0]["runs"])
