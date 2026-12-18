"""Review 2 of w4c-fu2: new probes. Production is imported only from the runner's git archive of REV.

Real ProjectRecords, receipts, journals and OS mutexes; filesystem errors are injected at the OS call, or real
renames are scheduled. No recorded event is altered and no approval reader's return value is replaced.
"""
from dataclasses import replace
import errno
import json
import os
from pathlib import Path

import pytest

from g6.core.ledger import ChainLedger
from g6.core.storage import state_path
from g6.harness.workflow import _store
from g6.harness.workflow._store import Chain, RecordUnreadable
from g6.harness.workflow.record import Event, EventRefused, ProjectRecord, workflow_source
from g6.harness.workflow.typed_writer import append_typed
from tests.harness import test_improvement as T
from tests.harness.test_improvement_repair1 import Crash
from tests._review_w4cfur3.test_probes import approvals, disk_session, next_frame, pending  # noqa: F401
from tests.workflow.kit import OTHER_PROJECT, OTHER_TASK, PROJECT, TASK, event, started

RECEIPT = "a" * 64


@pytest.fixture
def record(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    return ProjectRecord(PROJECT)


def typed_approval(record, task, run, receipt=RECEIPT, session="d" * 64):
    return append_typed(record, task, run, "candidate_approval", session_id=session, phase="unknown",
                        data=dict(gate_event="b" * 64, candidate_sha256="c" * 64, actor="person",
                                  result="approved", generation=0, approval_sha256=receipt))


def raw_approval(run, native="raw", *, task=TASK, project=PROJECT, receipt=RECEIPT):
    return event(run, "candidate_approval", native, task=task, project=project,
                 data={"result": "approved", "approval_sha256": receipt})


def locator_path(receipt=RECEIPT):
    return state_path("improvement", "record_approvals", receipt + ".json")


# -- (a)/(b) settlement: present then missing is unknown; consistent absence alone is void ---------------------------

@pytest.mark.parametrize("call", ["read_bytes", "open"])
def test_settlement_ledger_vanishing_at_read_is_unknown(disk_session, monkeypatch, call):
    """exists() and stat() succeed; the file is gone when the core loader reads it."""
    s = disk_session
    made, decision, receipt, path = pending(s, monkeypatch)
    record = s.frame.boundary.record
    first, = approvals(record)
    ledger_path = record.run_chain(first.task, first.run).path
    frame = next_frame(s, monkeypatch)
    saved, before = path.read_bytes(), s.imp._State().rows()
    original = getattr(Path, call)
    hit = []

    def vanished(file, *args, **kwargs):
        if _store._settling.get() and Path(file) == ledger_path:
            hit.append(True)
            raise FileNotFoundError(errno.ENOENT, "injected late read failure", str(file))
        return original(file, *args, **kwargs)

    harness = T.surface(s.imp, made).harness(s.imp.WORKFLOW)
    with monkeypatch.context() as patch:
        patch.setattr(Path, call, vanished)
        got = s.imp.approve(decision, frame=frame, harness=harness)
    if call == "read_bytes":
        assert hit, "the settlement loader never read the ledger with read_bytes"
    if not hit:
        pytest.skip("this revision does not read the ledger through " + call)
    assert got.status == "blocked" and got.detail.get("code") == "G6_E_WORKFLOW_RECORD_UNREADABLE", got
    assert path.read_bytes() == saved
    assert s.imp._State().rows() == before
    retry = s.imp.approve(decision, frame=frame, harness=harness)
    assert retry.status == "approved" and retry.event.status == "duplicate"
    assert retry.event.event_id == first.event_id
    assert len(approvals(record) + approvals(frame.boundary.record)) == 1


def test_settlement_listed_run_gone_before_plain_check_is_unknown(disk_session, monkeypatch):
    """The runs listing saw the file; it is gone at the strict per-file check: never void."""
    s = disk_session
    made, decision, receipt, path = pending(s, monkeypatch)
    record = s.frame.boundary.record
    first, = approvals(record)
    ledger_path = record.run_chain(first.task, first.run).path
    backup = s.tmp / "saved-run-plain"
    frame = next_frame(s, monkeypatch)
    saved, before = path.read_bytes(), s.imp._State().rows()
    present = _store._present
    moved = []

    def move_first(file):
        if _store._settling.get() and Path(file) == ledger_path and not moved:
            ledger_path.rename(backup)
            moved.append(True)
        return present(file)

    harness = T.surface(s.imp, made).harness(s.imp.WORKFLOW)
    with monkeypatch.context() as patch:
        patch.setattr(_store, "_present", move_first)
        try:
            got = s.imp.approve(decision, frame=frame, harness=harness)
        finally:
            if moved:
                backup.rename(ledger_path)
    assert moved
    assert got.status == "blocked" and got.detail.get("code") == "G6_E_WORKFLOW_RECORD_UNREADABLE", got
    assert path.read_bytes() == saved
    assert s.imp._State().rows() == before
    retry = s.imp.approve(decision, frame=frame, harness=harness)
    assert retry.status == "approved" and retry.event.event_id == first.event_id
    assert len(approvals(record) + approvals(frame.boundary.record)) == 1


def test_settlement_scope_does_not_leak_after_unknown(disk_session, monkeypatch):
    """After a refused settlement, ordinary reads see a missing ledger as empty history again."""
    s = disk_session
    made, decision, receipt, path = pending(s, monkeypatch)
    record = s.frame.boundary.record
    first, = approvals(record)
    ledger_path = record.run_chain(first.task, first.run).path
    frame = next_frame(s, monkeypatch)
    stat = Path.stat

    def missing(file, *args, **kwargs):
        if _store._settling.get() and Path(file) == ledger_path:
            raise FileNotFoundError(errno.ENOENT, "injected", str(file))
        return stat(file, *args, **kwargs)

    harness = T.surface(s.imp, made).harness(s.imp.WORKFLOW)
    with monkeypatch.context() as patch:
        patch.setattr(Path, "stat", missing)
        got = s.imp.approve(decision, frame=frame, harness=harness)
    assert got.status == "blocked"
    assert _store._settling.get() is False and _store._settlement_seen.get() is None
    absent = ledger_path.with_name("0" * 32 + ledger_path.name[32:])
    assert not absent.exists()
    assert Chain(absent).entries() == []
    assert ChainLedger(absent).entries() == []
    # Lead note (w4c-fu5, 12-10): restated from a class-identity check to its intent. The next read is an
    # ordinary read: it runs outside the settling scope and its ledger is not the settlement reader.
    seen = []
    probe = _store.plain

    def scoped(path):
        seen.append(_store._settling.get())
        return probe(path)

    monkeypatch.setattr(_store, "plain", scoped)
    ledger = record.run_chain(first.task, first.run)._ledger()[0]
    assert seen and not any(seen)
    assert isinstance(ledger, ChainLedger) and not isinstance(ledger, getattr(_store, "_SettlementLedger", ()))


# -- (c) one approval per (project, receipt) ---------------------------------------------------------------------------

def test_raw_crash_retry_of_the_same_approval_writes_nothing_and_is_a_retry(record, monkeypatch):
    """append's contract: False when that event id is already there (a retry writes nothing)."""
    run = started(record)
    first = raw_approval(run)
    write = record._write

    def crash_after_event(chain, candidate):
        result = write(chain, candidate)
        if candidate.kind == "candidate_approval":
            raise Crash()
        return result

    with monkeypatch.context() as patch:
        patch.setattr(record, "_write", crash_after_event)
        with pytest.raises(Crash):
            record.append(first)
    before = record.run_chain(TASK, run).path.read_bytes()
    try:
        retried = record.append(first)
    except EventRefused as refused:
        retried = refused
    assert record.run_chain(TASK, run).path.read_bytes() == before
    assert len(approvals(record)) == 1
    assert retried is False, ("a crash retry of the identical approval event is not reported as a retry", retried)


@pytest.mark.parametrize("writer", ["raw", "typed"])
@pytest.mark.parametrize("locator", ["deleted", "other_project_only", "legacy_other_project"])
def test_second_approval_in_project_without_its_locator_entry_is_refused(record, writer, locator):
    """The record scan, not the locator, is the authority: a lost or foreign locator never permits a second one."""
    run = started(record)
    assert typed_approval(record, TASK, run).status == "written"
    first, = approvals(record)
    path = locator_path()
    other = dict(project=OTHER_PROJECT, task=TASK, run="1" * 32)
    if locator == "deleted":
        path.unlink()
    elif locator == "other_project_only":
        path.write_text(json.dumps({"projects": {OTHER_PROJECT: other}}), encoding="utf-8")
    else:
        path.write_text(json.dumps(other), encoding="utf-8")
    new_run = started(record, "second", task=OTHER_TASK)
    before = record.run_chain(OTHER_TASK, new_run).path.read_bytes()
    if writer == "raw":
        with pytest.raises(EventRefused) as refused:
            record.append(raw_approval(new_run, "second", task=OTHER_TASK))
        assert getattr(refused.value, "code", None) == "G6_E_WORKFLOW_APPROVAL_EXISTS"
    else:
        result = typed_approval(record, OTHER_TASK, new_run, session="e" * 64)
        assert result.status == "missing" and result.missing == ("G6_E_WORKFLOW_APPROVAL_EXISTS",)
    assert record.run_chain(OTHER_TASK, new_run).path.read_bytes() == before
    assert len(approvals(record)) == 1
    stored = json.loads(path.read_bytes()) if path.exists() else None
    if locator != "deleted":
        # The other project's binding is retained either way.
        projects = stored["projects"] if "projects" in stored else {stored["project"]: stored}
        assert projects[OTHER_PROJECT]["run"] == "1" * 32


def test_other_projects_first_approval_keeps_both_bindings_and_both_guards(record):
    run = started(record)
    assert typed_approval(record, TASK, run).status == "written"
    other = ProjectRecord(OTHER_PROJECT)
    other_run = started(other)
    assert typed_approval(other, TASK, other_run).status == "written"
    stored = json.loads(locator_path().read_bytes())["projects"]
    assert set(stored) == {PROJECT, OTHER_PROJECT}
    assert all("event" in stored[p] for p in stored)
    for target in (record, other):
        new_run = started(target, "third", task=OTHER_TASK)
        got = typed_approval(target, OTHER_TASK, new_run, session="f" * 64)
        assert got.status == "missing" and got.missing == ("G6_E_WORKFLOW_APPROVAL_EXISTS",)
        assert len(approvals(target)) == 1


@pytest.mark.parametrize("error", [PermissionError, OSError])
def test_unreadable_locator_body_refuses_without_write(record, monkeypatch, error):
    """lstat succeeds; the body cannot be read: unknown, nothing written, the mutex released."""
    run = started(record)
    assert typed_approval(record, TASK, run).status == "written"
    path = locator_path()
    saved = path.read_bytes()
    new_run = started(record, "second", task=OTHER_TASK)
    before = record.run_chain(OTHER_TASK, new_run).path.read_bytes()
    read = Path.read_bytes

    def unreadable(file):
        if Path(file) == path:
            raise error(errno.EACCES, "injected locator read failure", str(file))
        return read(file)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "read_bytes", unreadable)
        with pytest.raises(RecordUnreadable):
            record.append(raw_approval(new_run, "second", task=OTHER_TASK))
    assert path.read_bytes() == saved
    assert record.run_chain(OTHER_TASK, new_run).path.read_bytes() == before
    with pytest.raises(EventRefused) as refused:
        record.append(raw_approval(new_run, "second", task=OTHER_TASK))
    assert getattr(refused.value, "code", None) == "G6_E_WORKFLOW_APPROVAL_EXISTS"


def test_refused_second_approval_leaves_its_session_complete(record):
    """A deliberate one-per-(project, receipt) refusal is not a lost event: the session closes without a gap."""
    run = started(record)
    assert typed_approval(record, TASK, run).status == "written"
    refused = typed_approval(record, TASK, run)
    assert refused.status == "missing" and refused.missing == ("G6_E_WORKFLOW_APPROVAL_EXISTS",), refused
    assert len(approvals(record)) == 1
    closed = append_typed(record, TASK, run, "session_close", session_id="d" * 64, phase="unknown",
                          data=dict(turn_count=0, entry_count=0, event_count=2, inventories_complete=True,
                                    meter_complete=True, end="normal"))
    assert closed.status == "written", closed
    assert "sequence_gap" not in closed.missing, ("a refused duplicate approval left a reserved gap", closed)


def test_project_comes_from_the_record_not_the_event(record):
    run = started(record)
    foreign = raw_approval(run, project=OTHER_PROJECT)
    foreign = replace(foreign, sources=(workflow_source(OTHER_PROJECT),))
    before = record.run_chain(TASK, run).path.read_bytes()
    with pytest.raises(EventRefused):
        record.append(foreign)
    assert record.run_chain(TASK, run).path.read_bytes() == before
    assert not locator_path().exists()


# -- (d) the raw receipt check -------------------------------------------------------------------------------------------

@pytest.mark.parametrize("value", [{}, {"a": 1}, "a" * 201, float("nan"), [["a"]]])
def test_raw_wrong_type_receipt_is_refused_with_the_stable_code(record, value):
    """Ruling 2: any wrong type is refused with EventRefused AND a stable code, nothing written."""
    run = started(record)
    before = record.run_chain(TASK, run).path.read_bytes()
    with pytest.raises(EventRefused) as refused:
        record.append(raw_approval(run, "wrong-type", receipt=value))
    assert record.run_chain(TASK, run).path.read_bytes() == before
    assert not locator_path().exists()
    assert getattr(refused.value, "code", None) == "field_type", ("no stable code", type(refused.value).__name__,
                                                                    str(refused.value)[:120])


@pytest.mark.parametrize("value", ["", None, 0, "A" * 64])
def test_raw_typed_shape_invalid_receipt_is_refused_with_the_stable_code(record, value):
    """A raw caller building a typed-shaped event (w_version=1) with an invalid receipt."""
    run = started(record)
    data = dict(gate_event="b" * 64, candidate_sha256="c" * 64, actor="person", result="approved", generation=0,
                approval_sha256=value, w_version=1, session_id="d" * 64, seq=0, phase="unknown")
    before = record.run_chain(TASK, run).path.read_bytes()
    with pytest.raises(EventRefused) as refused:
        record.append(Event(project=PROJECT, task=TASK, run=run, event_id="9" * 64, kind="candidate_approval",
                            at="2026-11-01T09:00:00Z", provenance="host_observed",
                            sources=(workflow_source(PROJECT),), baseline_sha256="", artifact_sha256="",
                            data=data))
    assert record.run_chain(TASK, run).path.read_bytes() == before
    assert getattr(refused.value, "code", None) == "field_type", ("no stable code", str(refused.value)[:120])


def test_no_certificate_bound_file_changed_since_review_1():
    """Ruling 4: nothing any */certificate/certificate.json names changed between 0c3d227f and REV."""
    import subprocess

    repo, revision = os.environ["W4CFU2R2_REPO"], os.environ["W4CFU2R2_REVISION"]

    def git(*args):
        return subprocess.check_output(["git", *args], cwd=repo, text=True, encoding="utf-8")

    changed = set(git("diff", "--name-only", "0c3d227f", revision).split())
    bound = set()
    for name in git("ls-tree", "-r", "--name-only", revision).split("\n"):
        if name.endswith("/certificate/certificate.json"):
            bound.add(name)

            def walk(value):
                if isinstance(value, str) and "/" in value and "." in value.rsplit("/", 1)[-1]:
                    bound.update({value, "src/" + value})
                elif isinstance(value, dict):
                    for item in value.values():
                        walk(item)
                elif isinstance(value, list):
                    for item in value:
                        walk(item)
            walk(json.loads(git("show", f"{revision}:{name}")))
    assert "src/g6/core/ledger.py" in bound, "the certificate parser did not find the known bound ledger"
    assert not changed & bound, sorted(changed & bound)


def test_valid_receipt_on_declined_result_is_still_checked_not_guarded(record):
    """A declined candidate_approval carrying a valid receipt is not an approval: no guard, it is written."""
    run = started(record)
    declined = event(run, "candidate_approval", "declined", data={"result": "declined", "approval_sha256": RECEIPT})
    assert record.append(declined) is True
    assert not locator_path().exists()
    assert typed_approval(record, TASK, run).status == "written"
