"""Repair 2: optional observation, review-local writes and a held stability repeat."""
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from g6.core.ledger import ChainLedger, digest
from g6.harness import outcome_history as history, patch_review, session_frame
from g6.harness import verification_search as search
from g6.workforce import receipt_store, repo_tests
from tests.harness.test_patch_review import result

NODE = "test_keep.py::test_keep"
SOURCE = "def test_keep():\n    assert True\n"
SHA = "a" * 64


@pytest.mark.parametrize("entry, receipt", [("patch", True), ("base", False)])
def test_review_observers_preserve_run_arguments_and_deliver_raw_digest(monkeypatch, tmp_path, entry, receipt):
    calls, seen = [], []
    raw = {**result([NODE]), "receipt": "", "check_digests": {"test_keep.py": SHA}}
    monkeypatch.setattr(repo_tests, "run", lambda *a, **kw: calls.append((a, kw)) or raw)
    monkeypatch.setattr(repo_tests, "run_at_base", lambda *a, **kw: calls.append((a, kw)) or raw)
    change = SimpleNamespace(repo=tmp_path)
    def execute():
        return (patch_review._execute(tmp_path, [NODE], timeout_s=30) if entry == "patch" else
                patch_review._execute_at_base(change, [NODE], timeout_s=30))
    monkeypatch.setattr(session_frame, "check_observer", lambda *a, **kw: lambda raw: None)
    assert execute() is raw
    baseline = calls[:]
    calls.clear()
    monkeypatch.setattr(session_frame, "check_observer", lambda *a, **kw: seen.append)
    assert execute() is raw
    assert calls == baseline and calls[0][1].get("receipt", False) is receipt
    assert seen == [raw] and seen[0]["check_digests"] == {"test_keep.py": SHA}


def test_search_observer_preserves_each_runs_options_and_raw_evidence(monkeypatch, tmp_path):
    calls, seen = [], []
    raw = {"check_digests": {"test_keep.py": SHA}, "receipt": ""}
    monkeypatch.setattr(search, "_clock", lambda: 0.0)
    monkeypatch.setattr(search, "_run_check", lambda *a, **kw: calls.append((a, kw)) or raw)
    monkeypatch.setattr(search, "reading", lambda *a: {"result": "passed", "verdict": "passed",
        "detail": "fixture pass", "seconds": 0.25, "tree_digest": SHA})
    monkeypatch.setattr(search, "_guarded", lambda change, raw, found: found)
    monkeypatch.setattr(search, "_found", lambda *a: None)
    one = search.ProposedCheck(id="proposal", requirement_id="R", intent="preserve", file="test_keep.py",
                               source=SOURCE, test="test_keep")
    change = SimpleNamespace(repo=tmp_path, base_commit="c" * 40)
    def execute():
        return search.search(change, [one], {one.id: "test_keep.py"}, deadline=120.0, artifact=SHA)
    monkeypatch.setattr(session_frame, "check_observer", lambda *a, **kw: lambda raw: None)
    baseline = execute()
    baseline_calls = calls[:]
    calls.clear()
    monkeypatch.setattr(session_frame, "check_observer", lambda *a, **kw: seen.append)
    actual = execute()
    assert actual == baseline and calls == baseline_calls
    assert [kw["at_base"] for _, kw in calls] == [False, True]
    assert seen == [raw, raw] and all(ran["check_digests"] == {"test_keep.py": SHA} for ran in seen)


def allow_records(monkeypatch, tmp_path):
    monkeypatch.setenv("G6_LEARNING", "on")
    monkeypatch.setattr(session_frame, "current", lambda: SimpleNamespace(learning_allowed=lambda: True))
    monkeypatch.setattr(history, "repository_id", lambda root: "b" * 64)
    monkeypatch.setattr(history, "store_path", lambda repository: tmp_path / "outcomes.jsonl")
    monkeypatch.setattr(history, "_admitted", lambda row, repository: True)


def note(root):
    reply = {"assessment": {"completion": {"activities": []}}}
    return history.disclose(reply, root)["assessment"]["completion"]["learning"]["note"]


@pytest.mark.parametrize("steps, count", [("record,off", 1), ("off,record", 0),
    ("record,off,record", 1), ("record,off,on,record,off", 2), ("off", 0)])
def test_disclosure_counts_only_writes_before_each_hold(monkeypatch, tmp_path, steps, count):
    allow_records(monkeypatch, tmp_path)
    with history.review_records():
        for index, step in enumerate(steps.split(",")):
            if step == "record":
                history._record(tmp_path, {"fixture": index})
            else:
                monkeypatch.setenv("G6_LEARNING", step)
        def held_read(*a, **kw):
            pytest.fail("held disclosure read history or repository identity")
        monkeypatch.setattr(history, "read", held_read)
        monkeypatch.setattr(history, "repository_id", held_read)
        monkeypatch.setattr(history, "store_path", held_read)
        for _ in range(2):
            found = note(tmp_path)
            assert "held" in found.lower() and "G6_LEARNING=off" in found
            if count:
                assert f"{count} outcome(s) recorded earlier in this review." in found
                assert "no outcomes recorded" not in found
            else:
                assert "no outcomes recorded" in found


@pytest.mark.parametrize("mode", ["duplicate", "write-failed", "held-under-lock"])
def test_disclosure_count_requires_a_new_successful_append(monkeypatch, tmp_path, mode):
    allow_records(monkeypatch, tmp_path)
    with history.review_records():
        if mode == "duplicate":
            history._record(tmp_path, {"fixture": 1})
            history._record(tmp_path, {"fixture": 1})
        elif mode == "write-failed":
            def fail(*a, **kw):
                raise OSError("fixture write failed")
            monkeypatch.setattr(ChainLedger, "append", fail)
            with pytest.raises(OSError, match="fixture write failed"):
                history._record(tmp_path, {"fixture": 1})
        else:
            @contextmanager
            def held_lock(path):
                monkeypatch.setenv("G6_LEARNING", "off")
                yield
            monkeypatch.setattr(receipt_store, "_locked", held_lock)
            history._record(tmp_path, {"fixture": 1})
        monkeypatch.setenv("G6_LEARNING", "off")
        found = note(tmp_path)
        assert ("1 outcome(s) recorded earlier in this review." in found) is (mode == "duplicate")
        assert ("no outcomes recorded" in found) is (mode != "duplicate")


def test_review_record_counts_are_nested_and_reset_even_on_refusal(monkeypatch, tmp_path):
    allow_records(monkeypatch, tmp_path)
    invocations = []
    def refuse(*a, **kw):
        monkeypatch.setenv("G6_LEARNING", "off")
        assert "no outcomes recorded" in note(tmp_path)
        monkeypatch.setenv("G6_LEARNING", "on")
        invocations.append(1)
        history._record(tmp_path, {"inner": len(invocations)})
        monkeypatch.setenv("G6_LEARNING", "off")
        assert "1 outcome(s) recorded earlier in this review." in note(tmp_path)
        raise patch_review._Refused("G6_E_INPUT_VALIDATION", "fixture refusal")
    monkeypatch.setattr(patch_review, "_inputs", refuse)
    with history.review_records():
        history._record(tmp_path, {"outer": 1})
        history._record(tmp_path, {"outer": 2})
        for _ in range(2):
            patch_review.review_patch(tmp_path, task="fixture", requirements=[])
            assert "2 outcome(s) recorded earlier in this review." in note(tmp_path)
    with history.review_records():
        assert "no outcomes recorded" in note(tmp_path)


def test_another_roots_write_is_not_a_fact_about_this_review(monkeypatch, tmp_path):
    allow_records(monkeypatch, tmp_path)
    with history.review_records():
        history._record(tmp_path / "one", {"fixture": 1})
        monkeypatch.setenv("G6_LEARNING", "off")
        assert "no outcomes recorded" in note(tmp_path / "two")


@pytest.mark.parametrize("hold", ["environment", "installation", "never"])
def test_stability_repeat_hold_preserves_evidence_and_never_asserts_a_difference(monkeypatch, tmp_path, hold):
    allowed = True
    calls = []
    reason = "Learning held: " + ("G6_LEARNING=off" if hold == "environment" else "installation protection")
    monkeypatch.setattr(history, "learning_reason", lambda: "" if allowed else reason)
    monkeypatch.setattr(search, "_clock", lambda: 0.0)
    monkeypatch.setattr(session_frame, "check_observer", lambda *a, **kw: lambda raw: None)
    one = search.ProposedCheck(id="kept", requirement_id="R", intent="preserve", file="test_keep.py",
                               source=SOURCE, test="test_keep")
    origin = search.Origin(label="retained", template="differential.v1", refuted_by_difference=True,
                           about={"origin": "retained"}, retained_check=one,
                           retained_digest=digest(one.model_dump()))
    def run(*a, **kw):
        nonlocal allowed
        calls.append(kw["at_base"])
        if not kw["at_base"] and hold != "never":
            allowed = False
        return {"base": kw["at_base"]}
    monkeypatch.setattr(search, "_run_check", run)
    monkeypatch.setattr(search, "reading", lambda raw, node: {"result": "passed", "verdict": "passed",
        "detail": "fixture pass", "seconds": 0.25, "tree_digest": SHA,
        "observations": [{"input": "x", "output": 1 if raw["base"] else 2}]})
    monkeypatch.setattr(search, "_guarded", lambda change, raw, found: found)
    monkeypatch.setattr(search, "_found", lambda *a: None)
    done = search.search(SimpleNamespace(repo=tmp_path, base_commit="c" * 40), [one], {one.id: "test_keep.py"},
                         deadline=120.0, artifact=SHA, origins={one.id: origin})
    activity = done.activities[0]
    if hold == "never":
        assert calls == [True, False, True] and activity["result"] == search.COUNTEREXAMPLE
        return
    assert calls == [True, False]
    assert [run["result"] for run in activity["runs"]] == ["passed", "passed", "skipped"]
    assert activity["runs"][-1]["reason"] == reason
    assert activity["result"] == "skipped" and activity["reason"] == reason
    assert reason in activity["detail"] and "time" not in activity["detail"]
    assert activity["seconds"] == 0.5 and "differences" not in activity
    assert done.defects == [] and done.questions == []
