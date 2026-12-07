"""Review 4, finding LC4-1: a retry admitted only by its deletion_unfinished line completes while a bound chain is busy.

The storage policy: "If a file of the record is in use and G6 cannot tell whether anything holds the scope, nothing is
removed or written and the reply says to ask again." The repair (4d94b6e9) added `line_only`: a busy `_holds` sets
`held = False`, so with the request's own unfinished line present the retry is treated as line-only and completes
`deleted`, leaving the bound entries the first request could not strip.

Natural path used here: a run expires (its events are old) while a newer correction of it is kept; the person deletes
the run; the annotation chain is busy when the deletion strips it (deletion_unfinished line written); the person asks
again while the chain is still busy.
"""
import hashlib
import threading
from datetime import UTC, datetime

from g6.core.cloud_consent import sha256
from g6.core.ledger import digest
from g6.harness.workflow import _store, lifecycle, policy
from g6.harness.workflow.record import Event, ProjectRecord, event_id, format_time, workflow_source
from g6.workforce.receipt_store import _locked


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


PROJECT = sha("lc4 line-only busy project")
TASK = sha("lc4 line-only busy task")


def note_on(record, target, text):
    """The annotation apply_corrections writes (lifecycle._annotation), dated now."""
    kind = "annotation"
    return Event(project=record.project, task=target.task, run=target.run, kind=kind,
                 event_id=event_id(target.run, kind, digest([target.event_id, text, "person"])),
                 at=format_time(datetime.now(UTC)), provenance="attributed_label",
                 sources=(workflow_source(record.project),), baseline_sha256=target.baseline_sha256,
                 artifact_sha256=target.artifact_sha256, data={"target": target.event_id, "note": text, "by": "person"})


def a_corrected_run_that_expired():
    record = ProjectRecord(PROJECT)
    run = record.start_run(TASK, "loop_session", "origin", baseline_sha256=sha("b"), at="2020-01-01T00:00:00Z")
    target = record.events(task=TASK, run=run)[0]
    assert record.annotate(note_on(record, target, "a note"))
    lifecycle.expire(PROJECT)                               # the run's events are old; the newer note is kept
    assert not record.run_chain(TASK, run).path.exists()
    assert [n.run for n in record.annotations(TASK)] == [run]
    return record, run


def first_request_meets_a_busy_chain(monkeypatch, run):
    real = _store.Chain.keep

    def busy(self, kept):
        raise _store.RecordLockFailed("its lock could not be acquired")   # what keep raises on a lock timeout
    monkeypatch.setattr(_store.Chain, "keep", busy)
    first = lifecycle.delete(PROJECT, scope="run", ident=run, by="person")
    monkeypatch.setattr(_store.Chain, "keep", real)
    assert first["status"] == "incomplete"
    assert reasons(run) == ["deletion_unfinished"]


def reasons(run):
    return [r["reason"] for r in lifecycle.receipts(PROJECT) if r["scope_id_sha256"] == sha256(run)]


def test_lc4_1_a_retry_while_the_bound_chain_is_still_busy_is_not_reported_deleted(home, monkeypatch):
    record, run = a_corrected_run_that_expired()
    first_request_meets_a_busy_chain(monkeypatch, run)
    chain = record.annotation_chain(TASK)
    release, held = threading.Event(), threading.Event()

    def hold():                                             # another G6 process reads the annotations
        with _locked(chain.path):
            held.set()
            release.wait(60)
    holder = threading.Thread(target=hold, daemon=True)
    holder.start()
    assert held.wait(5)
    try:
        second = lifecycle.delete(PROJECT, scope="run", ident=run, by="person")
    finally:
        release.set()
        holder.join(10)
    left = [n.run for n in record.annotations(TASK)]
    assert second["status"] == "incomplete", (second, "annotations still bound to the run:", left, reasons(run))


def test_lc4_1_control_the_same_retry_with_the_chain_free_strips_the_note(home, monkeypatch):
    record, run = a_corrected_run_that_expired()
    first_request_meets_a_busy_chain(monkeypatch, run)
    second = lifecycle.delete(PROJECT, scope="run", ident=run, by="person")
    assert second["status"] == "deleted"
    assert [n.run for n in record.annotations(TASK)] == []
    assert reasons(run) == ["deletion_requested"]
    assert (record.root / policy.RECEIPTS).exists()
