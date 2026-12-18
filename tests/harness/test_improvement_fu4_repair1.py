# SPDX-License-Identifier: Apache-2.0
"""Single-state acceptance checks; faults never turn an unpublished temp into authority."""
import json
import os
import stat
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from g6.core.ledger import canonical
from g6.harness.workflow import _store, lifecycle, policy, session_store as ss
from g6.harness.workflow.record import EventRefused, ProjectRecord, event_id
from g6.harness.workflow.typed_writer import append_typed
from tests.workflow.kit import OTHER_TASK, PROJECT, TASK, started

SESSION = "d" * 64
APPROVAL = dict(gate_event="b" * 64, candidate_sha256="c" * 64, actor="person", result="approved",
                generation=0, approval_sha256="a" * 64)


class Cut(BaseException):
    """A process cut, outside ordinary telemetry error handling."""


@pytest.fixture
def record(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    return ProjectRecord(PROJECT)


def state_path(record):
    return record.root / policy.SESSIONS / (SESSION + ".state.json")


def hook(record, run):
    return append_typed(record, TASK, run, "hook_observed", session_id=SESSION, phase="unknown",
                        data=dict(event="prompt", input_schema="valid"))


def approval(record, run):
    return append_typed(record, TASK, run, "candidate_approval", session_id=SESSION, phase="unknown",
                        occurrence_id="f" * 64, data=APPROVAL)


def listing(record):
    return {p.name: p.read_bytes() for p in state_path(record).parent.iterdir() if p.is_file()}


def seed_legacy(record):
    folder = state_path(record).parent
    folder.mkdir(parents=True, exist_ok=True)
    index = folder / (SESSION + ".json")
    usage = folder / (SESSION + policy.SESSION_ACCOUNTING)
    body = dict(schema=ss.SESSION_SCHEMA, session_id=SESSION, current_task=OTHER_TASK, next_seq=7, closed=False)
    counters = dict(schema=ss.ACCOUNTING_SCHEMA, session_id=SESSION, event_count=7, new_bytes=123,
                    runs=[[TASK, 1]])
    index.write_text(canonical(body) + "\n", encoding="utf-8")
    usage.write_text(canonical(counters) + "\n", encoding="utf-8")
    return index, usage, body, counters


def test_refused_approval_writes_nothing(record, monkeypatch):
    run = started(record)
    assert hook(record, run).status == "written"
    ss.bind_current_task(record, SESSION, OTHER_TASK)
    before = listing(record)
    replaces = []
    real_replace = os.replace

    def replace(source, destination):
        if Path(destination).parent == state_path(record).parent:
            replaces.append((source, destination))
        return real_replace(source, destination)

    def refuse(event):
        raise EventRefused("before write")

    with monkeypatch.context() as patch:
        patch.setattr(record, "append", refuse)
        patch.setattr(os, "replace", replace)
        result = approval(record, run)
    assert result.missing == ("envelope_invalid",)
    assert listing(record) == before
    assert replaces == []
    assert ss.load_session(record, SESSION, TASK)["current_task"] == OTHER_TASK


def test_approval_publishes_exactly_one_state_replace(record, monkeypatch):
    run = started(record)
    replaces = []
    real_replace = os.replace

    def replace(source, destination):
        if Path(destination).parent == state_path(record).parent:
            replaces.append(Path(destination))
        return real_replace(source, destination)

    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", replace)
        result = approval(record, run)
    assert result.status == "written", result
    assert replaces == [state_path(record)]
    assert ss.load_session(record, SESSION, TASK)["next_seq"] == 1
    assert ss.load_accounting(record, SESSION)["event_count"] == 1
    assert not [n for n in listing(record) if n.endswith(".part") or ".withdraw-" in n or "restore" in n]


@pytest.mark.parametrize("stored", [False, True])
def test_failed_approval_retains_only_its_own_canonical_event_and_resets_context(record, monkeypatch, stored):
    from dataclasses import replace

    run = started(record)
    assert hook(record, run).status == "written"
    before = listing(record)
    real_append = record.append

    def raced(candidate):
        first = candidate if stored else replace(candidate, data={**candidate.data, "actor": "none"})
        assert real_append(first) is True
        return real_append(candidate)

    with monkeypatch.context() as patch:
        patch.setattr(record, "append", raced)
        result = approval(record, run)
    if stored:
        assert result.missing == ("record_unreadable",)
        assert ss.load_session(record, SESSION, TASK)["next_seq"] == 2
    else:
        assert result.missing == ("G6_E_WORKFLOW_EVENT_ID_CONFLICT",)
        assert listing(record) == before
    assert _store._settling.get() is False and _store._settlement_seen.get() is None
    assert ss._cleanup_legacy.get() is True
    # A raw identical retry remains a no-op, independently of session publication.
    entry = next(e for e in record.events() if e.event_id == event_id(run, "candidate_approval", "f" * 64))
    assert real_append(entry) is False


@pytest.mark.parametrize("boundary", ["create", "write", "flush", "fsync", "replace", "dir_fsync"])
@pytest.mark.parametrize("after", [False, True])
@pytest.mark.parametrize("error", [OSError, Cut])
def test_every_atomic_write_boundary_keeps_exact_old_or_new(record, monkeypatch, boundary, after, error):
    ss.reserve_sequence(record, SESSION, TASK)
    path = state_path(record)
    assert path.exists(), "a reservation must publish one state file"
    old = path.read_bytes()
    new = json.loads(old)
    new["index"]["next_seq"] += 1
    new["accounting"]["event_count"] += 1
    expected = (canonical(new) + "\n").encode()
    seen = []
    real_open, real_fdopen, real_fsync, real_replace = os.open, os.fdopen, os.fsync, os.replace

    def fire(stage, operation):
        if stage == boundary and not seen:
            seen.append(stage)
            if after:
                operation()
            raise error("injected boundary")
        return operation()

    def opened(name, flags, *args, **kwargs):
        if Path(name) == path.with_name(path.name + ".part"):
            def create():
                fd = real_open(name, flags, *args, **kwargs)
                if boundary == "create" and after:
                    os.close(fd)
                return fd
            return fire("create", create)
        return real_open(name, flags, *args, **kwargs)

    class Handle:
        def __init__(self, handle):
            self.handle = handle
        def __enter__(self):
            return self
        def __exit__(self, *args):
            self.handle.close()
        def write(self, data):
            return fire("write", lambda: self.handle.write(data))
        def flush(self):
            return fire("flush", self.handle.flush)
        def fileno(self):
            return self.handle.fileno()

    def synced(fd):
        stage = "dir_fsync" if stat.S_ISDIR(os.fstat(fd).st_mode) else "fsync"
        return fire(stage, lambda: real_fsync(fd))

    def replaced(source, destination):
        return fire("replace", lambda: real_replace(source, destination))

    with monkeypatch.context() as patch:
        patch.setattr(os, "open", opened)
        patch.setattr(os, "fdopen", lambda *a, **k: Handle(real_fdopen(*a, **k)))
        patch.setattr(os, "fsync", synced)
        patch.setattr(os, "replace", replaced)
        # Windows cannot open directories for fsync. Inject that boundary at the platform helper there.
        if boundary == "dir_fsync" and os.name == "nt":
            sync = _store._sync_directory
            patch.setattr(_store, "_sync_directory", lambda folder: fire("dir_fsync", lambda: sync(folder)))
        with pytest.raises(error):
            ss.reserve_sequence(record, SESSION, TASK)
    assert seen == [boundary]
    assert path.read_bytes() in (old, expected)
    state, usage = ss.load_session(record, SESSION, TASK), ss.load_accounting(record, SESSION)
    assert state["next_seq"] == usage["event_count"]
    assert not path.with_name(path.name + ".part").exists()
    assert ss.reserve_sequence(record, SESSION, TASK) == state["next_seq"]


def test_legacy_read_and_first_write_conversion(record):
    index, usage, body, counters = seed_legacy(record)
    assert ss.load_session(record, SESSION, TASK) == body
    assert ss.load_accounting(record, SESSION) == counters
    assert not state_path(record).exists()
    assert ss.reserve_sequence(record, SESSION, TASK) == 7
    assert state_path(record).exists()
    assert not index.exists() and not usage.exists()
    assert ss.load_session(record, SESSION, TASK) == {**body, "next_seq": 8}
    assert ss.load_accounting(record, SESSION)["new_bytes"] == 123


@pytest.mark.parametrize("authority", ["absent", "legacy", "single"])
@pytest.mark.parametrize("temp", ["empty", "truncated", "complete"])
def test_a_real_cut_leaving_an_unpublished_temp_never_changes_authority(record, authority, temp):
    ss.reserve_sequence(record, SESSION, TASK)
    path = state_path(record)
    staged = json.loads(path.read_bytes())
    staged["index"]["next_seq"] = staged["accounting"]["event_count"] = 99
    if authority != "single":
        path.unlink()
    if authority == "legacy":
        seed_legacy(record)
    old_seq = 7 if authority == "legacy" else 1 if authority == "single" else 0
    old_state = path.read_bytes() if path.exists() else None
    data = (canonical(staged) + "\n").encode()
    part = path.with_name(path.name + policy.PART)
    part.write_bytes(b"" if temp == "empty" else data[:len(data) // 2] if temp == "truncated" else data)
    # Model a killed process directly: no Python finally block gets to clean this file.
    assert ss.load_session(record, SESSION, TASK)["next_seq"] == old_seq
    assert ss.load_accounting(record, SESSION)["event_count"] == old_seq
    assert (path.read_bytes() if path.exists() else None) == old_state
    assert ss.reserve_sequence(record, SESSION, TASK) == old_seq
    assert not part.exists()


@pytest.mark.parametrize("damage", ["duplicate", "version_bool", "foreign", "seq_bool", "runs_duplicate"])
def test_single_document_validation_has_the_stable_unknown_code(record, damage):
    ss.reserve_sequence(record, SESSION, TASK)
    path = state_path(record)
    document = json.loads(path.read_bytes())
    if damage == "version_bool":
        document["version"] = True
    elif damage == "foreign":
        document["accounting"]["session_id"] = "e" * 64
    elif damage == "seq_bool":
        document["index"]["next_seq"] = True
    elif damage == "runs_duplicate":
        document["accounting"]["runs"] = [[TASK, 1], [TASK, 1]]
    data = canonical(document)
    if damage == "duplicate":
        data = data[:-1] + ',"version":1}'
    path.write_text(data, encoding="utf-8")
    for read in (lambda: ss.load_session(record, SESSION, TASK), lambda: ss.load_accounting(record, SESSION)):
        with pytest.raises(_store.RecordUnreadable) as unknown:
            read()
        assert unknown.value.code == "G6_E_WORKFLOW_RECORD_UNREADABLE"


@pytest.mark.parametrize("published", [False, True])
def test_migration_cut_never_mixes_representations(record, monkeypatch, published):
    index, usage, body, counters = seed_legacy(record)
    real_replace = os.replace

    def replace(source, destination):
        if Path(destination) == state_path(record):
            if published:
                real_replace(source, destination)
            raise Cut
        return real_replace(source, destination)

    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", replace)
        with pytest.raises(Cut):
            ss.reserve_sequence(record, SESSION, TASK)
    assert index.exists() and usage.exists()
    if published:
        index.write_bytes(b"damaged obsolete index")
        usage.write_bytes(b"damaged obsolete accounting")
    assert ss.load_session(record, SESSION, TASK) == {**body, "next_seq": 8 if published else 7}
    assert ss.load_accounting(record, SESSION)["event_count"] == (8 if published else counters["event_count"])
    assert (index.exists(), usage.exists()) == ((False, False) if published else (True, True))
    # The next actual write retains the atomic authority and finishes any remaining cleanup.
    assert ss.reserve_sequence(record, SESSION, TASK) == (8 if published else 7)
    assert not index.exists() and not usage.exists()
    assert ss.load_session(record, SESSION, TASK)["next_seq"] == (9 if published else 8)
    assert ss.load_accounting(record, SESSION)["event_count"] == (9 if published else 8)


@pytest.mark.parametrize("failure", [OSError, Cut])
@pytest.mark.parametrize("next_write", ["typed_other_run", "reserve", "bind", "close"])
def test_stored_approval_keeps_position_when_publication_fails_and_next_run_differs(
        record, monkeypatch, failure, next_write):
    run = started(record)
    other = started(record, "other-run", task=OTHER_TASK)
    real_replace = os.replace

    def replace(source, destination):
        if Path(destination) == state_path(record):
            raise failure("publication interrupted")
        return real_replace(source, destination)

    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", replace)
        if failure is Cut:
            with pytest.raises(Cut):
                approval(record, run)
        else:
            assert approval(record, run).missing == ("record_unreadable",)
    assert len(record.approval_events(APPROVAL["approval_sha256"], task=TASK)) == 1
    assert not state_path(record).exists()
    if next_write == "typed_other_run":
        following = append_typed(record, OTHER_TASK, other, "hook_observed", session_id=SESSION, phase="unknown",
                                 data=dict(event="prompt", input_schema="valid"))
        assert following.status == "written" and following.seq == 1, following
    elif next_write == "reserve":
        assert ss.reserve_sequence(record, SESSION, OTHER_TASK) == 1
    elif next_write == "bind":
        ss.bind_current_task(record, SESSION, OTHER_TASK)
    else:
        ss.close_session(record, SESSION, OTHER_TASK)
    assert ss.load_session(record, SESSION, OTHER_TASK)["next_seq"] == (
        2 if next_write in ("typed_other_run", "reserve") else 1)
    assert {pair[0] for pair in ss.load_accounting(record, SESSION)["runs"]} == (
        {TASK, OTHER_TASK} if next_write == "typed_other_run" else {TASK})



@pytest.mark.parametrize("next_write", ["typed_first_run", "typed_other_run", "reserve"])
def test_process_cut_between_approval_append_and_state_publish_recovers_exactly(record, monkeypatch, next_write):
    """LEAD NOTE (fu4, the hint window): a real-disk process cut AFTER the candidate_approval ledger append and
    BEFORE its one state publication. The next writer recovers exactly: the approval is in the chain once at its
    own position, no approval is lost, counters are not double counted, the following reservation takes the next
    sequence and the approval is still usable (an identical retry is a duplicate at its position)."""
    first = started(record)
    assert hook(record, first).status == "written"  # position 0, published
    before = state_path(record).read_bytes()
    approval_run = started(record, "approval-run")  # a run the published accounting does not name yet
    other = started(record, "other-run", task=OTHER_TASK)
    real_replace = os.replace

    def replace(source, destination):
        if Path(destination) == state_path(record):
            raise Cut("process cut at the state publication")
        return real_replace(source, destination)

    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", replace)
        with pytest.raises(Cut):
            approval(record, approval_run)
    assert state_path(record).read_bytes() == before, "the state was published despite the cut"
    assert not state_path(record).with_name(state_path(record).name + policy.PART).exists()
    stored = [e for e in record.events() if e.kind == "candidate_approval"]
    assert len(stored) == 1 and stored[0].data["seq"] == 1 and stored[0].run == approval_run
    if next_write == "reserve":
        assert ss.reserve_sequence(record, SESSION, TASK) == 2
    else:
        task, run = (TASK, first) if next_write == "typed_first_run" else (OTHER_TASK, other)
        following = append_typed(record, task, run, "hook_observed", session_id=SESSION, phase="unknown",
                                 data=dict(event="prompt", input_schema="valid"))
        assert following.status == "written" and following.seq == 2, following
    positions = sorted(e.data["seq"] for e in record.events() if e.data.get("session_id") == SESSION)
    assert positions == ([0, 1] if next_write == "reserve" else [0, 1, 2])
    state, usage = ss.load_session(record, SESSION, TASK), ss.load_accounting(record, SESSION)
    assert state["next_seq"] == 3 and usage["event_count"] == 3, (state, usage)
    assert [TASK, int(approval_run, 16)] in usage["runs"]
    # The approval is still usable and reported approved: an identical retry is a duplicate at its position.
    approved = record.approval_events(APPROVAL["approval_sha256"], task=TASK)
    assert len(approved) == 1 and approved[0].data["result"] == "approved" and approved[0].data["seq"] == 1
    retry = approval(record, approval_run)
    assert retry.status == "duplicate" and retry.seq == 1, retry
    assert ss.load_session(record, SESSION, TASK)["next_seq"] == 3
    assert ss.load_accounting(record, SESSION)["event_count"] == 3
    assert len([e for e in record.events() if e.kind == "candidate_approval"]) == 1
    # The following reservation takes the next sequence; nothing is counted twice.
    assert ss.reserve_sequence(record, SESSION, TASK) == 3
    assert ss.load_accounting(record, SESSION)["event_count"] == 4

def test_damaged_state_is_unknown_only_for_its_session(record):
    run = started(record)
    assert hook(record, run).status == "written"
    state_path(record).write_bytes(b'{"schema":')
    # A legacy copy can never mask damage to the authority.
    seed_legacy(record)
    for read in (lambda: ss.load_session(record, SESSION, TASK), lambda: ss.load_accounting(record, SESSION)):
        with pytest.raises(_store.RecordUnreadable) as unknown:
            read()
        assert unknown.value.code == "G6_E_WORKFLOW_RECORD_UNREADABLE"
    assert hook(record, run).missing == ("record_unreadable",)
    started(record, "other", task=OTHER_TASK)
    # LEAD NOTE 2026-12-10 (w4c fu4 repair 2, ruling 3): damaged state may hide a current-task binding with no
    # event, so a task deletion is never "deleted" while it remains; it is incomplete with deletion_unfinished.
    assert lifecycle.delete(PROJECT, scope="task", ident=OTHER_TASK, by="P")["status"] == "incomplete"
    assert lifecycle.receipts(PROJECT)[0]["reason"] == "deletion_unfinished"
    old = datetime.now(UTC) - timedelta(days=1000)
    os.utime(state_path(record), (old.timestamp(), old.timestamp()))
    assert lifecycle.expire(PROJECT, now=datetime.now(UTC) + timedelta(days=1000))["status"] == "expired"
    assert not state_path(record).exists()


def test_leftover_files_never_rewind_moved_on_session(record):
    run = started(record)
    assert hook(record, run).status == "written"
    old = state_path(record).read_bytes()
    assert hook(record, run).status == "written"
    current = state_path(record).read_bytes()
    for suffix in (".part", ".restore-intent", ".withdraw-obsolete.part"):
        state_path(record).with_name(state_path(record).name + suffix).write_bytes(old)
    seed_legacy(record)
    assert ss.load_session(record, SESSION, TASK)["next_seq"] == 2
    assert state_path(record).read_bytes() == current
    assert hook(record, run).status == "written"


@pytest.mark.parametrize("scope", ["task", "run", "project", "expire"])
def test_lifecycle_removes_state_and_legacy(record, scope):
    run = started(record)
    assert hook(record, run).status == "written"
    index, usage, _, _ = seed_legacy(record)
    if scope == "expire":
        old = datetime.now(UTC) - timedelta(days=1000)
        for path in (state_path(record), index, usage):
            os.utime(path, (old.timestamp(), old.timestamp()))
        lifecycle.expire(PROJECT, now=datetime.now(UTC) + timedelta(days=1000))
    else:
        ident = TASK if scope == "task" else run if scope == "run" else ""
        assert lifecycle.delete(PROJECT, scope=scope, ident=ident, by="P")["status"] == "deleted"
    assert not any(p.exists() for p in (state_path(record), index, usage))


@pytest.mark.skipif(os.name != "nt", reason="Windows sharing violations")
def test_partial_project_deletion_is_never_recreated(record):
    run = started(record)
    assert hook(record, run).status == "written"
    seed_legacy(record)
    ss.reserve_sequence(record, "e" * 64, OTHER_TASK)
    other = ss.session_path(record, "e" * 64)
    with other.open("rb"):
        result = lifecycle.delete(PROJECT, scope="project", by="P")
        assert result["status"] == "incomplete"
        assert not state_path(record).exists()
        remaining = listing(record)
    ss.load_session(record, SESSION, TASK)
    assert listing(record) == remaining
    assert not state_path(record).exists()
    assert lifecycle.delete(PROJECT, scope="project", by="P")["status"] == "deleted"


@pytest.mark.skipif(os.name != "nt", reason="Windows sharing violations")
def test_partial_project_deletion_with_a_held_legacy_peer_never_rewinds(record):
    run = started(record)
    assert hook(record, run).status == "written"
    before = state_path(record).read_bytes()
    index, usage, body, counters = seed_legacy(record)
    index.write_text(canonical({**body, "next_seq": 0}) + "\n", encoding="utf-8")
    usage.write_text(canonical({**counters, "event_count": 0}) + "\n", encoding="utf-8")
    with usage.open("rb"):
        result = lifecycle.delete(PROJECT, scope="project", by="P")
        assert result["status"] == "incomplete"
        assert state_path(record).read_bytes() == before
        assert ss.load_session(record, SESSION, TASK)["next_seq"] == 1
        assert ss.load_accounting(record, SESSION)["event_count"] == 1
        assert state_path(record).read_bytes() == before
    assert lifecycle.delete(PROJECT, scope="project", by="P")["status"] == "deleted"


@pytest.mark.skipif(os.name != "nt", reason="Windows sharing violations")
def test_reader_holding_state_during_approval_never_observes_a_mix(record):
    run = started(record)
    assert hook(record, run).status == "written"
    before = state_path(record).read_bytes()
    with state_path(record).open("rb"):
        result = approval(record, run)
        assert result.status == "missing", result
        assert state_path(record).read_bytes() == before
        state = ss.load_session(record, SESSION, TASK)
        usage = ss.load_accounting(record, SESSION)
        assert state["next_seq"] == usage["event_count"] == 1
    assert hook(record, run).status == "written"
