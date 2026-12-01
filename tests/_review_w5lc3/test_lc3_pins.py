"""Lifecycle follow-up review 3: tests that pin stated rules whose lines survived mutation (each passes at be5fa2e3).

- M11 (lifecycle.py:621-623, receipt write and export drop swapped) survived the workflow tests: rule I-3, "a deletion
  removes nothing before its deletion_unfinished line is written", had no test.
- M6 (lifecycle.py:517, `and not isinstance(bad, TimeoutError)` dropped) survived: "If a writer holds a session's
  gate ... the deletion is unfinished and asking again finishes it" had no test for project deletion.
"""
import hashlib
import threading

from g6.harness.workflow import lifecycle, policy, typed_schema, typed_writer
from g6.harness.workflow.record import ProjectRecord
from g6.harness.workflow.session_store import session_path
from g6.workforce.receipt_store import _locked


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


PROJECT = sha("lc3 pins project")
TASK = sha("lc3 pins task")
SESSION = "e" * 64
COMMON = ("w_version", "session_id", "seq", "phase", "invocation_id", "elapsed_ms")


def sample(kind):
    def value(spec):
        return {"H": "a" * 64, "U": 1, "N": 0.5, "P": 0.5, "B": False, "H[]": ["a" * 64]}.get(
            spec, spec[2:-1].split(",")[0])
    return {key: value(spec) for key, spec in typed_schema.REGISTRY[kind].items()
            if key not in COMMON and not spec.endswith("?")}


def test_pin_m11_a_failed_first_receipt_write_removes_nothing_not_even_the_export(home, monkeypatch):
    record = ProjectRecord(PROJECT)
    record.start_run(TASK, "loop_session", "origin", baseline_sha256=sha("b"))
    lifecycle.export(PROJECT)

    def refuse(rec, rows):
        raise PermissionError("receipts cannot be written")
    monkeypatch.setattr(lifecycle, "_write_receipts", refuse)
    reply = lifecycle.delete(PROJECT, scope="task", ident=TASK, by="reviewer")
    assert reply["status"] == "incomplete" and reply["removed"] == 0, reply
    assert (record.root / policy.INSPECTION).exists() and (record.root / policy.RECORD_MD).exists()
    assert TASK in record.tasks()


def test_pin_m21_a_withdrawal_leaves_no_accounting_where_there_was_none(home, monkeypatch):
    """M21 (typed_writer.py:155, `_remove(missing)` dropped) survived: the contract's "A file that was not there before
    the reservation is not there after the withdrawal" had no test with only one of the pair present."""
    record = ProjectRecord(PROJECT)
    first = record.start_run(TASK, "loop_session", "origin", baseline_sha256=sha("b"))
    second = record.start_run(TASK, "loop_session", "origin-2", baseline_sha256=sha("b"))
    assert typed_writer.append_typed(record, TASK, first, "hook_observed", session_id=SESSION, phase="unknown",
                                     data=sample("hook_observed")).status == "written"
    index = session_path(record, SESSION)
    usage = index.with_name(SESSION + policy.SESSION_ACCOUNTING)
    usage.unlink()                                  # an index ahead of missing accounting (a stated, valid state)
    before = index.read_bytes()
    real = typed_writer.reserve_sequence

    def reserve(*args, **kwargs):
        seq = real(*args, **kwargs)
        for path in record.run_chain(TASK, second).files():     # the run is deleted right after the reservation
            if path.exists():
                path.unlink()
        return seq
    monkeypatch.setattr(typed_writer, "reserve_sequence", reserve)
    result = typed_writer.append_typed(record, TASK, second, "hook_observed", session_id=SESSION, phase="unknown",
                                       data=sample("hook_observed"))
    assert result.missing == ("envelope_invalid",), result
    assert index.read_bytes() == before and not usage.exists(), (index.read_bytes() == before, usage.exists())


def test_pin_m6_project_deletion_with_a_held_session_gate_is_unfinished_and_keeps_that_session(home):
    record = ProjectRecord(PROJECT)
    run = record.start_run(TASK, "loop_session", "origin", baseline_sha256=sha("b"))
    assert typed_writer.append_typed(record, TASK, run, "hook_observed", session_id=SESSION, phase="unknown",
                                     data=sample("hook_observed")).status == "written"
    index = session_path(record, SESSION)
    release, held = threading.Event(), threading.Event()

    def hold():                                     # a writer in another server holds the session's gate
        with _locked(index.with_name(SESSION + policy.SESSION_WRITER)):
            held.set()
            release.wait(60)
    holder = threading.Thread(target=hold, daemon=True)
    holder.start()
    assert held.wait(5)
    try:
        reply = lifecycle.delete(PROJECT, scope="project", ident=PROJECT, by="reviewer")
        still = index.exists()
    finally:
        release.set()
        holder.join(10)
    assert reply["status"] == "incomplete" and still, (reply["status"], still)
    assert lifecycle.delete(PROJECT, scope="project", ident=PROJECT, by="reviewer")["status"] == "deleted"
    assert not index.exists()
