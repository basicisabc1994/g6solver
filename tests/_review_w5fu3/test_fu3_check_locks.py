"""Review 3: does running a delete row's check before the write (FU2-1, lifecycle.py:1050-1051) take a lock it did not
take before, or one out of order?

At 92c52963, with a non-regular receipt lock, a delete row was never checked, so it took no lock. Now `_deletion`'s
check runs in that state too: `_session_holds` (writer gate, then index lock, per session) and `_holds` (each bound
chain's lock, one at a time). This traces every `_locked` call made by `apply_corrections` in both lock states and
asserts: no receipt lock in the non-regular state; no lock re-taken while held; every nested lock ranked after each
lock held (C < R < SW < SI < chain); and the non-regular trace equals the plain trace with R removed.
"""
import hashlib
import json
from contextlib import contextmanager

import pytest

from g6.harness.workflow import _store, lifecycle, policy, record as record_module, session_store, typed_writer
from g6.harness.workflow.record import ProjectRecord


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


PROJECT = sha("fu3 check locks project")
TASK = sha("fu3 check locks task")
SESSION = "d" * 64
BASE = sha("baseline")
MODULES = (lifecycle, _store, session_store, typed_writer, record_module)


def rank(path):
    name = path.name
    if name == "corrections":
        return 0, "C"
    if name == policy.RECEIPTS:
        return 1, "R"
    if name.endswith(policy.SESSION_WRITER):
        return 2, "SW"
    if path.parent.name == policy.SESSIONS and name.endswith(policy.SESSION_SUFFIX):
        return 3, "SI"
    return 4, "chain:" + ("<run>" if path.parent.name == "runs" else name)


def build(folder_lock):
    from tests.workflow.w5_contract_fixture import sample

    record = ProjectRecord(PROJECT)
    run = record.start_run(TASK, "loop_session", "origin", baseline_sha256=BASE)
    payload = sample("hook_observed")
    for name in ("w_version", "session_id", "seq", "phase"):
        payload.pop(name, None)
    assert typed_writer.append_typed(record, TASK, run, "hook_observed", session_id=SESSION, phase="unknown",
                                     data=payload).status == "written"
    target = record.events(task=TASK)[0].event_id
    corrections = record.root / policy.CORRECTIONS
    corrections.write_text(json.dumps({"schema": lifecycle.CORRECTIONS_SCHEMA, "corrections": [
        {"target": target, "action": "annotate", "note": "first", "by": "person"}]}), encoding="utf-8")
    assert lifecycle.apply_corrections(PROJECT)["status"] == "applied"      # an annotations chain now exists
    assert (record.root / "sessions" / (SESSION + policy.SESSION_SUFFIX)).exists()
    if folder_lock:
        lock = record.root / (policy.RECEIPTS + policy.LOCK)
        lock.unlink()                       # the first apply made a regular lock file; a folder takes its place
        lock.mkdir()
    corrections.write_text(json.dumps({"schema": lifecycle.CORRECTIONS_SCHEMA, "corrections": [
        {"target": target, "action": "annotate", "note": "second", "by": "person"},
        {"action": "delete", "scope": "task", "id": sha("a task this record never held"), "by": "person"}]}),
        encoding="utf-8")
    return record


def trace(monkeypatch):
    real = lifecycle._locked
    held, log, bad = [], [], []

    @contextmanager
    def traced(path):
        r, label = rank(path)
        if any(str(path) == str(h) for h, _ in held):
            bad.append(f"re-taken while held: {label}")
        if held and r <= max(hr for _, hr in held):
            bad.append(f"{label} taken while holding {[rank(h)[1] for h, _ in held]}")
        log.append(label)
        with real(path):
            held.append((path, r))
            try:
                yield
            finally:
                held.pop()
    for module in MODULES:
        if hasattr(module, "_locked"):
            monkeypatch.setattr(module, "_locked", traced)
    return log, bad


@pytest.mark.parametrize("folder_lock", [False, True], ids=["plain", "folder"])
def test_fu3_the_delete_check_takes_only_locks_in_order_and_never_the_receipt_lock_when_it_is_not_regular(
        home, monkeypatch, folder_lock):
    build(folder_lock)
    log, bad = trace(monkeypatch)
    result = lifecycle.apply_corrections(PROJECT)
    assert result["status"] == "refused" and result["applied"] == 0, result
    assert bad == [], (bad, log)
    assert ("R" in log) is (not folder_lock), log
    assert "SW" in log and "SI" in log and any(x.startswith("chain:" + policy.ANNOTATIONS) for x in log), log


def test_fu3_the_folder_state_trace_is_the_plain_trace_without_the_receipt_lock(home, monkeypatch, tmp_path):
    logs = {}
    for folder_lock in (False, True):
        monkeypatch.setenv("G6_HOME", str(tmp_path / f"home-{folder_lock}"))
        build(folder_lock)
        with monkeypatch.context() as m:
            log, bad = trace(m)
            lifecycle.apply_corrections(PROJECT)
        assert bad == []
        logs[folder_lock] = log
    assert [x for x in logs[False] if x != "R"] == logs[True], logs
