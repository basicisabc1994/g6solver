"""Repair 1: custody, terminal execution and revocation at the admission boundaries."""
import hashlib
import threading
import time
from contextlib import contextmanager, nullcontext
from types import SimpleNamespace

import pytest

from g6.core.ledger import digest
from g6.harness import outcome_history as history, patch_review, self_view, session_frame
from g6.harness import verification_search as search
from g6.workforce import receipt_store, repo_tests
from tests.harness.test_patch_review import result

NODE = "test_keep.py::test_keep"
SOURCE = "def test_keep():\n    assert True\n"
SHA = hashlib.sha256(SOURCE.encode()).hexdigest()


def frame():
    events = []
    def write(kind, data):
        events.append(SimpleNamespace(kind=kind, project="a" * 64,
            event_id=hashlib.sha256(str(len(events)).encode()).hexdigest(),
            data={**data, "w_version": 1, "session_id": "b" * 64, "seq": len(events)}))
    return SimpleNamespace(_entry_lock=threading.Lock(), _check_run_index=0, events=events,
        boundary=SimpleNamespace(write=write))


def runner(monkeypatch, **over):
    raw = {**result(failed=[NODE], messages={NODE: "AssertionError"}), "completed": False,
           "source_before": "a" * 64, "receipt": "b" * 64, **over}
    monkeypatch.setattr(receipt_store, "lookup_learning", lambda *a, **kw: {
        "check_digests": {"test_keep.py": SHA}})
    return raw


@pytest.mark.parametrize("mode, completed", [("failed", True), ("passed", True),
    ("timed_out", False), ("crashed", False), ("degraded", False), ("omitted", False),
    ("partial", False), ("collection_stopped", False)])
def test_observer_counts_terminal_execution_independently_of_pass(monkeypatch, tmp_path, mode, completed):
    held = frame()
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    raw = runner(monkeypatch)
    if mode == "passed":
        raw = {**raw, **result([NODE]), "receipt": "b" * 64, "source_before": "a" * 64, "completed": True}
    elif mode in {"timed_out", "crashed"}:
        raw["verdict"] = mode
    elif mode in {"degraded", "collection_stopped"}:
        raw[mode] = True
    elif mode == "partial":
        raw["test_outcomes"][NODE].pop("teardown")
    elif mode == "omitted":
        raw["collected_ids"].append("test_keep.py::test_other")
        raw["omitted_ids"] = ["test_keep.py::test_other"]
        raw["deselected"] = 1
    with session_frame.use(held):
        session_frame.check_observer(tmp_path, [NODE], side="patch", check_sha256=SHA)(raw)
    assert len(held.events) == 1
    assert held.events[0].data["completed"] is completed
    assert self_view.self_view(held.events, clock=lambda: 0.0).checks.executed == int(completed)
    assert raw["completed"] is (mode == "passed")  # Runner semantics are unchanged.


def test_callback_cannot_move_between_sessions(monkeypatch, tmp_path):
    original, later = frame(), frame()
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    raw = runner(monkeypatch)
    with session_frame.use(original):
        notify = session_frame.check_observer(tmp_path, [NODE], side="base", check_sha256=SHA)
        with session_frame.use(later):
            notify(raw)
        assert original.events == later.events == []
        notify(raw)
    assert len(original.events) == 1 and later.events == []


@pytest.mark.parametrize("receipt", [None, {}, {"test_keep.py": "c" * 64}, {"test_keep.py": "bad"}])
def test_observer_drops_missing_or_mismatched_runner_digest(monkeypatch, tmp_path, receipt):
    held = frame()
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    raw = runner(monkeypatch)
    monkeypatch.setattr(receipt_store, "lookup_learning", lambda *a, **kw:
                        None if receipt is None else {"check_digests": receipt})
    with session_frame.use(held):
        session_frame.check_observer(tmp_path, [NODE], side="patch", check_sha256=SHA)(raw)
    assert held.events == []


def test_suite_digest_uses_runner_bytes_for_every_selector(monkeypatch, tmp_path):
    held = frame()
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    other = "test_other.py::test_other"
    sources = {NODE: SHA, other: "c" * 64}
    captured = digest({"checks": [NODE, other], "sources": sources})
    raw = runner(monkeypatch)
    monkeypatch.setattr(receipt_store, "lookup_learning", lambda *a, **kw: {
        "check_digests": {"test_keep.py": SHA, "test_other.py": "c" * 64}})
    with session_frame.use(held):
        session_frame.check_observer(tmp_path, [NODE, other], side="base", check_sha256=captured)(raw)
    assert len(held.events) == 1 and held.events[0].data["check_sha256"] == captured


@pytest.mark.parametrize("runner_sha, emitted", [(SHA, True), ("c" * 64, False), ("bad", False), (None, False)])
def test_raw_runner_digest_needs_no_receipt_and_never_falls_back_on_conflict(monkeypatch, tmp_path,
                                                                         runner_sha, emitted):
    held = frame()
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    raw = runner(monkeypatch, receipt="", check_digests={"test_keep.py": runner_sha})
    # A stored matching digest must not replace conflicting/malformed evidence in this run.
    with session_frame.use(held):
        session_frame.check_observer(tmp_path, [NODE], side="patch", check_sha256=SHA)(raw)
    assert len(held.events) == int(emitted)
    if emitted:
        assert held.events[0].data["completed"] is True
        assert held.events[0].data["check_sha256"] == SHA


def test_receiptless_terminal_failure_is_observed_from_raw_runner_digest(monkeypatch, tmp_path):
    held = frame()
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    raw = runner(monkeypatch, receipt="", check_digests={"test_keep.py": SHA})
    monkeypatch.setattr(receipt_store, "lookup_learning", lambda *a, **kw: None)
    with session_frame.use(held):
        session_frame.check_observer(tmp_path, [NODE], side="patch", check_sha256=SHA)(raw)
    assert self_view.self_view(held.events, clock=lambda: 0.0).checks.executed == 1


@pytest.mark.parametrize("when", ["read", "lock", "never"])
def test_retention_rechecks_permission_inside_admission_lock(monkeypatch, tmp_path, when):
    monkeypatch.setenv("G6_LEARNING", "on")
    monkeypatch.setattr(session_frame, "current", lambda: SimpleNamespace(learning_allowed=lambda: True))
    monkeypatch.setattr(history, "repository_id", lambda root: "a" * 64)
    monkeypatch.setattr(history, "store_path", lambda repository: tmp_path / "history")
    row = {"classification": "counterexample", "check": {"file": "test_keep.py", "source": SOURCE,
           "sha256": SHA, "test": "test_keep"}, "node": NODE, "modules": [], "finding": "prior failure"}
    def read(root):
        if when == "read":
            monkeypatch.setenv("G6_LEARNING", "off")
        return history.History("a" * 64, (row,))
    @contextmanager
    def locked(path):
        if when == "lock":
            monkeypatch.setenv("G6_LEARNING", "off")
        yield
    monkeypatch.setattr(history, "read", read)
    monkeypatch.setattr(receipt_store, "_locked", locked)
    kept = history.retained_checks(SimpleNamespace(repo=tmp_path, files=[]), "R")
    if when == "never":
        assert len(kept[0]) == len(kept[1]) == 1 and kept[2] == []
    else:
        assert kept == ([], {}, [])


def test_admission_uses_the_repository_identity_owned_by_the_history_read(monkeypatch, tmp_path):
    monkeypatch.setattr(history, "learning_reason", lambda: "")
    row = {"classification": "counterexample", "check": {"file": "test_keep.py", "source": SOURCE,
           "sha256": SHA, "test": "test_keep"}, "node": NODE, "modules": [], "finding": "prior failure"}
    monkeypatch.setattr(history, "read", lambda root: history.History("a" * 64, (row,)))
    # Re-resolving the repository after read can lose or change the store being admitted.
    monkeypatch.setattr(history, "repository_id", lambda root: "")
    monkeypatch.setattr(history, "store_path", lambda repository: tmp_path / repository)
    locks = []
    @contextmanager
    def locked(path):
        locks.append(path.name)
        yield
    monkeypatch.setattr(receipt_store, "_locked", locked)
    checks, origins, skipped = history.retained_checks(SimpleNamespace(repo=tmp_path, files=[]), "R")
    assert len(checks) == len(origins) == 1 and skipped == []
    assert locks == ["a" * 64]


@pytest.mark.parametrize("revoke", ["before_first", "during_base", "observer", "attempt", "never"])
def test_each_retained_run_rechecks_learning_and_preserves_started_evidence(monkeypatch, tmp_path, revoke):
    allowed = revoke != "before_first"
    calls, captures = [], []
    one = search.ProposedCheck(id="kept", requirement_id="R", intent="preserve", file="test_keep.py",
                               source=SOURCE, test="test_keep")
    origin = search.Origin(label="retained", retained_check=one, retained_digest=digest(one.model_dump()),
                           about={"origin": "retained"})
    monkeypatch.setattr(history, "learning_reason", lambda: "" if allowed else "Learning held: revoked")
    def observe(*a, **kw):
        nonlocal allowed
        captures.append(len(calls))
        if revoke == "observer":
            allowed = False
        return lambda raw: None
    def attempt():
        nonlocal allowed
        if revoke == "attempt":
            allowed = False
        return True
    def run(*a, **kw):
        nonlocal allowed
        calls.append(kw["at_base"])
        if revoke == "during_base":
            allowed = False
        return {}
    monkeypatch.setattr(session_frame, "check_observer", observe)
    monkeypatch.setattr(search, "_run_check", run)
    monkeypatch.setattr(search, "reading", lambda *a: {"result": "passed", "verdict": "passed",
                        "detail": "", "seconds": 0.25, "tree_digest": "d" * 64})
    monkeypatch.setattr(search, "_guarded", lambda change, ran, found: found)
    monkeypatch.setattr(search, "_found", lambda *a: None)
    done = search.search(SimpleNamespace(repo=tmp_path, base_commit="e" * 40), [one], {"kept": "test_keep.py"},
                         deadline=time.monotonic() + 120, artifact="d" * 64, origins={"kept": origin}, attempts=attempt)
    assert calls == ([True, False] if revoke == "never" else [True] if revoke == "during_base" else [])
    assert captures[:len(calls)] == list(range(len(calls)))  # Capture precedes every run.
    if revoke == "during_base":
        assert done.activities[0]["runs"][0]["result"] == "passed"
    if revoke != "never":
        assert done.activities[0]["result"] == "skipped" and "held" in done.activities[0]["reason"]
        reply = {"assessment": {"completion": {"activities": done.activities}}}
        monkeypatch.setattr(history, "take_notice", lambda root: "")
        note = history.disclose(reply, tmp_path)["assessment"]["completion"]["learning"]["note"]
        assert "became held during the review" in note
        assert "no outcomes recorded or retained checks reused" not in note


def test_disclosure_rechecks_hold_after_notice(monkeypatch, tmp_path):
    monkeypatch.setenv("G6_LEARNING", "on")
    monkeypatch.setattr(session_frame, "current", lambda: SimpleNamespace(learning_allowed=lambda: True))
    def notice(root):
        monkeypatch.setenv("G6_LEARNING", "off")
        return ""
    monkeypatch.setattr(history, "take_notice", notice)
    reply = {"assessment": {"completion": {"activities": [{"origin": "retained", "runs": [
        {"on": "base commit", "result": "passed"}]}]}}}
    note = history.disclose(reply, tmp_path)["assessment"]["completion"]["learning"]["note"]
    assert "became held during the review" in note and "no outcomes recorded" not in note


def test_review_observer_is_bound_before_runner_changes_frame(monkeypatch, tmp_path):
    original, later = frame(), frame()
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    (tmp_path / "test_keep.py").write_text(SOURCE, encoding="utf-8", newline="\n")
    raw = runner(monkeypatch)
    def run(*a, **kw):
        session_frame._CURRENT.set(later)
        return raw
    monkeypatch.setattr(repo_tests, "run", run)
    with session_frame.use(original):
        assert patch_review._execute(tmp_path, [NODE], timeout_s=30) is raw
    assert original.events == later.events == []


def test_base_review_requests_runner_owned_digest_evidence(monkeypatch, tmp_path):
    calls, seen = [], []
    raw = {**result([NODE]), "check_digests": {"test_keep.py": SHA}, "receipt": ""}
    monkeypatch.setattr(repo_tests, "run_at_base", lambda *a, **kw: calls.append(kw) or raw)
    monkeypatch.setattr(session_frame, "check_observer", lambda *a, **kw: seen.append)
    assert patch_review._execute_at_base(SimpleNamespace(repo=tmp_path), [NODE], timeout_s=30) is raw
    assert calls[0].get("receipt", False) is False
    assert seen == [raw] and seen[0]["check_digests"] == {"test_keep.py": SHA}


def test_old_test_observers_capture_raw_digests_without_changing_run_options(monkeypatch, tmp_path):
    calls, captures, seen = [], [], []
    monkeypatch.setattr(repo_tests.time, "monotonic", lambda: 1.0)
    monkeypatch.setattr(repo_tests, "repository_copy", lambda *a, **kw: nullcontext(tmp_path))
    monkeypatch.setattr(repo_tests, "_base_revision", lambda *a, **kw: nullcontext())
    monkeypatch.setattr(repo_tests, "interpreter", lambda *a: "unused")
    def run(root, ids, **kw):
        calls.append(kw)
        return {**result([NODE]), "check_digests": {"test_keep.py": SHA}, "receipt": ""}
    def observe(root, ids, *, side):
        captures.append((side, len(calls)))
        return seen.append
    monkeypatch.setattr(repo_tests, "_run", run)
    change = SimpleNamespace(repo=tmp_path, before={"test_keep.py": SOURCE}, renamed={},
                             base_commit="a" * 40, sources=None)
    repo_tests.run_before(change, timeout_s=30, observer=observe)
    assert captures == [("base", 0), ("patch", 1)]
    assert len(calls) == 2 and all(kw.get("receipt", False) is False for kw in calls)
    assert all(raw["check_digests"] == {"test_keep.py": SHA} for raw in seen) and len(seen) == 2
    observed_calls = calls[:]
    calls.clear()
    repo_tests.run_before(change, timeout_s=30)
    assert calls == observed_calls


@pytest.mark.parametrize("entry", ["record_check", "record_stated", "take_notice"])
def test_held_store_entry_does_not_read_receipts_or_store(monkeypatch, entry):
    monkeypatch.setenv("G6_LEARNING", "off")
    def unreadable(*a, **kw):
        pytest.fail("held learning accessed the store")
    monkeypatch.setattr(receipt_store, "lookup_learning", unreadable)
    monkeypatch.setattr(history, "repository_id", unreadable)
    if entry == "record_check":
        history.record_check(None, None, NODE, {}, None, "not_refuted")
    elif entry == "record_stated":
        history.record_stated(None, {NODE: SOURCE}, [{}], artifact="a" * 64)
    else:
        assert history.take_notice(None) == ""


def test_a_retained_hold_stays_latched_and_does_not_stop_new_proposals(monkeypatch, tmp_path):
    checks = [search.ProposedCheck(id=ident, requirement_id="R", intent="preserve", file="test_keep.py",
                                 source=SOURCE, test="test_keep") for ident in ("kept1", "kept2", "proposal")]
    origins = {one.id: search.Origin(label="retained", retained_check=one,
               retained_digest=digest(one.model_dump()), about={"origin": "retained"}) for one in checks[:2]}
    reasons = iter(["", "Learning held: revoked", ""])
    monkeypatch.setattr(history, "learning_reason", lambda: next(reasons))
    calls = []
    monkeypatch.setattr(session_frame, "check_observer", lambda *a, **kw: lambda ran: None)
    def run(change, placed, source, node, **kw):
        calls.append((placed, kw["at_base"]))
        return {}
    monkeypatch.setattr(search, "_run_check", run)
    monkeypatch.setattr(search, "reading", lambda *a: {"result": "passed", "verdict": "passed",
                        "detail": "", "seconds": 0.25, "tree_digest": "d" * 64})
    monkeypatch.setattr(search, "_guarded", lambda change, raw, found: found)
    monkeypatch.setattr(search, "_found", lambda *a: None)
    done = search.search(SimpleNamespace(repo=tmp_path, base_commit="e" * 40), checks,
                         {one.id: one.id + ".py" for one in checks}, deadline=time.monotonic() + 120,
                         artifact="d" * 64, origins=origins)
    assert calls == [("kept1.py", True), ("proposal.py", False), ("proposal.py", True)]
    assert [a["result"] for a in done.activities] == ["skipped", "skipped", "not_refuted"]


@pytest.mark.parametrize("result_name, matching, count", [("passed", True, 1), ("failed", True, 1),
    ("error", True, 0), ("passed", False, 0)])
def test_observation_runs_keep_the_same_digest_and_terminal_rules(monkeypatch, tmp_path, result_name, matching, count):
    held = frame()
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    runner(monkeypatch)
    raw = {"verdict": repo_tests.OBSERVED_VERDICTS[result_name], "said": "", "seconds": 0.25,
           "g6_observation": {"result": result_name, "detail": "synthetic observation"},
           "source_before": "a" * 64, "receipt": "b" * 64, "isolation": {"backend": "synthetic"}}
    assert repo_tests.read_observation(raw) is not None
    with session_frame.use(held):
        session_frame.check_observer(tmp_path, [NODE], side="patch", check_sha256=SHA if matching else "c" * 64)(raw)
    assert self_view.self_view(held.events, clock=lambda: 0.0).checks.executed == (count if matching else None)
    assert len(held.events) == int(matching)
