# SPDX-License-Identifier: Apache-2.0
"""The small session body refuses damage, including duplicate keys, before reserving."""
import json
from contextlib import contextmanager, nullcontext
from datetime import timedelta
from types import SimpleNamespace

import pytest

from g6.harness.workflow import policy, session_store as ss
from g6.harness.workflow.lifecycle import _prune as prune_tasks
from tests.workflow.kit import PROJECT, TASK

SESSION = "a" * 64
# LEAD NOTE (w4c fu5 ln3): the expiry warning repair 2 adds for each part it skips as unknown (rulings rows 5/7).
EXPIRY_UNKNOWN = {"code": "G6_E_WORKFLOW_RECORD_UNREADABLE",
                  "message": "Part of expiry is unknown; the unreadable part was skipped.",
                  "next_step": "Check access to the workflow record and retry expiry."}


class Index:
    def __init__(self, text):
        self.text = text

    def stat(self):
        return SimpleNamespace(st_size=len(self.text.encode()))

    def read_text(self, **kwargs):
        return self.text

    def with_name(self, name):
        return self


def body():
    return dict(schema="workflow_session_v1", session_id=SESSION, current_task=TASK, next_seq=0, closed=False)


def accounting():
    return dict(schema=ss.ACCOUNTING_SCHEMA, session_id=SESSION, event_count=1, new_bytes=1200, runs=[[TASK, 1]])


def disk_stat(monkeypatch, d, calls=None, held=()):
    """LEAD NOTE (fu4 repair 1 completion): the writer proves a run by os.stat of its chain path. Answer that stat
    from deletion_disk's injected files (a folder, a file, or ENOENT), recording (path, errno, held locks)."""
    import errno
    import stat
    from tests.workflow.test_typed_writer_units import install_chain_stat

    def fake(path):
        if not isinstance(path, type(d.root)):
            return None
        error = 0 if path.is_dir() or str(path) in d.files else errno.ENOENT
        if calls is not None:
            calls.append((str(path), error, tuple(held)))
        if error:
            raise FileNotFoundError(error, "no such injected file")
        return SimpleNamespace(st_mode=stat.S_IFDIR if path.is_dir() else stat.S_IFREG, st_size=0)
    install_chain_stat(monkeypatch, fake)


@pytest.mark.parametrize("bad", ["duplicate", "extra", "missing", "bool_seq", "negative", "closed_int", "schema", "large"])
def test_index_refuses_bad_body(monkeypatch, bad):
    data = body()
    if bad == "extra":
        data["content"] = "planted"
    elif bad == "missing":
        data.pop("closed")
    elif bad == "bool_seq":
        data["next_seq"] = True
    elif bad == "negative":
        data["next_seq"] = -1
    elif bad == "closed_int":
        data["closed"] = 0
    elif bad == "schema":
        data["schema"] = "other"
    text = json.dumps(data)
    if bad == "duplicate":
        text = text[:-1] + ', "next_seq": 12}'
    elif bad == "large":
        text = " " * 1025
    monkeypatch.setattr(ss, "session_path", lambda *args: Index(text))
    monkeypatch.setattr(ss, "plain", lambda path: True)
    # LEAD NOTE (fu4, one atomic session state): this body is a legacy index/usage file; with no published
    # <session>.state.json the unchanged legacy decoder reads it (the single-document decoder has its own matrix).
    monkeypatch.setattr(ss, "_published", lambda *args, **kwargs: None)
    with pytest.raises(ValueError):
        ss.load_session(SimpleNamespace(project=PROJECT), SESSION, TASK)


def test_reservation_is_synced_while_locked_and_returns_before_append(monkeypatch, tmp_path):
    log, state = [], body()
    @contextmanager
    def lock(path):
        log.append("lock")
        yield
        log.append("release")
    # LEAD NOTE (fu4, one atomic session state): index and accounting are published together by one replace of
    # <session>.state.json (write_state admits, then one write), still inside the index lock and before return.
    def write(path, text):
        log.append("write")
        assert json.loads(text) == dict(schema=ss.STATE_SCHEMA, version=1, index={**state, "next_seq": 1},
                                        accounting=accounting())
    # restated (lead ruling, 0.5.1): isolate this synthetic path from other test files.
    monkeypatch.setattr(ss, "session_path", lambda *args: (tmp_path / "unused") / (SESSION + policy.SESSION_STATE))
    monkeypatch.setattr(ss, "load_session", lambda *args: dict(state))
    monkeypatch.setattr(ss, "admit", lambda path: log.append("admit"))
    monkeypatch.setattr(ss, "_locked", lock)
    monkeypatch.setattr(ss, "_replace", write)
    assert ss.reserve_sequence(SimpleNamespace(project=PROJECT), SESSION, TASK, accounting=accounting()) == 0
    assert log == ["admit", "lock", "admit", "write", "release"]


def test_closing_an_index_checks_off_before_creating_a_lock(monkeypatch):
    from g6.harness.workflow._store import RecordOff
    def off(path):
        raise RecordOff("the record is off")
    def unexpected_lock(path):
        raise AssertionError("a lock was opened before admission")
    monkeypatch.setattr(ss, "session_path", lambda *args: Index(""))
    monkeypatch.setattr(ss, "admit", off)
    monkeypatch.setattr(ss, "_locked", unexpected_lock)
    with pytest.raises(RecordOff):
        ss.close_session(SimpleNamespace(project=PROJECT), SESSION, TASK)


@pytest.fixture
def session_lifetime(monkeypatch, tmp_path):
    from g6.harness.workflow import lifecycle as lc
    from tests.workflow.kit import T0
    removed = []
    state = body()
    class Name(str):
        @property
        def name(self):
            return str(self)
        def with_name(self, name):
            return Name(name)
        def stat(self):
            return SimpleNamespace(st_mtime=T0.timestamp())
    class File:
        name = SESSION + ".json"
        def __lt__(self, other):
            return self.name < other.name
        def stat(self):
            return SimpleNamespace(st_mtime=T0.timestamp())
        def with_name(self, name):
            return Name(name)
    path = File()
    class Folder:
        def __truediv__(self, name):
            return self
        def is_dir(self):
            return True
        def lstat(self):
            import stat
            return SimpleNamespace(st_mode=stat.S_IFREG)
        def glob(self, pattern):
            return [path]
        # LEAD NOTE (w4c fu5 ln3): session and run listings moved from glob to iterdir (repair 2); the same
        # members answer both.
        def iterdir(self):
            return [path]
        # LEAD NOTE (w4c fu5 ln4): expiry probes the receipt lock by name with os.lstat (repair 2 correction);
        # the folder is path-like and names the real folder it stands for.
        def __fspath__(self):
            return str(tmp_path)
    record = SimpleNamespace(root=Folder(), tasks=lambda: (TASK,))
    monkeypatch.setattr(lc, "_locked", lambda path: nullcontext())
    monkeypatch.setattr(lc, "_session_times", lambda record: {})
    monkeypatch.setattr(ss, "load_session", lambda *args: state.copy())
    monkeypatch.setattr(ss, "load_accounting", lambda *args, **kwargs: {**accounting(), "runs": []})
    monkeypatch.setattr(lc, "receipts", lambda *args: ())
    monkeypatch.setattr(lc, "plain", lambda path: False)  # this fixture supplies no temporary accounting body
    # LEAD NOTE (w4c fu5, 2026-12-10): the folder check is now fs_probe.is_dir; the same synthetic folder moves
    # to that seam (SL). Seamfix: the Name presence patches were dropped; _remove is faked here, so no presence
    # probe ever sees a Name. Outcome assertions unchanged.
    from g6.core import fs_probe
    real_is_dir = fs_probe.is_dir
    monkeypatch.setattr(fs_probe, "is_dir", lambda path, **kw: True if isinstance(path, Folder)
                        else real_is_dir(path, **kw))
    monkeypatch.setattr(lc, "_remove", lambda paths: removed.extend(paths) or len(paths))
    monkeypatch.setattr(lc, "_change_session_files", lambda paths, replacements=None:
                        lc._remove(paths) if replacements is None else 0)
    return lc, record, state, removed, T0


def test_expiry_does_not_keep_old_index_for_a_newer_task(session_lifetime):
    lc, record, state, removed, t0 = session_lifetime
    lc._expire_sessions(record, t0 + timedelta(days=181), None, (lc._session_times(record), t0 + timedelta(seconds=1)))
    assert removed  # R-11: current task exists, index itself has expired


def test_young_current_task_reservation_keeps_index(session_lifetime, monkeypatch):
    lc, record, state, removed, t0 = session_lifetime
    # LEAD NOTE (w4c fu5 ln4): positive proof that the fixture's index was listed and reached its age check.
    index_file, seen = next(iter(record.root.glob("*.json"))), []
    real_stat = type(index_file).stat
    monkeypatch.setattr(type(index_file), "stat", lambda self: seen.append(self.name) or real_stat(self))
    old_event = (t0 - timedelta(days=400)).strftime(lc.TIME_FORMAT)
    lc._expire_sessions(record, t0 + timedelta(days=100), {SESSION: [old_event]}, ({}, t0 + timedelta(seconds=1)))
    assert removed == []  # M36/M37: neither missing guard nor 18-day retention
    assert seen == [SESSION + ".json"]


def test_current_task_does_not_retain_index_at_the_period_boundary(session_lifetime):
    lc, record, state, removed, t0 = session_lifetime
    old_event = (t0 - timedelta(days=400)).strftime(lc.TIME_FORMAT)
    lc._expire_sessions(record, t0 + timedelta(days=180), {SESSION: [old_event]}, ({}, t0 + timedelta(seconds=1)))
    assert removed


def test_task_removal_before_pruning_keeps_other_task_reservation(deletion_disk):
    from tests.workflow.kit import OTHER_TASK
    d = deletion_disk
    d.files[str(d.index)] = json.dumps({**body(), "current_task": OTHER_TASK}).encode()
    d.files[str(d.usage)] = json.dumps({**accounting(), "runs": [[OTHER_TASK, 2]]}).encode()
    saved = d.files[str(d.index)], d.files[str(d.usage)]
    assert d.lc.delete(PROJECT, scope="task", ident=TASK, by="P")["status"] == "deleted"
    assert (d.files[str(d.index)], d.files[str(d.usage)]) == saved


def test_last_task_removal_deletes_session_before_pruning(deletion_disk):
    d = deletion_disk
    assert d.lc.delete(PROJECT, scope="task", ident=TASK, by="P")["status"] == "deleted"
    assert str(d.index) not in d.files and str(d.usage) not in d.files


def test_orphan_accounting_expires_if_crash_preceded_first_index(session_lifetime, monkeypatch):
    lc, record, state, removed, t0 = session_lifetime
    index = next(iter(record.root.glob("*.json")))
    orphan = SimpleNamespace(name=SESSION + ".usage.json", stat=lambda: SimpleNamespace(st_mtime=t0.timestamp()),
                             with_name=index.with_name)
    monkeypatch.setattr(record.root, "glob", lambda pattern: [orphan])
    monkeypatch.setattr(record.root, "iterdir", lambda: [orphan])  # LEAD NOTE (w4c fu5 ln3): the iterdir listing
    # LEAD NOTE (w4c fu5 seamfix): the orphan's presence patch (S1) was dropped; the glob double and the faked
    # _remove decide this node, and no presence probe is reached. Outcome assertions unchanged.
    monkeypatch.setattr(ss, "load_accounting", lambda *args, **kwargs: {"runs": [[TASK, 1]]})
    lc._expire_sessions(record, t0 + timedelta(days=181), None, (lc._session_times(record), t0 + timedelta(seconds=1)))
    assert SESSION + ".usage.json" in removed


@pytest.mark.parametrize("fault", ["foreign_session", "oversize_valid"])
def test_index_refuses_foreign_identity_and_oversize_valid_json(monkeypatch, fault):
    data = body()
    if fault == "foreign_session":
        data["session_id"] = "b" * 64
    text = json.dumps(data) + (" " * 1025 if fault == "oversize_valid" else "")
    monkeypatch.setattr(ss, "session_path", lambda *args: Index(text))
    monkeypatch.setattr(ss, "plain", lambda path: True)
    # LEAD NOTE (fu4, one atomic session state): this body is a legacy index/usage file; with no published
    # <session>.state.json the unchanged legacy decoder reads it (the single-document decoder has its own matrix).
    monkeypatch.setattr(ss, "_published", lambda *args, **kwargs: None)
    with pytest.raises(ss.SessionRefused):
        ss.load_session(None, SESSION, TASK)


def test_sequence_exhaustion_closed_index_and_durable_close(monkeypatch):
    state, writes = body(), []
    monkeypatch.setattr(ss, "session_path", lambda *args: Index(""))
    monkeypatch.setattr(ss, "admit", lambda path: None)
    monkeypatch.setattr(ss, "_locked", lambda path: nullcontext())
    monkeypatch.setattr(ss, "load_session", lambda *args: state.copy())
    # LEAD NOTE (fu4, one atomic session state): a close republishes the index with its accounting in one document.
    monkeypatch.setattr(ss, "load_accounting", lambda *args, **kwargs: accounting())
    monkeypatch.setattr(ss, "write_state", lambda path, index, usage, **kwargs: writes.append(
        dict(index=index, accounting=usage)))
    state["next_seq"] = 2**53 - 1
    with pytest.raises(ss.SessionRefused, match="sequence_exhausted"):
        ss.reserve_sequence(None, SESSION, TASK, accounting=accounting())
    assert writes == []
    state.update(next_seq=0, closed=True)
    with pytest.raises(ss.SessionRefused, match="session_closed"):
        ss.reserve_sequence(None, SESSION, TASK, accounting=accounting())
    assert writes == []
    state["closed"] = False
    ss.close_session(None, SESSION, TASK)
    assert writes[-1]["index"]["closed"] is True


def test_accounting_is_durable_before_sequence_and_contains_no_events(monkeypatch, tmp_path):
    writes = []
    usage = dict(schema="workflow_session_usage_v1", session_id=SESSION, event_count=1, new_bytes=1200,
                 runs=[[TASK, 12]])
    # LEAD NOTE (fu4, one atomic session state): accounting is durable together with the sequence, in the one
    # <session>.state.json document; it still contains only counters and run identities, no events.
    # restated (lead ruling, 0.5.1): isolate this synthetic path from other test files.
    monkeypatch.setattr(ss, "session_path", lambda *args: (tmp_path / "unused") / (SESSION + policy.SESSION_STATE))
    monkeypatch.setattr(ss, "admit", lambda path: None)
    monkeypatch.setattr(ss, "_locked", lambda path: nullcontext())
    monkeypatch.setattr(ss, "load_session", lambda *args: body())
    monkeypatch.setattr(ss, "_replace", lambda path, text: writes.append((path.name, json.loads(text))))
    assert ss.reserve_sequence(None, SESSION, TASK, accounting=usage) == 0
    assert writes == [(SESSION + policy.SESSION_STATE, dict(schema=ss.STATE_SCHEMA, version=1,
                                                            index={**body(), "next_seq": 1}, accounting=usage))]


@pytest.mark.parametrize("next_seq,count", [(0, 0), (4, 1)])
def test_default_reservation_charges_gap_under_writer_gate_before_index(monkeypatch, next_seq, count, tmp_path):
    # V-6/V-12: restoring the default must not restore an index-only write or lose existing usage.
    writes, held = [], []
    state = {**body(), "next_seq": next_seq}
    usage = {**accounting(), "event_count": count}
    @contextmanager
    def lock(path):
        held.append(path.name)
        yield
        held.pop()
    # LEAD NOTE (fu4, one atomic session state): the charged gap and the index are one <session>.state.json
    # publication, still under the writer gate and the index lock.
    def write(path, text):
        assert held == [SESSION + "writer", SESSION + policy.SESSION_STATE]
        writes.append((path.name, json.loads(text)))
    # restated (lead ruling, 0.5.1): isolate this synthetic path from other test files.
    monkeypatch.setattr(ss, "session_path", lambda *args: (tmp_path / "unused") / (SESSION + policy.SESSION_STATE))
    monkeypatch.setattr(ss, "load_session", lambda *args: dict(state))
    monkeypatch.setattr(ss, "load_accounting", lambda *args, **kwargs: dict(usage))
    monkeypatch.setattr(ss, "admit", lambda path: None)
    monkeypatch.setattr(ss, "_locked", lock)
    monkeypatch.setattr(ss, "_replace", write)
    assert ss.reserve_sequence(None, SESSION, TASK) == next_seq
    assert writes == [(SESSION + policy.SESSION_STATE, dict(schema=ss.STATE_SCHEMA, version=1,
                                                            index={**state, "next_seq": next_seq + 1},
                                                            accounting={**usage, "event_count": next_seq + 1}))]
    assert usage["event_count"] == count and held == []


def test_default_reservation_refuses_accounting_counter_overflow_before_writes(monkeypatch):
    # A reservation without an event still cannot write a counter outside U.
    monkeypatch.setattr(ss, "session_path", lambda *args: Index(""))
    monkeypatch.setattr(ss, "admit", lambda path: None)
    monkeypatch.setattr(ss, "_locked", lambda path: nullcontext())
    monkeypatch.setattr(ss, "load_session", lambda *args: body())
    monkeypatch.setattr(ss, "load_accounting", lambda *args, **kwargs: {**accounting(), "event_count": 2**53 - 1})
    writes = []
    # LEAD NOTE (fu4, one atomic session state): the one publication seam is write_state (was write_whole).
    monkeypatch.setattr(ss, "write_state", lambda *args, **kwargs: writes.append(args))
    with pytest.raises(ss.SessionRefused, match="session_invalid"):
        ss.reserve_sequence(None, SESSION, TASK)
    assert writes == []


@pytest.mark.parametrize("fault", ["oversize", "foreign", "run_cap", "run_negative", "run_overflow", "duplicate",
    "bytes_bool", "bytes_float", "task", "extra"])
def test_accounting_decoder_refuses_each_closed_boundary(monkeypatch, fault):
    # A01-A07/A09: each payload otherwise satisfies every decoder guard.
    data = dict(schema=ss.ACCOUNTING_SCHEMA, session_id=SESSION, event_count=1, new_bytes=1200, runs=[[TASK, 1]])
    if fault == "foreign":
        data["session_id"] = "b" * 64
    elif fault == "run_cap":
        data["runs"] = [[TASK, i] for i in range(20_001)]
    elif fault in ("run_negative", "run_overflow"):
        data["runs"] = [[TASK, -1 if fault == "run_negative" else 2**128]]
    elif fault == "duplicate":
        data["runs"] *= 2
    elif fault in ("bytes_bool", "bytes_float"):
        data["new_bytes"] = True if fault == "bytes_bool" else 1.0
    elif fault == "task":
        data["runs"] = [["notes.txt", 1]]
    elif fault == "extra":
        data["extra"] = 0
    text = json.dumps(data) + (" " * (4 * 1024 * 1024) if fault == "oversize" else "")
    monkeypatch.setattr(ss, "session_path", lambda *args: Index(text))
    monkeypatch.setattr(ss, "plain", lambda path: True)
    # LEAD NOTE (fu4, one atomic session state): this body is a legacy index/usage file; with no published
    # <session>.state.json the unchanged legacy decoder reads it (the single-document decoder has its own matrix).
    monkeypatch.setattr(ss, "_published", lambda *args, **kwargs: None)
    with pytest.raises(ss.SessionRefused, match="session_invalid"):
        ss.load_accounting(None, SESSION)


def test_reservation_updates_current_task_and_preserves_accounting_order(monkeypatch, tmp_path):
    # A08: a reservation in a second task must update the index's current task.
    from tests.workflow.kit import OTHER_TASK
    writes = []
    state = {**body(), "next_seq": 4}
    usage = dict(schema=ss.ACCOUNTING_SCHEMA, session_id=SESSION, event_count=5, new_bytes=5000,
                 runs=[[TASK, 1], [OTHER_TASK, 2]])
    # restated (lead ruling, 0.5.1): isolate this synthetic path from other test files.
    monkeypatch.setattr(ss, "session_path", lambda *args: (tmp_path / "unused") / (SESSION + policy.SESSION_STATE))
    monkeypatch.setattr(ss, "load_session", lambda *args: state.copy())
    monkeypatch.setattr(ss, "admit", lambda path: None)
    monkeypatch.setattr(ss, "_locked", lambda path: nullcontext())
    monkeypatch.setattr(ss, "_replace", lambda path, text: writes.append((path.name, json.loads(text))))
    assert ss.reserve_sequence(None, SESSION, OTHER_TASK, accounting=usage) == 4
    # LEAD NOTE 2026-12-06: 5e855798 (W4R3-1) a reservation keeps the accepted current task; an accepted prompt
    # binds it through bind_current_task. The fu4 atomic publication preserves
    # that same index and accounting together, in their existing run order.
    assert writes == [(SESSION + policy.SESSION_STATE,
                       dict(schema=ss.STATE_SCHEMA, version=1, index={**state, "next_seq": 5}, accounting=usage))]


def test_session_removal_deletes_index_before_accounting(deletion_disk):
    d = deletion_disk
    assert d.lc.delete(PROJECT, scope="task", ident=TASK, by="P")["status"] == "deleted"
    paths = [row[1] for row in d.log if row[0] == "unlink"]
    assert paths.index(str(d.index)) < paths.index(str(d.usage))


def test_failed_index_removal_is_not_reported_deleted(deletion_disk):
    d = deletion_disk
    d.denied.add(str(d.index))
    result = d.lc.delete(PROJECT, scope="task", ident=TASK, by="P")
    assert result["status"] == "incomplete"
    assert str(d.index) in d.files and str(d.usage) in d.files


@pytest.mark.parametrize("fail_index", [False, True])
def test_shared_task_cleanup_handles_both_files_from_one_directory_snapshot(deletion_disk, fail_index):
    from tests.workflow.kit import OTHER_TASK
    d = deletion_disk
    d.files[str(d.other_file)] = b"retained"
    d.files[str(d.index)] = json.dumps({**body(), "current_task": OTHER_TASK}).encode()
    d.files[str(d.usage)] = json.dumps({**accounting(), "runs": []}).encode()
    assert d.lc.delete(PROJECT, scope="task", ident=TASK, by="P")["status"] == "deleted"
    assert str(d.index) in d.files and str(d.usage) in d.files
    if fail_index:
        d.denied.add(str(d.index))
    result = d.lc.delete(PROJECT, scope="task", ident=OTHER_TASK, by="P")
    assert result["status"] == ("incomplete" if fail_index else "deleted")
    assert (str(d.index) in d.files, str(d.usage) in d.files) == (fail_index, fail_index)


def test_expire_reads_session_times_once_for_all_indexes(session_lifetime, monkeypatch):
    # V-12: the project scan count must not depend on the number of orphan indexes.
    lc, record, state, removed, t0 = session_lifetime
    calls = []
    monkeypatch.setattr(lc, "_session_times", lambda record: calls.append(1) or {})
    monkeypatch.setattr(lc, "ProjectRecord", lambda project: record)
    monkeypatch.setattr(record, "tasks", lambda: ())
    path = next(iter(record.root.glob("*.json")))
    paths = [type(path)() for _ in range(8)]
    for n, entry in enumerate(paths):
        entry.name = f"{n:064x}.json"
    # V-12's setup uses the exported no-append reservation, not fabricated accounting arguments.
    monkeypatch.setattr(ss, "session_path", lambda *args: Index(""))
    monkeypatch.setattr(ss, "admit", lambda path: None)
    monkeypatch.setattr(ss, "_locked", lambda path: nullcontext())
    monkeypatch.setattr(ss, "load_accounting", lambda record, session, **kwargs: {
        **accounting(), "session_id": session, "event_count": 0, "new_bytes": 0, "runs": []})
    # LEAD NOTE (fu4, one atomic session state): the one publication seam is write_state (was write_whole).
    monkeypatch.setattr(ss, "write_state", lambda *args, **kwargs: None)
    for n in range(8):
        assert ss.reserve_sequence(record, f"{n:064x}", TASK) == 0
    monkeypatch.setattr(record.root, "glob", lambda pattern: paths)
    # LEAD NOTE (w4c fu5 ln3): the same members answer the iterdir listing; the chain-expiry double takes the
    # new warnings/tasks keywords (repair 2).
    monkeypatch.setattr(record.root, "iterdir", lambda: paths)
    monkeypatch.setattr(lc, "_expire_chain_files", lambda *args, **kwargs: 0)
    monkeypatch.setattr(lc, "_drop_export", lambda *args: 0)
    monkeypatch.setattr(lc, "_prune", lambda *args: None)
    monkeypatch.setattr(lc, "receipts", lambda *args: ())
    monkeypatch.setattr(lc, "_receipt", lambda *args: {})
    assert lc.expire(PROJECT, now=t0 + timedelta(days=181))["status"] == "expired"
    assert calls == [1]


def test_accounting_deleted_identity_with_no_retained_events_removes_pair(deletion_disk):
    from tests.workflow.kit import OTHER_TASK
    d = deletion_disk
    d.files[str(d.index)] = json.dumps({**body(), "current_task": OTHER_TASK}).encode()
    assert d.lc.delete(PROJECT, scope="task", ident=TASK, by="P")["status"] == "deleted"
    assert str(d.index) not in d.files and str(d.usage) not in d.files


def test_orphan_accounting_retains_its_own_other_task(deletion_disk):
    from tests.workflow.kit import OTHER_TASK
    d = deletion_disk
    del d.files[str(d.index)]
    d.files[str(d.usage)] = json.dumps({**accounting(), "runs": [[OTHER_TASK, 2]]}).encode()
    saved = d.files[str(d.usage)]
    assert d.lc.delete(PROJECT, scope="task", ident=TASK, by="P")["status"] == "deleted"
    assert d.files[str(d.usage)] == saved
    assert str(d.run_file) not in d.files
    assert any(row[0] == "read" and row[1] == str(d.usage) for row in d.log)
    assert not any(row[0] == "replace" and row[1] == str(d.usage) for row in d.log)


def test_deleted_tasks_prior_session_reference_allows_cleanup(deletion_disk):
    d = deletion_disk
    d.files[str(d.usage) + ".part"] = d.files.pop(str(d.usage))
    del d.files[str(d.index)]
    del d.files[str(d.run_file)]
    assert d.lc.delete(PROJECT, scope="task", ident=TASK, by="P")["status"] == "deleted"
    assert str(d.usage) + ".part" not in d.files


def test_legacy_session_id_never_retains_an_index():
    # L06: a historical entry with a digest-looking session is not a typed reference.
    from g6.harness.workflow import lifecycle as lc
    from tests.workflow.kit import event
    legacy = event("b" * 32, "hook_observed", data={"session_id": SESSION})
    assert lc._session_times(SimpleNamespace(events=lambda: [legacy])) == {}


def test_unreadable_project_keeps_expired_session_files(session_lifetime, monkeypatch):
    # L08/V-9: retain rather than guess which session an unreadable run references.
    lc, record, state, removed, t0 = session_lifetime
    reads = []
    def unreadable(record):
        reads.append(1)
        if len(reads) == 1:
            raise lc.RecordUnreadable("injected damaged project")
        return {}  # even a transient failure must not turn unknown retained references into deletions
    monkeypatch.setattr(lc, "_session_times", unreadable)
    assert lc._expire_sessions(record, t0 + timedelta(days=181), None, (None, t0 + timedelta(seconds=1))) == 0
    assert removed == []


@pytest.mark.parametrize("retained_run", [False, True])
def test_expiry_snapshot_tracks_whole_run_removal(session_lifetime, monkeypatch, retained_run):
    """Real absence, not a seam: a removed run's file is really gone when expiry probes it."""
    # Removing a run removes its references from the one scan; an old event in a live run still retains its index.
    from tests.workflow.kit import event
    from tests.workflow.w5_contract_fixture import sample
    lc, record, state, removed, t0 = session_lifetime
    old = event("b" * 32, "hook_observed", data=sample("hook_observed"))
    recent = event("b" * 32, "hook_observed", "recent", days=181,
                   data={**old.data, "session_id": "b" * 64})
    monkeypatch.setattr(record, "events", lambda **kwargs: [old, recent] if retained_run else [old], raising=False)
    monkeypatch.setattr(record, "annotations", lambda task: (), raising=False)
    class RunFile(str):
        @property
        def name(self):
            return str(self)
    run_file = RunFile("run-file")
    monkeypatch.setattr(record, "run_chain", lambda *args: SimpleNamespace(path=run_file, _ledger=lambda: (
        SimpleNamespace(entries=lambda: [{"body": e.to_body()} for e in record.events()]), False)), raising=False)
    monkeypatch.setattr(record, "annotation_chain", lambda task: SimpleNamespace(exists=lambda: False), raising=False)
    monkeypatch.setattr(lc, "ProjectRecord", lambda project: record)
    times = {SESSION: [old.at], **({"b" * 64: [recent.at]} if retained_run else {})}
    monkeypatch.setattr(lc, "_session_times", lambda record: times)
    monkeypatch.setattr(lc, "_run_files", lambda *args: [run_file])
    # LEAD NOTE (w4c fu5 ln3): the run listing moved from glob to iterdir and now keeps only RUN_SUFFIX names
    # (repair 2). The fixture's one folder answers both listings, so its pattern-blind glob had listed the session
    # file as the run; the iterdir double lists the same session file plus one run name, which run_chain and
    # _run_files above resolve to run_file as before.
    listed = [*record.root.iterdir(), SimpleNamespace(name="b" * 32 + policy.RUN_SUFFIX)]
    monkeypatch.setattr(record.root, "iterdir", lambda: listed)
    monkeypatch.setattr(lc, "_expire_chain_files", lambda *args, **kwargs: 0)  # LEAD NOTE (w4c fu5 ln3): keywords
    monkeypatch.setattr(lc, "_drop_export", lambda *args: 0)
    monkeypatch.setattr(lc, "_prune", lambda *args: None)
    monkeypatch.setattr(lc, "receipts", lambda *args: ())
    monkeypatch.setattr(lc, "_receipt", lambda *args: {})
    # LEAD NOTE (w4c fu5 ln4): positive proof that the fixture's index was listed and reached its age check, and
    # that the run was listed and read.
    index_file, seen = next(iter(record.root.glob("*.json"))), []
    real_stat = type(index_file).stat
    monkeypatch.setattr(type(index_file), "stat", lambda self: seen.append(self.name) or real_stat(self))
    chains, run_chain = [], record.run_chain
    monkeypatch.setattr(record, "run_chain", lambda *args: chains.append(args) or run_chain(*args))
    lc.expire(PROJECT, now=t0 + timedelta(days=181))
    assert (SESSION + ".json" in removed) is (not retained_run)
    assert ("run-file" in removed) is (not retained_run)
    assert chains == [(TASK, "b" * 32)] and seen == [SESSION + ".json"]


def test_expiry_defers_index_changed_since_snapshot(session_lifetime, monkeypatch):
    lc, record, state, removed, t0 = session_lifetime
    # LEAD NOTE (w4c fu5 ln4): positive proof that the fixture's index was listed and reached its age check.
    index_file, seen = next(iter(record.root.glob("*.json"))), []
    real_stat = type(index_file).stat
    monkeypatch.setattr(type(index_file), "stat", lambda self: seen.append(self.name) or real_stat(self))
    lc._expire_sessions(record, t0 + timedelta(days=181), None, ({}, t0))
    assert removed == []
    assert seen == [SESSION + ".json"]


@pytest.mark.parametrize("usage", [None, {}, {"extra": 1}])
def test_explicit_invalid_accounting_cannot_advance_index(monkeypatch, usage):
    def unexpected(*args):
        pytest.fail("invalid accounting reached reservation I/O")
    monkeypatch.setattr(ss, "session_path", unexpected)
    with pytest.raises(ss.SessionRefused):
        ss.reserve_sequence(None, SESSION, TASK, accounting=usage)


def test_bare_reservations_cannot_spend_marker_and_close_reserve(monkeypatch):
    # D-7: omitting the ordinary cap lets reservations consume the final close.
    from g6.harness.workflow import typed_writer as tw
    state, usage, writes = body(), {**accounting(), "event_count": 0}, []
    monkeypatch.setattr(tw, "MAX_EVENTS", 102)
    monkeypatch.setattr(ss, "session_path", lambda *args: Index(""))
    monkeypatch.setattr(ss, "admit", lambda path: None)
    monkeypatch.setattr(ss, "_locked", lambda path: nullcontext())
    monkeypatch.setattr(ss, "load_session", lambda *args: dict(state))
    monkeypatch.setattr(ss, "load_accounting", lambda *args, **kwargs: dict(usage))
    # LEAD NOTE (fu4, one atomic session state): one write_state publication carries both index and accounting.
    def write(path, index, counters, **kwargs):
        state.update(index)
        usage.update(counters)
        writes.append(dict(index=index, accounting=counters))
    monkeypatch.setattr(ss, "write_state", write)
    assert [ss.reserve_sequence(None, SESSION, TASK) for _ in range(2)] == [0, 1]
    before = len(writes)
    with pytest.raises(ss.SessionRefused, match="storage_limit"):
        ss.reserve_sequence(None, SESSION, TASK)
    assert len(writes) == before and state["next_seq"] == usage["event_count"] == 2


def test_unregistered_versioned_entry_does_not_extend_session_lifetime():
    # D-6: w_version alone cannot turn a historical kind into a typed reference.
    from g6.harness.workflow import lifecycle as lc
    from tests.workflow.kit import event
    legacy = event("b" * 32, "review_finished", data={"w_version": 1, "session_id": SESSION})
    assert lc._session_times(SimpleNamespace(events=lambda: [legacy])) == {}


@pytest.fixture
def deletion_disk(monkeypatch):
    """Injected file operations, not an alternate record root or a tmp_path workaround."""
    import fnmatch
    from g6.harness.workflow import lifecycle as lc
    from g6.harness.workflow import policy
    from tests.workflow.kit import OTHER_TASK, T0, event
    from tests.workflow.w5_contract_fixture import sample
    files, denied, locks, log = {}, set(), [], []
    class File:
        def __init__(self, key):
            self.key = key
        def __str__(self):
            return self.key
        def __fspath__(self):
            return self.key
        def __lt__(self, other):
            return self.key < other.key
        @property
        def name(self):
            return self.key.rsplit("/", 1)[-1]
        @property
        def parent(self):
            return File(self.key.rsplit("/", 1)[0])
        def __truediv__(self, name):
            return File(self.key + "/" + name)
        def with_name(self, name):
            return self.parent / name
        def is_dir(self):
            return any(key.startswith(self.key + "/") for key in files)
        def is_file(self):
            return self.key in files
        def is_symlink(self):
            return False
        def lstat(self):
            import stat
            return SimpleNamespace(st_mode=stat.S_IFDIR if self.is_dir() else stat.S_IFREG,
                                   st_file_attributes=0)
        def glob(self, pattern):
            return [File(key) for key in sorted(files) if key.startswith(self.key + "/")
                    and "/" not in key[len(self.key) + 1:] and fnmatch.fnmatch(File(key).name, pattern)]
        def rglob(self, pattern):
            return [File(key) for key in sorted(files) if key.startswith(self.key + "/")]
        def iterdir(self):
            names = {key[len(self.key) + 1:].split("/", 1)[0] for key in files if key.startswith(self.key + "/")}
            return [self / name for name in sorted(names)]
        def stat(self):
            return SimpleNamespace(st_mtime=T0.timestamp(), st_mtime_ns=int(T0.timestamp()) * 1_000_000_000,
                                   st_size=len(files[self.key]))
        def read_bytes(self):
            log.append(("read", self.key, tuple(locks)))
            return files[self.key]
        def read_text(self, **kwargs):
            return self.read_bytes().decode(kwargs.get("encoding", "utf-8"))
        def write_bytes(self, data):
            files[self.key] = data
        def unlink(self):
            log.append(("unlink", self.key, tuple(locks)))
            if self.key in denied:
                raise PermissionError("injected busy file")
            del files[self.key]
        def rmdir(self):
            assert not self.is_dir()
    root = File("record")
    run, other_run = "b" * 32, "d" * 32
    run_file = root / "tasks" / TASK / "runs" / (run + policy.RUN_SUFFIX)
    other_file = root / "tasks" / OTHER_TASK / "runs" / (other_run + policy.RUN_SUFFIX)
    index = root / policy.SESSIONS / (SESSION + policy.SESSION_SUFFIX)
    usage = index.with_name(SESSION + policy.SESSION_ACCOUNTING)
    files[str(run_file)] = b"run bytes"
    files[str(index)] = json.dumps(body()).encode()
    files[str(usage)] = json.dumps({**accounting(), "runs": [[TASK, int(run, 16)]]}).encode()
    own = event(run, "hook_observed", data=sample("hook_observed"))
    other = event(other_run, "hook_observed", task=OTHER_TASK, data={**sample("hook_observed"), "seq": 1})
    rows = {str(run_file): own, str(other_file): other}
    def events(**kwargs):
        kwargs.pop("now", None)  # ADAPTED: the read clock is not an Event identity filter.
        return [row for key, row in rows.items() if key in files
                and all(getattr(row, key) == value for key, value in kwargs.items())]
    record = SimpleNamespace(project=PROJECT, root=root, events=events,
        tasks=lambda: tuple(task for task in (TASK, OTHER_TASK) if (root / "tasks" / task).is_dir()),
        annotations=lambda task, **kw: (),  # ADAPTED: accept the projection's retention clock.
        annotation_chain=lambda task: SimpleNamespace(exists=lambda: False),
        run_chain=lambda task, run: SimpleNamespace(path=root / "tasks" / task / "runs" / (run + policy.RUN_SUFFIX),
            _ledger=lambda: (SimpleNamespace(entries=lambda: [
                {"body": e.to_body()} for e in events(task=task, run=run)]), False),
            files=lambda: [root / "tasks" / task / "runs" / (run + policy.RUN_SUFFIX)]))
    @contextmanager
    def lock(path):
        locks.append(path.name)
        log.append(("lock", path.name))
        try:
            yield
        finally:
            locks.pop()
    def replace(path, text):
        log.append(("replace", str(path), tuple(locks)))
        files[str(path)] = text.encode()
    # LEAD NOTE (w4c fu5, 2026-12-10): presence and type are now lstat probes through g6.core.fs_probe.named,
    # which every fs_probe.exists/is_dir/is_file consumer reaches (including _store and session_store's
    # named_exists). The same presence model moves there: a File's lstat when injected, else None (DD).
    from g6.core import fs_probe
    real_named = fs_probe.named
    monkeypatch.setattr(fs_probe, "named", lambda path: (path.lstat() if str(path) in files or path.is_dir() else None)
                        if isinstance(path, File) else real_named(path))
    monkeypatch.setattr(lc, "ProjectRecord", lambda project: record)
    monkeypatch.setattr(lc, "_locked", lock)
    monkeypatch.setattr(lc, "plain", lambda path: str(path) in files)
    monkeypatch.setattr(ss, "plain", lambda path: str(path) in files)
    monkeypatch.setattr(lc, "write_whole", replace)
    monkeypatch.setattr(lc, "_bound_chains", lambda *args: [])
    monkeypatch.setattr(lc, "_prune", lambda *args: None)
    # LEAD NOTE (w4c fu5 ln4): the _expire_chain_files double was dropped: with it removed every node still
    # passes (the real helper also removes nothing here), so it was inert.
    # _replace is the existing removal-only rewrite primitive, including when collection is off.
    from g6.harness.workflow import _store
    monkeypatch.setattr(_store, "_replace", replace)
    monkeypatch.setattr(_store, "_replace_bytes", lambda path, data, **kwargs: files.__setitem__(str(path), data), raising=False)
    return SimpleNamespace(lc=lc, record=record, files=files, denied=denied, log=log, root=root, index=index,
        usage=usage, run=run, run_file=run_file, other_run=other_run, other_file=other_file, now=T0)


@pytest.mark.parametrize("scope", ["task", "run"])
@pytest.mark.parametrize("names_scope", [False, True])
def test_fu1_line_retry_checks_what_a_later_export_lists(deletion_disk, scope, names_scope):
    d = deletion_disk
    ident = TASK if scope == "task" else d.run
    tasks = [{"task": TASK, "runs": [{"run": d.run}]}] if names_scope else []
    path = d.root / policy.INSPECTION
    d.files[str(path)] = json.dumps({"written_at": "2026-11-02T09:00:00Z", "tasks": tasks}).encode()
    d.files[str(d.root / policy.RECORD_MD)] = b"summary"
    d.lc._receipt(d.record, scope, ident, 3, d.now, "deletion_unfinished")
    # Expiry has removed everything of the scope except the unfinished line and the export.
    for key in list(d.files):
        if key not in {str(path), str(d.root / policy.RECORD_MD), str(d.root / policy.RECEIPTS)}:
            del d.files[key]
    reply = d.lc.delete(PROJECT, scope=scope, ident=ident, by="P", now=d.now + timedelta(days=2))
    assert reply["status"] == "deleted"
    assert (str(path) in d.files) is (not names_scope)
    assert (str(d.root / policy.RECORD_MD) in d.files) is (not names_scope)
    assert reply["removed"] == (2 if names_scope else 0)
    assert reply["receipt"]["removed"] == (5 if names_scope else 3)


@pytest.mark.parametrize("case", ["old", "equal", "invalid", "unreadable", "project", "session"])
def test_fu1_line_retry_drops_old_unreadable_or_unlisted_scopes(deletion_disk, case):
    d = deletion_disk
    path = d.root / policy.INSPECTION
    payload = {"written_at": "2026-11-02T09:00:00Z", "tasks": []}
    if case in ("old", "equal"):
        payload["written_at"] = "2026-10-31T09:00:00Z" if case == "old" else "2026-11-01T09:00:00Z"
    d.files[str(path)] = b"invalid JSON" if case == "invalid" else json.dumps(payload).encode()
    d.files[str(d.root / policy.RECORD_MD)] = b"summary"
    if case == "unreadable":
        # The injected File.read_bytes boundary raises an OS read error for this one file.
        from unittest.mock import patch
        read = type(path).read_bytes
        def denied(candidate):
            if str(candidate) == str(path):
                raise PermissionError
            return read(candidate)
        with patch.object(type(path), "read_bytes", denied):
            removed = d.lc._drop_export(d.record, written_before=d.now, scope="task", ident=TASK)
    else:
        removed = d.lc._drop_export(d.record, written_before=d.now,
                                  scope=case if case in ("project", "session") else "task", ident=TASK)
    assert removed == 2
    assert str(path) not in d.files and str(d.root / policy.RECORD_MD) not in d.files


@pytest.mark.parametrize("operation", ["export", "correct"])
@pytest.mark.parametrize("mode", ["folder", "link", "device", "regular", "absent", "busy", "denied"])
def test_fu1_inspection_only_bypasses_a_nonregular_receipt_lock(deletion_disk, monkeypatch, operation, mode):
    import stat
    from g6.harness.workflow import lifecycle as lc
    d = deletion_disk
    lock_path = d.root / (policy.RECEIPTS + policy.LOCK)
    file_type = type(d.root)
    original_lstat = file_type.lstat
    def lstat(path):
        if str(path) == str(lock_path):
            if mode == "absent":
                raise FileNotFoundError
            return SimpleNamespace(st_mode={"folder": stat.S_IFDIR, "link": stat.S_IFLNK,
                "device": stat.S_IFCHR}.get(mode, stat.S_IFREG), st_file_attributes=0)
        return original_lstat(path)
    monkeypatch.setattr(file_type, "lstat", lstat)
    lock = lc._locked
    @contextmanager
    def locked(path):
        if path.name == policy.RECEIPTS:
            if mode in ("folder", "link", "device"):
                raise PermissionError("fixture nonregular lock")
            if mode == "busy":
                raise TimeoutError("fixture busy regular lock")
            if mode == "denied":
                raise PermissionError("fixture inaccessible regular lock")
        with lock(path):
            yield
    monkeypatch.setattr(lc, "_locked", locked)
    d.record.runs = lambda task, **kw: (d.run,)  # ADAPTED: accept the projection's retention clock.
    d.record.annotation_chain = lambda task: SimpleNamespace(path=d.root / "tasks" / task / policy.ANNOTATIONS)
    applied = []
    d.record.annotate = lambda note: applied.append(note) or True
    target = d.record.events()[0]
    d.files[str(d.root / policy.CORRECTIONS)] = json.dumps({"schema": lc.CORRECTIONS_SCHEMA, "corrections": [
        {"action": "annotate", "target": target.event_id, "note": "a correction", "by": "P"}]}).encode()
    call = (lambda: lc.export(PROJECT, now=d.now)) if operation == "export" else (
        lambda: lc.apply_corrections(PROJECT, now=d.now))
    if mode in ("busy", "denied"):
        with pytest.raises(TimeoutError if mode == "busy" else PermissionError):
            call()
        assert not applied and str(d.root / policy.INSPECTION) not in d.files
    elif operation == "export":
        path = call()
        assert json.loads(d.files[str(path)])["tasks"][0]["task"] == TASK
        assert str(d.root / policy.RECORD_MD) in d.files
    else:
        reply = call()
        assert (reply["status"], reply["applied"], reply["already"], reply["problems"]) == ("applied", 1, 0, [])
        assert len(applied) == 1 and applied[0].data["target"] == target.event_id


@pytest.mark.parametrize("delete_target", ["held", "absent"])
def test_fu1_corrections_without_receipt_lock_apply_notes_but_never_delete(deletion_disk, monkeypatch, delete_target):
    import stat
    d = deletion_disk
    original_lstat = type(d.root).lstat
    monkeypatch.setattr(type(d.root), "lstat", lambda path: SimpleNamespace(st_mode=stat.S_IFDIR)
                        if path.name == policy.RECEIPTS + policy.LOCK else original_lstat(path))
    applied = []
    d.record.annotate = lambda note: applied.append(note) or True
    target = d.record.events()[0]
    d.record.annotation_chain = lambda task: SimpleNamespace(path=d.root / "tasks" / task / policy.ANNOTATIONS)
    d.files[str(d.root / policy.CORRECTIONS)] = json.dumps({"schema": d.lc.CORRECTIONS_SCHEMA, "corrections": [
        {"action": "delete", "scope": "run", "id": d.run if delete_target == "held" else "e" * 32, "by": "P"},
        {"action": "annotate", "target": target.event_id, "note": "a correction", "by": "P"}]}).encode()
    reply = d.lc.apply_corrections(PROJECT, now=d.now)
    # FU2-1: an unknown delete target refuses every row even without the receipt lock.
    assert (reply["status"], reply["applied"], reply["already"]) == (
        ("incomplete", 1, 0) if delete_target == "held" else ("refused", 0, 0))
    assert len(reply["problems"]) == 1 and reply["problems"][0].startswith("entry 1:")
    if delete_target == "held":
        assert "Nothing was removed" in reply["problems"][0]
    assert str(d.run_file) in d.files and str(d.root / policy.RECEIPTS) not in d.files
    assert len(applied) == (1 if delete_target == "held" else 0)


@pytest.mark.parametrize("operation", ["delete", "expire"])
@pytest.mark.parametrize("mode", ["folder", "link", "device"])
def test_fu1_nonregular_receipt_lock_never_allows_removal(deletion_disk, monkeypatch, operation, mode):
    import stat
    d = deletion_disk
    original_lstat = type(d.root).lstat
    monkeypatch.setattr(type(d.root), "lstat", lambda path: SimpleNamespace(st_mode={
        "folder": stat.S_IFDIR, "link": stat.S_IFLNK, "device": stat.S_IFCHR}[mode])
        if path.name == policy.RECEIPTS + policy.LOCK else original_lstat(path))
    saved = dict(d.files)
    reply = (d.lc.delete(PROJECT, scope="task", ident=TASK, by="P") if operation == "delete" else
             d.lc.expire(PROJECT, now=d.now + timedelta(days=181)))
    assert reply["status"] == ("incomplete" if operation == "delete" else "nothing")
    assert reply["removed"] == 0 and d.files == saved


@pytest.mark.parametrize("kind", ["run", "annotations"])
def test_fu1_expiry_holds_each_age_read_and_removal_under_its_chain_lock(deletion_disk, monkeypatch, kind):
    from tests.workflow.kit import event
    d = deletion_disk
    locks = []
    original_lock = d.lc._locked
    @contextmanager
    def locked(path):
        locks.append(str(path))
        try:
            with original_lock(path):
                yield
        finally:
            locks.pop()
    monkeypatch.setattr(d.lc, "_locked", locked)
    chain = d.record.run_chain(TASK, d.run)
    path = d.run_file if kind == "run" else d.root / "tasks" / TASK / policy.ANNOTATIONS
    if kind == "annotations":
        d.files[str(path)] = b"annotations"
        chain.path = path
        chain.exists = lambda: str(path) in d.files
        chain.files = lambda: [path, path.with_name(path.name + policy.LOCK)]
        note = event(d.run, "annotation", provenance="attributed_label",
                     data={"target": d.record.events()[0].event_id, "note": "a note"}).to_body()
        chain._ledger = lambda: (SimpleNamespace(entries=lambda: [{"body": note}]), False)
        monkeypatch.setattr(d.record, "annotation_chain", lambda task: chain)
    else:
        monkeypatch.setattr(d.record, "run_chain", lambda *args: chain)
    ledger = chain._ledger
    def read():
        assert locks == [str(d.root / policy.RECEIPTS), str(path)]
        return ledger()
    chain._ledger = read
    remove = d.lc._remove
    def unlink(paths):
        if any(str(p) == str(path) for p in paths):
            assert locks == [str(d.root / policy.RECEIPTS), str(path)]
        return remove(paths)
    monkeypatch.setattr(d.lc, "_remove", unlink)
    reply = d.lc.expire(PROJECT, now=d.now + timedelta(days=181))
    assert reply["status"] == "expired" and str(path) not in d.files


def test_fu1_expiry_preserves_the_runs_own_held_lock_file(deletion_disk, monkeypatch):
    d = deletion_disk
    chain = d.record.run_chain(TASK, d.run)
    lock = d.run_file.with_name(d.run_file.name + policy.LOCK)
    d.files[str(lock)] = b""
    chain.files = lambda: [d.run_file, lock]
    monkeypatch.setattr(d.record, "run_chain", lambda *args: chain)
    assert d.lc.expire(PROJECT, now=d.now + timedelta(days=181))["status"] == "expired"
    assert str(d.run_file) not in d.files
    assert str(lock) in d.files, "expiry removed its own held run lock"
    assert d.files[str(lock)] == b""


def test_fu1_absent_corrections_still_serializes_export_cleanup(deletion_disk, monkeypatch):
    d = deletion_disk
    path = d.root / policy.INSPECTION
    d.files[str(path)] = b"old export"
    lock = d.lc._locked
    @contextmanager
    def locked(target):
        if target.name == policy.RECEIPTS:
            raise TimeoutError("fixture busy regular lock")
        with lock(target):
            yield
    monkeypatch.setattr(d.lc, "_locked", locked)
    with pytest.raises(TimeoutError):
        d.lc.apply_corrections(PROJECT, now=d.now + timedelta(days=31))
    assert d.files[str(path)] == b"old export"


def test_fu2_absent_corrections_with_a_folder_receipt_lock_returns_absent(deletion_disk, monkeypatch):
    d = deletion_disk
    lock_folder = d.root / (policy.RECEIPTS + policy.LOCK)
    d.files[str(lock_folder / "fixture")] = b""  # The injected filesystem now reports a folder at the lock path.
    lock = d.lc._locked
    @contextmanager
    def locked(path):
        if path.name == policy.RECEIPTS and lock_folder.is_dir():
            raise PermissionError("fixture receipt lock is a folder")
        with lock(path):
            yield
    monkeypatch.setattr(d.lc, "_locked", locked)
    saved = dict(d.files)
    assert str(d.root / policy.CORRECTIONS) not in d.files
    assert d.lc.apply_corrections(PROJECT, now=d.now)["status"] == "absent"
    assert d.files == saved


def test_fu1_corrections_drop_expired_export_before_rejecting_invalid_rows(deletion_disk):
    d = deletion_disk
    path = d.root / policy.INSPECTION
    d.files[str(path)] = json.dumps({"written_at": "2026-11-01T09:00:00Z", "tasks": []}).encode()
    d.files[str(d.root / policy.RECORD_MD)] = b"old summary"
    d.files[str(d.root / policy.CORRECTIONS)] = b"invalid JSON"
    reply = d.lc.apply_corrections(PROJECT, now=d.now + timedelta(days=31))
    assert reply["status"] == "refused" and reply["applied"] == 0
    assert str(path) not in d.files and str(d.root / policy.RECORD_MD) not in d.files


def test_rv_d1_failure_receipt_uses_the_original_lock(deletion_disk, monkeypatch):
    d = deletion_disk
    lock = d.lc._locked
    acquisitions, nested = [], []
    @contextmanager
    def serial(path):
        if path.name == "receipts.jsonl":
            if acquisitions and acquisitions[-1] == "held":
                raise TimeoutError
            acquisitions.append("held")
            try:
                with lock(path):
                    yield
            finally:
                acquisitions.append("released")
        else:
            with lock(path):
                yield
    monkeypatch.setattr(d.lc, "_locked", serial)
    original = d.lc._delete_sessions
    def fail(*args):
        nested.append(d.lc.delete(PROJECT, scope="task", ident=TASK, by="P"))
        raise OSError
    monkeypatch.setattr(d.lc, "_delete_sessions", fail)
    reply = d.lc.delete(PROJECT, scope="task", ident=TASK, by="P")
    assert reply["status"] == "incomplete"
    assert nested[0]["status"] == "incomplete" and nested[0]["removed"] == 0
    assert acquisitions == ["held", "released"]
    receipt, = d.lc.receipts(PROJECT)
    assert receipt["removed"] == reply["removed"] == 1
    monkeypatch.setattr(d.lc, "_delete_sessions", original)
    assert d.lc.delete(PROJECT, scope="task", ident=TASK, by="P")["status"] == "deleted"


@pytest.mark.parametrize("step", ["_bound_chains", "initial", "_drop_export", "_strip", "_remove", "_delete_sessions", "_prune", "final"])
@pytest.mark.parametrize("stopped", [False, True])
def test_record_first_deletion_retries_every_boundary(deletion_disk, monkeypatch, step, stopped):
    d = deletion_disk
    class Stop(BaseException):
        pass
    error = Stop if stopped else OSError
    name = "_receipt" if step in ("initial", "final") else step
    original = getattr(d.lc, name)
    def fail(*args, **kwargs):
        if step == "final" and args[-1] != "deletion_requested":
            return original(*args, **kwargs)
        # A stop after own removal leaves no other reference; the unfinished line must admit it.
        if step == "_delete_sessions":
            original(*args, **kwargs)
        raise error
    monkeypatch.setattr(d.lc, name, fail)
    if stopped:
        with pytest.raises(Stop):
            d.lc.delete(PROJECT, scope="task", ident=TASK, by="P")
    else:
        reply = d.lc.delete(PROJECT, scope="task", ident=TASK, by="P")
        assert reply["status"] == ("deleted" if step == "_prune" else "incomplete")
    monkeypatch.setattr(d.lc, name, original)
    # Successful housekeeping completed the deletion already.
    if step == "_prune" and not stopped:
        return
    again = d.lc.delete(PROJECT, scope="task", ident=TASK, by="P")
    assert again["status"] == "deleted"
    receipt, = d.lc.receipts(PROJECT)
    assert receipt["reason"] == "deletion_requested"
    assert all(TASK.encode() not in data for key, data in d.files.items() if not key.endswith("receipts.jsonl"))


def test_deletion_discovers_after_receipt_lock(deletion_disk, monkeypatch):
    d = deletion_disk
    lock, first = d.lc._locked, []
    @contextmanager
    def waiting(path):
        if path.name == "receipts.jsonl" and not first:
            first.append(None)
            with monkeypatch.context() as patch:
                patch.setattr(d.lc, "_locked", lock)
                first[0] = d.lc.delete(PROJECT, scope="task", ident=TASK, by="P")
        with lock(path):
            yield
    monkeypatch.setattr(d.lc, "_locked", waiting)
    reply = d.lc.delete(PROJECT, scope="task", ident=TASK, by="P")
    assert first[0]["status"] == "deleted"
    assert reply["status"] == "refused"
    assert len(d.lc.receipts(PROJECT)) == 1


def test_busy_receipts_prevents_expiry_reads_and_removals(deletion_disk, monkeypatch):
    d = deletion_disk
    saved = dict(d.files)
    @contextmanager
    def busy(path):
        raise TimeoutError
        yield
    monkeypatch.setattr(d.lc, "_locked", busy)
    # LEAD NOTE (w4c fu5 ln3, rulings rows 5/7): the busy receipt lock makes the whole expiry pass unknown; it is
    # skipped, counted once and warned (repair 2).
    # LEAD NOTE (w4c fu5 ln4): the warning names its part (repair 2 completion).
    assert d.lc.expire(PROJECT, now=d.now + timedelta(days=400)) == {
        "status": "nothing", "removed": 0, "unknown": 1, "warnings": [{**EXPIRY_UNKNOWN, "part": {
            "name": "receipts file", "root": "workflow record", "path": "receipts.jsonl"}}]}
    assert d.files == saved
    assert not any(row[0] == "read" for row in d.log)


@pytest.mark.parametrize("step", ["run", "annotations", "decisions", "feedback", "export", "receipt"])
@pytest.mark.parametrize("stopped", [False, True])
def test_expiry_failure_or_stop_preserves_progress(deletion_disk, monkeypatch, step, stopped):
    d = deletion_disk
    d.files[str(d.root / "retained-placeholder")] = b"unrelated"
    d.files[str(d.other_file)] = b"another old run"
    blocked_run = str(d.other_file)  # The fixture visits TASK then OTHER_TASK, independent of their digest order.
    class Stop(BaseException):
        pass
    error = Stop if stopped else OSError
    name = {"run": "_remove", "annotations": "_remove", "decisions": "_expire_chain_files",
            "feedback": "_expire_chain_files", "export": "_drop_export", "receipt": "_receipt"}[step]
    original = getattr(d.lc, name)
    # Each boundary follows a real removed run; the second run's failure leaves the first receipted.
    def fail(*args, **kwargs):
        if name == "_expire_chain_files" and args[2] != step:
            return original(*args, **kwargs)
        if step == "run" and str(args[0][0]) != blocked_run:
            return original(*args, **kwargs)
        if step == "annotations" and args[0][0].name.endswith(".jsonl") and args[0][0].name != "annotations.jsonl":
            return original(*args, **kwargs)
        raise error
    if step == "annotations":
        from tests.workflow.kit import event
        monkeypatch.setattr(d.record, "annotations", lambda task: [SimpleNamespace(at="2020-01-01T00:00:00Z")])
        note = d.root / "tasks" / TASK / "annotations.jsonl"
        d.files[str(note)] = b"old annotation"
        monkeypatch.setattr(d.record, "annotation_chain", lambda task: SimpleNamespace(
            path=note, exists=lambda: True, files=lambda: [note], _ledger=lambda: (
                SimpleNamespace(entries=lambda: [{"body": event(d.run, "loop_round", data={"round": 1}).to_body()}]),
                False)), raising=False)
    if step == "receipt":
        # Guarantee real progress independently of the session snapshot's retained events.
        monkeypatch.setattr(d.lc, "_drop_export", lambda *args: 1)
    monkeypatch.setattr(d.lc, name, fail)
    if stopped:
        with pytest.raises(Stop):
            d.lc.expire(PROJECT, now=d.now + timedelta(days=400))
        assert str(d.run_file) not in d.files
    else:
        reply = d.lc.expire(PROJECT, now=d.now + timedelta(days=400))
        assert reply["removed"] > 0
        if reply["removed"] and step != "receipt":
            assert d.lc.receipts(PROJECT)[-1]["removed"] == reply["removed"]
        if step == "receipt":
            assert reply["status"] == "expired" and "receipt" not in reply
    monkeypatch.setattr(d.lc, name, original)
    assert d.lc.expire(PROJECT, now=d.now + timedelta(days=400))["status"] in ("expired", "nothing")


def test_expiry_counts_body_removed_before_sidecar_failure(deletion_disk, monkeypatch):
    d = deletion_disk
    d.files[str(d.other_file)] = b"another old run"
    sidecar = d.run_file.with_name(d.run_file.name + ".lock")
    d.files[str(sidecar)] = b"busy sidecar"
    d.denied.add(str(sidecar))
    original = d.lc._run_files
    def paths(record, task, run):
        return [*original(record, task, run), *([sidecar] if run == d.run else [])]
    monkeypatch.setattr(d.lc, "_run_files", paths)
    reply = d.lc.expire(PROJECT, now=d.now + timedelta(days=400))
    assert reply["removed"] == 4  # two run bodies and the pair; the busy sidecar is never counted
    assert str(d.index) not in d.files and str(d.usage) not in d.files
    assert str(sidecar) in d.files
    receipt, = d.lc.receipts(PROJECT)
    assert receipt["removed"] == 4


def test_expiry_stop_between_pair_removals_receipts_only_the_rest(deletion_disk, monkeypatch):
    d = deletion_disk
    class Stop(BaseException):
        pass
    d.files[str(d.root / "corrections.json")] = b"retained"
    original = type(d.usage).unlink
    def stop(path):
        if str(path) == str(d.usage):
            raise Stop
        original(path)
    monkeypatch.setattr(type(d.usage), "unlink", stop)
    with pytest.raises(Stop):
        d.lc.expire(PROJECT, now=d.now + timedelta(days=400))
    assert str(d.run_file) not in d.files and str(d.index) not in d.files
    assert str(d.usage) in d.files and d.lc.receipts(PROJECT) == ()
    monkeypatch.setattr(type(d.usage), "unlink", original)
    result = d.lc.expire(PROJECT, now=d.now + timedelta(days=400))
    assert result["status"] == "expired" and result["removed"] == 1
    receipt, = d.lc.receipts(PROJECT)
    assert receipt["removed"] == 1 and str(d.usage) not in d.files


def test_lenient_writers_keep_other_receipts_and_expiry_repairs_bad_lines(deletion_disk):
    d = deletion_disk
    old = d.lc._receipt(d.record, "run", "d" * 32, 7, d.now, "deletion_unfinished")
    path = str(d.root / "receipts.jsonl")
    d.files[path] += b'{"broken":true}\n'
    with pytest.raises(d.lc.RecordUnreadable):
        d.lc.receipts(PROJECT)
    d.lc.expire(PROJECT, now=d.now)
    assert d.lc.receipts(PROJECT) == (old,)


def test_busy_chain_discovery_writes_nothing(deletion_disk, monkeypatch):
    d = deletion_disk
    d.files.clear()
    d.files[str(d.other_file)] = b"unrelated"
    def busy():
        raise d.lc.RecordLockFailed("busy")
    monkeypatch.setattr(d.lc, "_bound_chains", lambda *args: [("feedback.jsonl", SimpleNamespace(entries=busy))])
    saved = dict(d.files)
    reply = d.lc.delete(PROJECT, scope="task", ident=TASK, by="P")
    assert reply["status"] == "incomplete" and reply["removed"] == 0
    assert d.files == saved


def test_scrub_and_restore_preserve_session_clock(deletion_disk, monkeypatch):
    from g6.harness.workflow import _store
    from tests.workflow.kit import OTHER_TASK
    d = deletion_disk
    changed, restored = [], []
    replace = _store._replace
    def write(path, text):
        changed.append(str(path))
        # LEAD NOTE (fu4, one atomic session state): the preserved clock now travels with the one publication
        # (_store._rewrite_mtime, which the real primitive applies to the temp before its replace) instead of a
        # utime after a rewrite; record it as the clock this publication restores.
        mtime = _store._rewrite_mtime.get()
        if mtime is not None:
            restored.append((str(path), (mtime, mtime)))
        replace(path, text)
    monkeypatch.setattr(_store, "_replace", write)
    # LEAD NOTE (w4c fu5, 2026-12-10): lifecycle no longer imports os; patch the same os module directly.
    import os
    monkeypatch.setattr(os, "utime", lambda path, *, ns: restored.append((str(path), ns)))
    d.files[str(d.usage)] = json.dumps({**accounting(), "runs": [[TASK, 1], [OTHER_TASK, 2]]}).encode()
    assert d.lc.delete(PROJECT, scope="task", ident=TASK, by="P")["status"] == "deleted"
    assert set(changed) <= {p for p, _ in restored}
    assert all(times[1] == int(d.now.timestamp()) * 1_000_000_000 for _, times in restored)


def test_first_withdrawal_removes_files_absent_before_reservation(deletion_disk, monkeypatch):
    from g6.harness.workflow import typed_writer as tw, _store
    from tests.workflow.kit import event
    from tests.workflow.w5_contract_fixture import sample
    d = deletion_disk
    d.files.pop(str(d.index))
    d.files.pop(str(d.usage))
    # The task still exists after its target run goes: another run belongs to it.
    d.files[str(d.run_file.with_name("e" * 32 + ".jsonl"))] = b"retained"
    monkeypatch.setattr(tw, "_locked", d.lc._locked)
    monkeypatch.setattr(ss, "_locked", d.lc._locked)
    monkeypatch.setattr(tw, "load_session", ss.load_session)
    monkeypatch.setattr(tw, "load_accounting", ss.load_accounting)
    monkeypatch.setattr(tw, "session_path", ss.session_path)
    monkeypatch.setattr(ss, "admit", lambda path: None)
    # LEAD NOTE (fu4, one atomic session state): the session store publishes through its own _replace binding.
    monkeypatch.setattr(ss, "_replace", _store._replace)
    real = ss.reserve_sequence
    def reserve(*args, **kwargs):
        seq = real(*args, **kwargs)
        d.files.pop(str(d.run_file))
        return seq
    monkeypatch.setattr(tw, "reserve_sequence", reserve)
    # LEAD NOTE (fu4 repair 1 completion): the run chain carries its path; the writer stats it (disk_stat).
    monkeypatch.setattr(d.record, "run_chain", lambda task, run: SimpleNamespace(exists=lambda:
                        str(d.root / "tasks" / task / "runs" / (run + ".jsonl")) in d.files,
                        path=d.root / "tasks" / task / "runs" / (run + ".jsonl")))
    disk_stat(monkeypatch, d)
    # LEAD NOTE (fu4 R2): input only. _append now reserves at the event's own seq when it is above the persisted
    # next_seq (minimum=). The sample's seq 1 was always ignored before; seq 0 (the session's next position, as
    # append_typed supplies it) gives the same reservation at 0, the same withdrawal and the same files.
    own = event(d.run, "hook_observed", data={**sample("hook_observed"), "seq": 0})
    with pytest.raises(tw.EventRefused):
        tw._append(d.record, own, {**accounting(), "event_count": 0}, [])
    assert str(d.index.with_name(SESSION + policy.SESSION_STATE)) not in d.files
    assert str(d.index) not in d.files and str(d.usage) not in d.files


@pytest.mark.parametrize("operation", ["task", "run", "project", "expire", "corrections"])
def test_lifecycle_lock_ranks_and_receipt_ownership(deletion_disk, monkeypatch, operation):
    from g6.harness.workflow import _store
    d = deletion_disk
    stack, seen = [], []
    lock = d.lc._locked
    def rank(path):
        return (1 if path.name == "corrections" else 2 if path.name == "receipts.jsonl"
                else 3 if path.name.endswith("writer") else 4 if path.name.endswith(".json") else 5)
    @contextmanager
    def ordered(path):
        current = rank(path)
        assert not stack or stack[-1] < current, (stack, path.name)
        stack.append(current)
        seen.append((path.name, tuple(stack)))
        try:
            with lock(path):
                yield
        finally:
            stack.pop()
    monkeypatch.setattr(d.lc, "_locked", ordered)
    monkeypatch.setattr(_store, "_locked", ordered)
    events = d.record.events
    def read(**kwargs):
        # ProjectRecord.events reads one chain at a time; instrument the injected record's same boundary.
        assert 2 in stack
        with _store._locked(d.run_file):
            return events(**kwargs)
    monkeypatch.setattr(d.record, "events", read)
    if operation == "expire":
        d.lc.expire(PROJECT, now=d.now + timedelta(days=400))
    elif operation == "corrections":
        with ordered(d.root / "corrections"), ordered(d.root / policy.RECEIPTS):
            write = d.lc._deletion(d.record, {"action": "delete", "scope": "task", "id": TASK, "by": "P"}, {}, d.now)
            assert write()
    else:
        assert d.lc.delete(PROJECT, scope=operation, ident=d.run if operation == "run" else TASK
                           if operation == "task" else "", by="P")["status"] == "deleted"
    assert not stack and any(2 in held for _, held in seen)


def test_failed_pair_removal_restores_its_clock(deletion_disk, monkeypatch):
    d = deletion_disk
    times = []
    # LEAD NOTE (w4c fu5, 2026-12-10): lifecycle no longer imports os; patch the same os module directly.
    import os
    monkeypatch.setattr(os, "utime", lambda path, *, ns: times.append((str(path), ns[1])))
    # LEAD NOTE (fu4 R3, never restore): the session is one <session>.state.json; its refused removal leaves it
    # byte-identical (same digest), with no publish (no replace) and no receipt or ledger entry for it.
    import hashlib
    state = d.index.with_name(SESSION + policy.SESSION_STATE)
    d.files[str(state)] = json.dumps(dict(schema=ss.STATE_SCHEMA, version=1, index=json.loads(d.files.pop(str(d.index))),
                                          accounting=json.loads(d.files.pop(str(d.usage))))).encode()
    d.denied.add(str(state))
    before = dict(d.files)
    digest = hashlib.sha256(d.files[str(state)]).hexdigest()
    with pytest.raises(OSError):
        d.lc._change_session_files([state])
    assert d.files == before
    assert hashlib.sha256(d.files[str(state)]).hexdigest() == digest
    assert not any(row[0] == "replace" for row in d.log)
    assert times == []  # nothing was rewritten or put back, so its clock is untouched


@pytest.mark.parametrize("damage", ["index_folder", "lock_folder"])
def test_project_removes_session_path_damage(deletion_disk, monkeypatch, damage):
    d = deletion_disk
    if damage == "index_folder":
        original = d.lc.plain
        def plain(path):
            if str(path) == str(d.index):
                raise d.lc.RecordUnreadable("not plain")
            return original(path)
        monkeypatch.setattr(d.lc, "plain", plain)
    else:
        lock = d.lc._locked
        def damaged(path):
            if path.name == SESSION + ".json":
                raise PermissionError("lock is a folder")
            return lock(path)
        monkeypatch.setattr(d.lc, "_locked", damaged)
    assert d.lc.delete(PROJECT, scope="project", by="P")["status"] == "deleted"
    assert all("/sessions/" not in key for key in d.files)


def test_session_step_that_changed_before_failing_still_reports_unfinished(deletion_disk, monkeypatch):
    d = deletion_disk
    original = d.lc._change_session_files
    def changed_then_failed(*args, **kwargs):
        original(*args, **kwargs)
        raise d.lc._RemovalFailed(0)
    monkeypatch.setattr(d.lc, "_change_session_files", changed_then_failed)
    assert d.lc.delete(PROJECT, scope="task", ident=TASK, by="P")["status"] == "incomplete"
    assert d.lc.receipts(PROJECT)[0]["reason"] == "deletion_unfinished"


def test_retained_session_time_without_replacement_task_is_not_removed(deletion_disk, monkeypatch):
    d = deletion_disk
    d.files[str(d.usage)] = json.dumps({**accounting(), "runs": []}).encode()
    # A retained scan is authoritative even if its replacement-task information is unavailable.
    monkeypatch.setattr(d.lc, "_session_times", lambda record: {SESSION: ["2026-11-01T09:00:00Z"]})
    assert d.lc.delete(PROJECT, scope="task", ident=TASK, by="P")["status"] == "incomplete"
    assert str(d.index) in d.files and str(d.usage) in d.files


def test_deletion_prunes_another_tasks_lock_only_folder(deletion_disk, monkeypatch):
    d = deletion_disk
    lock = d.other_file.with_name(d.other_file.name + ".lock")
    d.files[str(lock)] = b""
    monkeypatch.setattr(d.lc, "_prune", prune_tasks)
    assert d.lc.delete(PROJECT, scope="task", ident=TASK, by="P")["status"] == "deleted"
    assert str(lock) not in d.files


def test_withdrawal_replaces_current_task_by_a_retained_run(deletion_disk, monkeypatch):
    from g6.harness.workflow import typed_writer as tw
    from tests.workflow.kit import OTHER_TASK, event
    from tests.workflow.w5_contract_fixture import sample
    d = deletion_disk
    d.files.pop(str(d.run_file))
    d.files[str(d.other_file)] = b"retained run"
    monkeypatch.setattr(tw, "session_path", ss.session_path)
    monkeypatch.setattr(tw, "_locked", d.lc._locked)
    # LEAD NOTE (fu4 repair 1 completion): the run chain carries its path; the writer stats it (disk_stat).
    monkeypatch.setattr(d.record, "run_chain", lambda task, run: SimpleNamespace(exists=lambda:
                        str(d.root / "tasks" / task / "runs" / (run + ".jsonl")) in d.files,
                        path=d.root / "tasks" / task / "runs" / (run + ".jsonl")))
    disk_stat(monkeypatch, d)
    usage = {**accounting(), "runs": [[TASK, int(d.run, 16)], [OTHER_TASK, int(d.other_run, 16)]]}
    # LEAD NOTE (fu4, one atomic session state): the withdrawal publishes one <session>.state.json through the
    # session store's own _replace binding; the current task is read from its index component.
    from g6.harness.workflow import _store
    monkeypatch.setattr(ss, "_replace", _store._replace)
    tw._withdraw_reservation(d.record, event(d.run, "hook_observed", data=sample("hook_observed")), body(), usage)
    assert json.loads(d.files[str(d.index.with_name(SESSION + policy.SESSION_STATE))])["index"]["current_task"] == (
        OTHER_TASK)


# LEAD NOTE (fu4, one atomic session state): RETIRED test_scrub_stop_between_files_keeps_them_readable_and_retryable.
# Its failure mode (a stop between the index rewrite and the accounting rewrite, leaving a readable mix) is
# impossible by design: a scrub is one replace of <session>.state.json. The same outcome (a stop during the scrub's
# publication leaves the session readable and never mixed; the retry finishes) is asserted in
# tests/harness/test_improvement_fu4_repair1.py::test_migration_cut_never_mixes_representations[False|True]
# (a cut at the one publication from a legacy pair: exact legacy or exact published, never a mix, readable, next
# write continues) and ::test_lifecycle_removes_state_and_legacy[task|run] (the scoped deletion completes).


def test_expiry_cleans_a_preserving_stage_left_by_process_death(deletion_disk):
    d = deletion_disk
    # Build the on-disk state: a real process death cannot run _replace_bytes' finally cleanup.
    part = d.index.with_name("f" * 64 + ".json.part")
    d.files[str(part)] = b"incomplete preserving stage"
    assert d.lc.expire(PROJECT, now=d.now + timedelta(days=400))["status"] == "expired"
    assert str(part) not in d.files


def test_session_relisting_failure_keeps_progress_already_removed(deletion_disk, monkeypatch):
    d = deletion_disk
    original, calls = d.lc._session_paths, []
    def paths(record):
        calls.append(True)
        if len(calls) == 2:
            raise OSError
        return original(record)
    monkeypatch.setattr(d.lc, "_session_paths", paths)
    result = d.lc.delete(PROJECT, scope="task", ident=TASK, by="P")
    assert result["status"] == "incomplete" and result["removed"] == 3
    assert d.lc.receipts(PROJECT)[0]["removed"] == 3
    assert d.lc.delete(PROJECT, scope="task", ident=TASK, by="P")["status"] == "deleted"


@pytest.mark.parametrize("where", ["record", "root"])
def test_expiry_initial_file_errors_return_nothing(deletion_disk, monkeypatch, where):
    d = deletion_disk
    def fail(*args):
        raise PermissionError
    if where == "record":
        monkeypatch.setattr(d.lc, "ProjectRecord", fail)
    else:
        monkeypatch.setattr(d.root, "is_dir", fail)
    saved = dict(d.files)
    # LEAD NOTE (w4c fu5 ln3, rulings rows 5/7): the unopenable record (or root) is unknown, not absent; it is
    # skipped, counted once and warned (repair 2).
    # LEAD NOTE (w4c fu5 ln4): the warning names its part (repair 2 completion).
    assert d.lc.expire(PROJECT) == {"status": "nothing", "removed": 0, "unknown": 1, "warnings": [{
        **EXPIRY_UNKNOWN, "part": {"name": "record root", "root": "workflow record", "path": "."}}]}
    assert d.files == saved and not d.log


@pytest.mark.parametrize("operation", ["export", "correct"])
def test_mcp_housekeeping_busy_receipts_keeps_ordinary_reply(deletion_disk, monkeypatch, operation):
    from pathlib import Path
    from g6.mcp import workflow
    d = deletion_disk
    @contextmanager
    def busy(path):
        raise TimeoutError
        yield
    monkeypatch.setattr(d.lc, "_locked", busy)
    monkeypatch.setattr(workflow, "_project", lambda repo: PROJECT)
    monkeypatch.setattr(workflow, "ProjectRecord", lambda project: d.record)
    monkeypatch.setattr(workflow, "_reply", lambda project, op, result, *words: result)
    monkeypatch.setattr(workflow, "_self_changes", lambda repo: [])
    monkeypatch.setattr(workflow.adapters, "observe_project", lambda *args, **kwargs: None)
    monkeypatch.setattr(d.lc, "export", lambda *args, **kwargs: Path("synthetic/inspection.json"))
    ordinary = {"status": "absent", "applied": 0, "already": 0, "problems": []}
    monkeypatch.setattr(d.lc, "apply_corrections", lambda *args: ordinary)
    saved = dict(d.files)
    reply = getattr(workflow, operation)("synthetic")
    assert reply["status"] == ("written" if operation == "export" else "absent")
    assert d.files == saved


@pytest.mark.parametrize("step", ["own", "session_one", "session_two", "sessions_folder"])
@pytest.mark.parametrize("stopped", [False, True])
def test_project_retry_at_each_session_and_folder_boundary(deletion_disk, monkeypatch, step, stopped):
    d = deletion_disk
    class Stop(BaseException):
        pass
    extra = d.index.with_name("e" * 64 + ".json")
    d.files[str(extra)] = b"unreadable index removed without saving"
    d.files[str(extra.with_name("e" * 64 + ".usage.json"))] = b"unreadable accounting"
    original = d.lc._remove
    target = {"own": str(d.root / "tasks"), "session_one": str(d.index), "session_two": str(extra),
              "sessions_folder": str(d.root / "sessions")}[step]
    def fail(paths):
        if paths and str(paths[0]) == target:
            raise Stop if stopped else OSError
        return original(paths)
    monkeypatch.setattr(d.lc, "_remove", fail)
    if stopped:
        with pytest.raises(Stop):
            d.lc.delete(PROJECT, scope="project", by="P")
    else:
        assert d.lc.delete(PROJECT, scope="project", by="P")["status"] == "incomplete"
    monkeypatch.setattr(d.lc, "_remove", original)
    assert d.lc.delete(PROJECT, scope="project", by="P")["status"] == "deleted"
    receipt, = d.lc.receipts(PROJECT)
    assert receipt["reason"] == "deletion_requested"
    assert set(d.files) == {str(d.root / "receipts.jsonl")}


@pytest.mark.parametrize("stopped", [False, True])
def test_later_chain_interruption_keeps_prior_progress_and_unbound_entries(deletion_disk, monkeypatch, stopped):
    d = deletion_disk
    class Stop(BaseException):
        pass
    paths = [d.root / "feedback.jsonl", d.root / "decisions.jsonl"]
    pending, injected = [True, True], [True]
    for path in paths:
        d.files[str(path)] = b"bound and unbound"
    def keep(n):
        def write(predicate):
            if n == 1 and injected[0]:
                raise Stop if stopped else OSError
            if pending[n]:
                pending[n] = False
                d.files[str(paths[n])] = b"unbound stays"
                return 1
            return 0
        return write
    chains = [(p.name, SimpleNamespace(path=p, keep=keep(n))) for n, p in enumerate(paths)]
    monkeypatch.setattr(d.lc, "_bound_chains", lambda *args: chains)
    if stopped:
        with pytest.raises(Stop):
            d.lc.delete(PROJECT, scope="task", ident=TASK, by="P")
    else:
        reply = d.lc.delete(PROJECT, scope="task", ident=TASK, by="P")
        assert reply["status"] == "incomplete" and reply["removed"] == 1
    injected[0] = False
    assert d.lc.delete(PROJECT, scope="task", ident=TASK, by="P")["status"] == "deleted"
    receipt, = d.lc.receipts(PROJECT)
    assert receipt["reason"] == "deletion_requested" and receipt["removed"] == (4 if stopped else 5)
    assert all(d.files[str(path)] == b"unbound stays" for path in paths)


# LEAD NOTE (fu4, one atomic session state): RETIRED test_withdrawal_stop_keeps_both_files_readable_for_scoped_cleanup.
# Its failure mode (a stop after the accounting rewrite and before the index rewrite of a withdrawal) is impossible
# by design: a withdrawal publishes one <session>.state.json. The same outcome (a stop at the withdrawal's
# publication keeps the session readable, never mixed, and scoped cleanup then finishes) is asserted in
# tests/harness/test_improvement_fu4_repair1.py::test_migration_cut_never_mixes_representations[False|True] and
# ::test_every_atomic_write_boundary_keeps_exact_old_or_new[Cut-*-*] (a process cut at every boundary of the one
# publication: exact old or new, readable, coupled counters) and ::test_lifecycle_removes_state_and_legacy[task].


@pytest.mark.parametrize("case", [dict(scope="task", ident=TASK, by=""),
                                    dict(scope="unknown", ident=TASK, by="P"),
                                    dict(scope="task", ident="bad", by="P")])
def test_deletion_shape_refusal_does_not_resolve_record(monkeypatch, case):
    from g6.harness.workflow import lifecycle
    def no_disk(project):
        raise AssertionError("record was resolved before argument validation")
    monkeypatch.setattr(lifecycle, "ProjectRecord", no_disk)
    assert lifecycle.delete(PROJECT, **case)["status"] == "refused"


def test_empty_chain_head_failure_counts_its_removed_body(deletion_disk, monkeypatch):
    from g6.harness.workflow import _store
    d = deletion_disk
    path = d.root / "feedback.jsonl"
    chain = _store.Chain(path, head=True)
    d.files[str(path)], d.files[str(chain.head)] = b"read through injected ledger", b"kept head"
    rows = [{"kind": "x", "id": "bound", "body": {"task": TASK}}]
    monkeypatch.setattr(chain, "_ledger", lambda: (SimpleNamespace(entries=lambda: rows), False))
    monkeypatch.setattr(_store, "_locked", d.lc._locked)
    monkeypatch.setattr(d.lc, "_bound_chains", lambda *args: [("feedback.jsonl", chain)])
    d.denied.add(str(chain.head))
    first = d.lc.delete(PROJECT, scope="task", ident=TASK, by="P")
    assert first["status"] == "incomplete" and first["removed"] == 1
    assert str(path) not in d.files and str(chain.head) in d.files
    assert d.lc.receipts(PROJECT)[0]["removed"] == 1
    d.denied.clear()
    def unreadable():
        raise _store.RecordUnreadable("head without body")
    monkeypatch.setattr(chain, "_ledger", unreadable)
    second = d.lc.delete(PROJECT, scope="task", ident=TASK, by="P")
    assert second["status"] == "deleted" and second["unreadable_removed"] == ["feedback.jsonl"]
    assert d.lc.receipts(PROJECT)[0]["removed"] == 4


@pytest.mark.parametrize("scope", ["task", "run"])
@pytest.mark.parametrize("failed", ["index", "usage"])
def test_partial_deletion_can_finish_with_one_truthful_receipt(deletion_disk, scope, failed):
    # D-1: zeroing partial progress, deleting usage separately, or refusing session-only targets fails this.
    d = deletion_disk
    if failed == "usage":
        # LEAD NOTE (fu4 R3, never restore): the session is one <session>.state.json; its refused removal leaves it
        # byte-identical (same digest), with no publish (no replace) and no receipt or ledger entry for it.
        import hashlib
        state = d.index.with_name(SESSION + policy.SESSION_STATE)
        d.files[str(state)] = json.dumps(dict(schema=ss.STATE_SCHEMA, version=1, index=json.loads(d.files.pop(str(d.index))),
                                              accounting=json.loads(d.files.pop(str(d.usage))))).encode()
        d.denied.add(str(state))
        digest = hashlib.sha256(d.files[str(state)]).hexdigest()
    else:
        d.denied.add(str(getattr(d, failed)))
    ident = TASK if scope == "task" else d.run
    first = d.lc.delete(PROJECT, scope=scope, ident=ident, by="person", now=d.now)
    assert first["status"] == "incomplete" and first["removed"] == 1, (first, d.log)
    assert str(d.run_file) not in d.files
    if failed == "usage":
        assert hashlib.sha256(d.files[str(state)]).hexdigest() == digest
        assert not any(row[0] == "replace" and row[1] == str(state) for row in d.log)  # the receipt is written
    else:
        assert str(d.index) in d.files and str(d.usage) in d.files
    assert len(d.lc.receipts(PROJECT)) == 1
    d.denied.clear()
    second = d.lc.delete(PROJECT, scope=scope, ident=ident, by="person", now=d.now)
    # The single state is one file where the legacy pair was two: one removal, and the receipt counts two, not three.
    assert second["status"] == "deleted" and second["removed"] == (1 if failed == "usage" else 2)
    assert str(d.index) not in d.files and str(d.usage) not in d.files
    if failed == "usage":
        assert str(state) not in d.files
    receipt, = d.lc.receipts(PROJECT)
    assert receipt["removed"] == (2 if failed == "usage" else 3)


@pytest.mark.parametrize("scope", ["task", "run"])
def test_completed_deletion_is_refused_without_writing_or_changing_receipt(deletion_disk, scope):
    # R-1: accepting a receipt as a target would rewrite the receipt on this second request.
    d = deletion_disk
    ident = TASK if scope == "task" else d.run
    first = d.lc.delete(PROJECT, scope=scope, ident=ident, by="person", now=d.now)
    assert first["status"] == "deleted" and first["removed"] == 3
    saved = dict(d.files)
    d.log.clear()
    second = d.lc.delete(PROJECT, scope=scope, ident=ident, by="person", now=d.now + timedelta(days=1))
    assert second == {"status": "refused", "removed": 0, "why": "no such " + scope + " in this project's record"}
    assert d.files == saved
    assert not any(row[0] in ("replace", "unlink") for row in d.log)
    receipt, = d.lc.receipts(PROJECT)
    assert receipt["removed"] == 3


@pytest.mark.parametrize("prior_progress", [False, True])
def test_receipt_update_failure_after_all_removals_admits_its_retry(deletion_disk, monkeypatch,
                                                                           prior_progress):
    # R-1: a receipt-only retry must not change the count left before the failed final update.
    d = deletion_disk
    if prior_progress:
        d.denied.add(str(d.index))
        first = d.lc.delete(PROJECT, scope="task", ident=TASK, by="person", now=d.now)
        assert first["status"] == "incomplete" and first["removed"] == 1
        d.denied.clear()
    write = d.lc.write_whole
    attempts = []
    def fail_updates(path, text):
        attempts.append(text)
        if len(attempts) > 1:
            raise PermissionError("injected final receipt update failure")
        return write(path, text)
    monkeypatch.setattr(d.lc, "write_whole", fail_updates)
    result = d.lc.delete(PROJECT, scope="task", ident=TASK, by="person", now=d.now + timedelta(days=1))
    assert result["status"] == "incomplete" and result["removed"] == (2 if prior_progress else 3)
    assert "the receipt update" in result["why"]
    assert len(attempts) == 3  # initial write succeeds; final update and recovery update fail
    assert str(d.run_file) not in d.files and str(d.index) not in d.files and str(d.usage) not in d.files
    receipt, = d.lc.receipts(PROJECT)
    assert receipt["removed"] == (1 if prior_progress else 0)
    assert receipt["reason"] == "deletion_unfinished"
    saved = dict(d.files)
    monkeypatch.setattr(d.lc, "write_whole", write)
    again = d.lc.delete(PROJECT, scope="task", ident=TASK, by="person", now=d.now + timedelta(days=2))
    assert again["status"] == "deleted" and again["removed"] == 0
    receipt, = d.lc.receipts(PROJECT)
    assert receipt["reason"] == "deletion_requested"
    assert receipt["removed"] == (1 if prior_progress else 0)
    assert {k: v for k, v in d.files.items() if not k.endswith("receipts.jsonl")} == {
        k: v for k, v in saved.items() if not k.endswith("receipts.jsonl")}


@pytest.mark.parametrize("scope", ["task", "run"])
def test_corrections_refuse_completed_deletion_despite_retained_receipt(deletion_disk, scope):
    d = deletion_disk
    ident = TASK if scope == "task" else d.run
    assert d.lc.delete(PROJECT, scope=scope, ident=ident, by="person", now=d.now)["status"] == "deleted"
    saved = dict(d.files)
    with pytest.raises(ValueError, match="its scope is run, task or project"):
        d.lc._deletion(d.record, {"action": "delete", "scope": scope, "id": ident, "by": "person"}, {}, d.now)
    assert d.files == saved


@pytest.mark.parametrize("scope", ["task", "run"])
def test_deletion_scrubs_every_retained_sessions_pair_under_writer_locks(deletion_disk, scope):
    # D-2: keeping a shared session must remove deleted identities without reducing conservative counters.
    from tests.workflow.kit import OTHER_TASK
    d = deletion_disk
    d.files[str(d.other_file)] = b"other run"
    usage = {**accounting(), "event_count": 9, "runs": [[TASK, int(d.run, 16)], [OTHER_TASK, int(d.other_run, 16)]]}
    d.files[str(d.usage)] = json.dumps(usage).encode()
    ident = TASK if scope == "task" else d.run
    assert d.lc.delete(PROJECT, scope=scope, ident=ident, by="person", now=d.now)["status"] == "deleted"
    # LEAD NOTE (fu4, one atomic session state): a successful scrub publishes one <session>.state.json (and removes
    # the obsolete legacy pair); the retained values are read from its index/accounting components.
    state = d.index.with_name(SESSION + policy.SESSION_STATE)
    kept = json.loads(d.files[str(state)])["accounting"]
    assert kept["runs"] == [[OTHER_TASK, int(d.other_run, 16)]]
    assert kept["event_count"] == 9 and kept["new_bytes"] == usage["new_bytes"]
    if scope == "task":
        assert json.loads(d.files[str(state)])["index"]["current_task"] == OTHER_TASK
    rewrites = [row for row in d.log if row[0] == "replace" and row[1] in (str(d.index), str(d.usage), str(state))]
    assert rewrites and all(SESSION + "writer" in row[2] and row[2][-1] == SESSION + policy.SESSION_STATE
                           and row[2].index(SESSION + "writer") < len(row[2]) - 1 for row in rewrites)


@pytest.mark.parametrize("operation", ["delete", "expire"])
def test_lone_accounting_part_has_session_lifetime(deletion_disk, operation):
    # D-3: scanning only *.json leaks a failed first accounting write.
    d = deletion_disk
    d.files[str(d.usage) + ".part"] = d.files.pop(str(d.usage))
    del d.files[str(d.index)]
    if operation == "delete":
        reply = d.lc.delete(PROJECT, scope="task", ident=TASK, by="person", now=d.now)
    else:
        reply = d.lc.expire(PROJECT, now=d.now + timedelta(days=400))
    assert reply["removed"] >= 1 and str(d.usage) + ".part" not in d.files


def test_accounting_file_takes_precedence_over_stranded_index_part(deletion_disk):
    # D-3: the committed accounting identity must not be hidden by an index's temporary copy.
    d = deletion_disk
    d.files[str(d.index) + ".part"] = d.files.pop(str(d.index))
    assert d.lc.delete(PROJECT, scope="task", ident=TASK, by="person", now=d.now)["status"] == "deleted"
    assert str(d.usage) not in d.files and str(d.index) + ".part" not in d.files


def test_task_deletion_scans_project_times_once(deletion_disk, monkeypatch):
    # D-6: do not rescan once per session, including after removal.
    d = deletion_disk
    for n in range(2, 9):
        session = f"{n:064x}"
        d.files[str(d.index.with_name(session + ".json"))] = json.dumps({**body(), "session_id": session}).encode()
    reads, real = [], d.lc._session_times
    def counted(*args, **kwargs):
        reads.append(1)
        return real(*args, **kwargs)
    monkeypatch.setattr(d.lc, "_session_times", counted)
    assert d.lc.delete(PROJECT, scope="task", ident=TASK, by="person", now=d.now)["status"] == "deleted"
    assert reads == [1]


def test_interrupted_bound_chain_removal_keeps_earlier_entry_count(deletion_disk, monkeypatch):
    # D-1: a failure in a later chain cannot erase the count of earlier removed entries.
    d = deletion_disk
    rows = [1, 2]
    def keep(predicate):
        count = len(rows)
        rows.clear()
        return count
    def damaged(predicate):
        raise d.lc.RecordUnreadable("injected damage")
    first = SimpleNamespace(keep=keep, path=d.run_file)
    second = SimpleNamespace(keep=damaged, files=lambda: [d.usage])
    monkeypatch.setattr(d.lc, "_bound_chains", lambda *args: [("annotations", first), ("annotations", second)])
    d.denied.add(str(d.usage))
    result = d.lc.delete(PROJECT, scope="task", ident=TASK, by="person", now=d.now)
    assert rows == [] and result["status"] == "incomplete" and result["removed"] == 2


def test_interrupted_task_folder_removal_counts_files_already_gone(deletion_disk):
    d = deletion_disk
    blocked = d.run_file.with_name("e" * 32 + ".jsonl")
    d.files[str(blocked)] = b"another run"
    d.denied.add(str(blocked))
    first = d.lc.delete(PROJECT, scope="task", ident=TASK, by="person", now=d.now)
    assert first["status"] == "incomplete" and first["removed"] == 1
    assert str(d.run_file) not in d.files and str(blocked) in d.files
    d.denied.clear()
    assert d.lc.delete(PROJECT, scope="task", ident=TASK, by="person", now=d.now)["status"] == "deleted"
    assert d.lc.receipts(PROJECT)[0]["removed"] == 4


def test_unreadable_receipts_do_not_prevent_explicit_deletion(deletion_disk):
    # Preserve the release behaviour: an unreadable receipt file is replaced, not trusted as a retry target.
    from g6.harness.workflow import policy
    d = deletion_disk
    d.files[str(d.root / policy.RECEIPTS)] = b"not json"
    assert d.lc.delete(PROJECT, scope="task", ident=TASK, by="person", now=d.now)["status"] == "deleted"
    assert len(d.lc.receipts(PROJECT)) == 1


def test_retained_session_rewrite_failure_can_be_retried(deletion_disk, monkeypatch):
    # D-2: a failed second rewrite must restore the first so retry can still find the target.
    from g6.harness.workflow import _store
    from tests.workflow.kit import OTHER_TASK
    d = deletion_disk
    d.files[str(d.other_file)] = b"retained"
    original = {**accounting(), "runs": [[TASK, int(d.run, 16)], [OTHER_TASK, int(d.other_run, 16)]]}
    d.files[str(d.usage)] = json.dumps(original).encode()
    replace = _store._replace
    # LEAD NOTE (fu4, one atomic session state): the scrub is one publication of <session>.state.json, so the
    # injected rewrite failure is at that one replace; the legacy pair it would replace stays exactly as it was.
    state = d.index.with_name(SESSION + policy.SESSION_STATE)
    def fail(path, text):
        if str(path) == str(state):
            raise PermissionError("injected second rewrite failure")
        return replace(path, text)
    monkeypatch.setattr(_store, "_replace", fail)
    result = d.lc.delete(PROJECT, scope="task", ident=TASK, by="person", now=d.now)
    assert result["status"] == "incomplete" and result["removed"] == 1
    assert json.loads(d.files[str(d.usage)]) == original
    assert json.loads(d.files[str(d.index)])["current_task"] == TASK
    monkeypatch.setattr(_store, "_replace", replace)
    assert d.lc.delete(PROJECT, scope="task", ident=TASK, by="person", now=d.now)["status"] == "deleted"
    assert json.loads(d.files[str(state)])["index"]["current_task"] == OTHER_TASK


def test_retained_sessions_stale_accounting_part_does_not_keep_deleted_identity(deletion_disk):
    from tests.workflow.kit import OTHER_TASK
    d = deletion_disk
    d.files[str(d.other_file)] = b"retained run"
    d.files[str(d.index)] = json.dumps({**body(), "current_task": OTHER_TASK}).encode()
    d.files[str(d.usage) + ".part"] = d.files[str(d.usage)]
    d.files[str(d.usage)] = json.dumps({**accounting(), "runs": [[OTHER_TASK, int(d.other_run, 16)]]}).encode()
    assert d.lc.delete(PROJECT, scope="task", ident=TASK, by="person", now=d.now)["status"] == "deleted"
    assert str(d.usage) + ".part" not in d.files
    assert str(d.index) in d.files and str(d.usage) in d.files


@pytest.mark.parametrize("scope,stale", [("task", "usage"), ("run", "usage"), ("task", "index")])
def test_unfinished_stale_accounting_part_remains_a_target_without_receipt_authority(deletion_disk, scope, stale):
    # D-1/R-1: after a failed stale-part unlink, the part still holds the task even though the committed pair does not.
    from tests.workflow.kit import OTHER_TASK
    d = deletion_disk
    d.files[str(d.other_file)] = b"retained run"
    part = str(getattr(d, stale)) + ".part"
    d.files[part] = d.files[str(getattr(d, stale))]
    d.files[str(d.index)] = json.dumps({**body(), "current_task": OTHER_TASK}).encode()
    d.files[str(d.usage)] = json.dumps({**accounting(), "runs": [[OTHER_TASK, int(d.other_run, 16)]]}).encode()
    d.denied.add(part)
    ident = TASK if scope == "task" else d.run
    first = d.lc.delete(PROJECT, scope=scope, ident=ident, by="person", now=d.now)
    assert first["status"] == "incomplete" and first["removed"] == 1
    assert str(d.run_file) not in d.files and part in d.files
    d.denied.clear()
    d.log.clear()
    assert d.lc._session_holds(d.record, scope, ident), "unfinished stale part must be held without receipt authority"
    reads = [row for row in d.log if row[0] == "read"]
    # LEAD NOTE (fu4, one atomic session state): the session's index lock is now <session>.state.json's.
    assert reads and all(row[2] == (SESSION + "writer", SESSION + policy.SESSION_STATE) for row in reads)
    second = d.lc.delete(PROJECT, scope=scope, ident=ident, by="person", now=d.now + timedelta(days=1))
    assert second["status"] == "deleted" and part not in d.files
    unlink, = [row for row in d.log if row[0] == "unlink"]
    assert unlink[1] == part and unlink[2][-2] == SESSION + "writer" and unlink[2][-1] == SESSION + policy.SESSION_STATE
    receipt, = d.lc.receipts(PROJECT)
    assert receipt["removed"] == 1
    saved = dict(d.files)
    d.log.clear()
    third = d.lc.delete(PROJECT, scope=scope, ident=ident, by="person", now=d.now + timedelta(days=2))
    assert third == {"status": "refused", "removed": 0, "why": "no such " + scope + " in this project's record"}
    assert d.files == saved and d.lc.receipts(PROJECT) == (receipt,)
    assert not any(row[0] in ("replace", "unlink") for row in d.log)


def test_session_only_run_target_is_accepted_without_a_prior_receipt(deletion_disk):
    d = deletion_disk
    del d.files[str(d.run_file)]
    result = d.lc.delete(PROJECT, scope="run", ident=d.run, by="person", now=d.now)
    assert result["status"] == "deleted" and result["removed"] == 2


def test_corrections_accept_session_only_deletion_target(deletion_disk):
    d = deletion_disk
    del d.files[str(d.run_file)]
    apply = d.lc._deletion(d.record, {"action": "delete", "scope": "run", "id": d.run, "by": "person"}, {}, d.now)
    assert apply() is True and str(d.usage) not in d.files


def test_expiry_does_not_subtract_legacy_session_lookalikes(deletion_disk, monkeypatch):
    # D-6: only a registered typed event can decrement the retained-reference snapshot.
    from tests.workflow.kit import OTHER_TASK, event
    from tests.workflow.w5_contract_fixture import sample
    d = deletion_disk
    d.files[str(d.other_file)] = b"retained run"
    legacy = event(d.run, "review_finished", data={"w_version": 1, "session_id": SESSION})
    typed = event(d.other_run, "hook_observed", task=OTHER_TASK, data=sample("hook_observed"))
    recent = event(d.other_run, "review_finished", "recent", task=OTHER_TASK, days=200)
    def events(**kwargs):
        rows = ([legacy] if str(d.run_file) in d.files else []) + [typed, recent]
        return [row for row in rows if all(getattr(row, key) == value for key, value in kwargs.items())]
    monkeypatch.setattr(d.record, "events", events)
    run_chain = d.record.run_chain
    def chain(task, run):
        result = run_chain(task, run)
        result._ledger = lambda: (SimpleNamespace(entries=lambda: [
            {"body": e.to_body()} for e in events(task=task, run=run)]), False)
        return result
    monkeypatch.setattr(d.record, "run_chain", chain)
    d.lc.expire(PROJECT, now=d.now + timedelta(days=201))
    assert str(d.index) in d.files and str(d.usage) in d.files


@pytest.mark.parametrize("damage", [b"{", b"\xff", b""])
def test_rl_a_unreadable_session_parts_are_untouched_and_never_admit(deletion_disk, damage):
    d = deletion_disk
    part = str(d.index.with_name("f" * 64 + ".json.part"))
    d.files[part] = damage
    assert d.lc.delete(PROJECT, scope="task", ident=TASK, by="P")["status"] == "deleted"
    assert d.files[part] == damage
    assert d.lc.delete(PROJECT, scope="task", ident=TASK, by="P")["why"] == "no such task in this project's record"


def test_rl_a_unrelated_readable_task_session_is_never_rewritten(deletion_disk):
    from tests.workflow.kit import OTHER_TASK
    d = deletion_disk
    d.files[str(d.index)] = json.dumps({**body(), "current_task": OTHER_TASK}).encode()
    d.files[str(d.usage)] = json.dumps({**accounting(), "runs": [[OTHER_TASK, 2]]}).encode()
    saved = {str(d.index): d.files[str(d.index)], str(d.usage): d.files[str(d.usage)]}
    assert d.lc.delete(PROJECT, scope="task", ident=TASK, by="P")["status"] == "deleted"
    assert all(d.files[key] == value for key, value in saved.items())
    assert not any(row[0] == "replace" and row[1] in saved for row in d.log)


def test_rl_b_only_session_needing_events_makes_unreadable_scan_unfinished(deletion_disk, monkeypatch):
    d = deletion_disk
    def unreadable(*args):
        raise d.lc.RecordUnreadable("private path and id")
    monkeypatch.setattr(d.lc, "_session_times", unreadable)
    result = d.lc.delete(PROJECT, scope="task", ident=TASK, by="P")
    assert result["status"] == "incomplete"
    assert "another part of the record cannot be read" in result["why"]
    assert "private" not in result["why"]
    assert d.lc.receipts(PROJECT)[0]["reason"] == "deletion_unfinished"


def test_rl_b_other_task_pairs_do_not_need_project_scan(deletion_disk, monkeypatch):
    from tests.workflow.kit import OTHER_TASK
    d = deletion_disk
    d.files[str(d.usage)] = json.dumps({**accounting(), "runs": [[TASK, 1], [OTHER_TASK, 2]]}).encode()
    def unreadable(*args):
        raise d.lc.RecordUnreadable("private")
    monkeypatch.setattr(d.lc, "_session_times", unreadable)
    assert d.lc.delete(PROJECT, scope="task", ident=TASK, by="P")["status"] == "deleted"
    # LEAD NOTE (fu4, one atomic session state): a successful scrub publishes one <session>.state.json (and removes
    # the obsolete legacy pair); the retained values are read from its index/accounting components.
    assert json.loads(d.files[str(d.index.with_name(SESSION + policy.SESSION_STATE))])["index"]["current_task"] == OTHER_TASK


def test_rl_d_export_failure_leaves_scope_for_retry(deletion_disk, monkeypatch):
    d = deletion_disk
    def fail(*args):
        raise OSError("private")
    monkeypatch.setattr(d.lc, "_drop_export", fail)
    first = d.lc.delete(PROJECT, scope="task", ident=TASK, by="P")
    assert first["status"] == "incomplete" and first["removed"] == 0
    assert str(d.run_file) in d.files
    monkeypatch.setattr(d.lc, "_drop_export", lambda *args: 0)
    assert d.lc.delete(PROJECT, scope="task", ident=TASK, by="P")["status"] == "deleted"


def test_rl_e_completed_receipts_are_never_merged(deletion_disk):
    d = deletion_disk
    assert d.lc.delete(PROJECT, scope="task", ident=TASK, by="P", now=d.now)["status"] == "deleted"
    first = dict(d.lc.receipts(PROJECT)[0])
    d.files[str(d.run_file)] = b"new run"
    assert d.lc.delete(PROJECT, scope="task", ident=TASK, by="P", now=d.now + timedelta(days=1))["status"] == "deleted"
    assert len(d.lc.receipts(PROJECT)) == 2 and d.lc.receipts(PROJECT)[0] == first


@pytest.mark.parametrize("count", [True, 1.0, "wrong"])
def test_rl_e_invalid_receipt_count_is_replaced(deletion_disk, count):
    from g6.harness.workflow import policy
    d = deletion_disk
    d.lc._receipt(d.record, "task", TASK, 0, d.now, "deletion_unfinished")
    row = {**d.lc.receipts(PROJECT)[0], "removed": count}
    d.files[str(d.root / policy.RECEIPTS)] = (json.dumps(row) + "\n").encode()
    with pytest.raises(d.lc.RecordUnreadable):
        d.lc.receipts(PROJECT)
    assert d.lc.delete(PROJECT, scope="task", ident=TASK, by="P")["status"] == "deleted"


def test_rl_e_second_final_write_success_means_deleted(deletion_disk, monkeypatch):
    d = deletion_disk
    write, attempts = d.lc.write_whole, []
    def fail_once(path, text):
        attempts.append(1)
        if len(attempts) == 2:
            raise OSError("private")
        write(path, text)
    monkeypatch.setattr(d.lc, "write_whole", fail_once)
    assert d.lc.delete(PROJECT, scope="task", ident=TASK, by="P")["status"] == "deleted"
    assert d.lc.receipts(PROJECT)[0]["reason"] == "deletion_requested"


def test_rl_f_absent_project_refusal_opens_no_lock(deletion_disk):
    d = deletion_disk
    d.files.clear()
    result = d.lc.delete(PROJECT, scope="task", ident=TASK, by="P")
    assert result["status"] == "refused" and d.log == []


def test_rl_g_unfinished_corrections_are_problems_not_already(deletion_disk):
    from g6.harness.workflow import policy
    d = deletion_disk
    d.files[str(d.root / policy.CORRECTIONS)] = json.dumps({"schema": d.lc.CORRECTIONS_SCHEMA, "corrections": [
        {"action": "delete", "scope": "task", "id": TASK, "by": "P"}]}).encode()
    d.denied.add(str(d.index))
    result = d.lc.apply_corrections(PROJECT)
    assert result["already"] == 0 and result["applied"] == 0
    assert result["problems"] and "Ask again" in result["problems"][0]


def test_rl_h_three_pass_bound(deletion_disk, monkeypatch):
    d = deletion_disk
    real, passes = d.lc._session_paths, []
    def relist(record):
        passes.append(1)
        d.files[str(d.usage)] = json.dumps({**accounting(), "runs": [[TASK, 1]]}).encode()
        return real(record)
    monkeypatch.setattr(d.lc, "_session_paths", relist)
    result = d.lc.delete(PROJECT, scope="task", ident=TASK, by="P")
    assert result["status"] == "incomplete" and len(passes) == 3


def test_rl_i_failed_chain_rewrite_is_unfinished_and_kept(deletion_disk, monkeypatch):
    from g6.harness.workflow import _store
    d = deletion_disk
    chain = _store.Chain(d.usage)
    monkeypatch.setattr(chain, "_ledger", lambda: (SimpleNamespace(entries=lambda: [
        {"id": "gone", "kind": "x", "body": {"task": TASK}}]), False))
    monkeypatch.setattr(_store, "_locked", lambda path: nullcontext())
    real = type(d.usage).unlink
    def fail(self):
        if str(self) == str(d.usage):
            raise OSError("private rewrite failure")
        real(self)
    monkeypatch.setattr(type(d.usage), "unlink", fail)
    monkeypatch.setattr(d.lc, "_bound_chains", lambda *args: [("feedback", chain)])
    result = d.lc.delete(PROJECT, scope="task", ident=TASK, by="P")
    assert result["status"] == "incomplete" and str(d.usage) in d.files


def test_rl_j_expiry_receipt_reads_and_writes_hold_receipt_lock(deletion_disk, monkeypatch):
    d = deletion_disk
    d.lc._receipt(d.record, "task", TASK, 1, d.now - timedelta(days=400), "deletion_requested")
    d.log.clear()
    d.lc.expire(PROJECT, now=d.now + timedelta(days=200))
    writes = [row for row in d.log if row[0] == "replace" and row[1].endswith("receipts.jsonl")]
    assert writes and all("receipts.jsonl" in row[2] for row in writes)


@pytest.mark.parametrize("part", ["usage", "usage.part", "index.part"])
def test_rl_l_expiry_needs_no_accounting_or_part_parse(deletion_disk, part):
    d = deletion_disk
    path = str(d.usage) if part == "usage" else str(d.usage if part.startswith("usage") else d.index) + ".part"
    d.files[path] = b"\xff"
    assert d.lc.expire(PROJECT, now=d.now + timedelta(days=400))["status"] == "expired"
    assert str(d.index) not in d.files and str(d.usage) not in d.files and path not in d.files


def test_rl_i_busy_chain_keep_never_removes_other_entries(deletion_disk, monkeypatch):
    from g6.harness.workflow import _store
    d = deletion_disk
    chain = _store.Chain(d.usage)
    def busy(path):
        raise TimeoutError("private busy lock")
    monkeypatch.setattr(_store, "_locked", busy)
    monkeypatch.setattr(d.lc, "_bound_chains", lambda *args: [("feedback", chain)])
    saved = d.files[str(d.usage)]
    assert d.lc.delete(PROJECT, scope="task", ident=TASK, by="P")["status"] == "incomplete"
    assert d.files[str(d.usage)] == saved


def test_rl_k_unopenable_chain_lock_is_damage(monkeypatch, tmp_path):
    from g6.harness.workflow import _store
    def denied(path):
        raise PermissionError("private cannot open")
    monkeypatch.setattr(_store, "_locked", denied)
    with pytest.raises(_store.RecordUnreadable) as caught:
        # restated (lead ruling, 0.5.1): isolate this synthetic path from other test files.
        with _store.Chain((tmp_path / "unused")).open(write=False):
            pass
    assert type(caught.value) is _store.RecordUnreadable


def test_rl_c_reparse_directory_is_unlinked_without_listing(deletion_disk):
    import stat
    d = deletion_disk
    class Link:
        name = "junction"
        def lstat(self):
            return SimpleNamespace(st_mode=stat.S_IFDIR, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
        def is_dir(self):
            return True
        def is_symlink(self):
            return False
        def iterdir(self):
            raise AssertionError("listed link target")
        def unlink(self):
            self.removed = True
        def rmdir(self):
            self.removed = True
    link = Link()
    # LEAD NOTE (w4c fu5, 2026-12-10): presence of this Link moves to the fs_probe seam (S3); Link.lstat stays
    # the reparse/type decision.
    real = d.lc._fs_probe.exists
    # lstat is the decision; a Windows directory reparse point is removed with rmdir, never recursed.
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(d.lc._fs_probe, "exists", lambda path: True if path is link else real(path))
        assert d.lc._remove([link]) == 1
    assert link.removed


@pytest.mark.skipif(__import__("os").name != "posix", reason="POSIX symbolic-link check")
def test_rl_c_posix_directory_symlink_is_unlinked(home):
    import os
    from g6.harness.workflow import lifecycle
    if os.name != "posix":
        pytest.skip("POSIX symbolic-link check")
    target = home / "target"
    target.mkdir(parents=True)
    kept = target / "kept"
    kept.write_bytes(b"keep")
    link = home / "link"
    try:
        link.symlink_to(target, target_is_directory=True)
    except OSError:
        pytest.skip("symbolic links unavailable")
    try:
        assert lifecycle._remove([link]) == 1
        assert kept.read_bytes() == b"keep"
    finally:
        if link.is_symlink():
            link.unlink()


def test_rl_a_scrub_preserves_unreadable_part_beside_changed_accounting(deletion_disk):
    from tests.workflow.kit import OTHER_TASK
    d = deletion_disk
    d.files[str(d.usage)] = json.dumps({**accounting(), "runs": [[TASK, 1], [OTHER_TASK, 2]]}).encode()
    d.files[str(d.usage) + ".part"] = b"\xff"
    assert d.lc.delete(PROJECT, scope="task", ident=TASK, by="P")["status"] == "deleted"
    assert d.files[str(d.usage) + ".part"] == b"\xff"
    # LEAD NOTE (fu4, one atomic session state): a successful scrub publishes one <session>.state.json (and removes
    # the obsolete legacy pair); the retained values are read from its index/accounting components.
    assert json.loads(d.files[str(d.index.with_name(SESSION + policy.SESSION_STATE))])["accounting"]["runs"] == [[OTHER_TASK, 2]]


def test_rl_b_unreadable_scan_still_scrubs_other_sessions(deletion_disk, monkeypatch):
    from tests.workflow.kit import OTHER_TASK
    d = deletion_disk
    second = "e" * 64
    index = d.index.with_name(second + ".json")
    usage = d.usage.with_name(second + ".usage.json")
    d.files[str(index)] = json.dumps({**body(), "session_id": second}).encode()
    d.files[str(usage)] = json.dumps({**accounting(), "session_id": second,
                                   "runs": [[TASK, 1], [OTHER_TASK, 2]]}).encode()
    def unreadable(*args):
        raise d.lc.RecordUnreadable("private")
    monkeypatch.setattr(d.lc, "_session_times", unreadable)
    assert d.lc.delete(PROJECT, scope="task", ident=TASK, by="P")["status"] == "incomplete"
    # LEAD NOTE (fu4, one atomic session state): a successful scrub publishes one <session>.state.json (and removes
    # the obsolete legacy pair); the retained values are read from its index/accounting components.
    state = index.with_name(second + policy.SESSION_STATE)
    assert json.loads(d.files[str(state)])["index"]["current_task"] == OTHER_TASK
    assert json.loads(d.files[str(state)])["accounting"]["runs"] == [[OTHER_TASK, 2]]


def test_rl_i_failed_replacement_keeps_chain_instead_of_deleting_it(deletion_disk, monkeypatch):
    from g6.harness.workflow import _store
    d = deletion_disk
    chain = _store.Chain(d.usage)
    rows = [{"kind": "x", "id": "gone", "body": {"task": TASK}},
            {"kind": "opt", "id": "stay", "body": {"choice": "out"}}]
    monkeypatch.setattr(chain, "_ledger", lambda: (SimpleNamespace(entries=lambda: rows), False))
    monkeypatch.setattr(_store, "_locked", lambda path: nullcontext())
    monkeypatch.setattr(_store, "ChainLedger", lambda path: SimpleNamespace(append=lambda *args: None))
    def fail(*args):
        raise OSError("private failed rename")
    monkeypatch.setattr(_store.os, "replace", fail)
    monkeypatch.setattr(d.lc, "_bound_chains", lambda *args: [("feedback", chain)])
    saved = d.files[str(d.usage)]
    result = d.lc.delete(PROJECT, scope="task", ident=TASK, by="P")
    assert result["status"] == "incomplete" and d.files[str(d.usage)] == saved
    assert not any(row[0] == "unlink" and row[1] == str(d.usage) for row in d.log)


@pytest.mark.parametrize("scope", ["run", "project"])
@pytest.mark.parametrize("previous", [False, True, "bare"])
def test_rl_h_withdrawal_removes_new_reservation_and_preserves_prior_positions(deletion_disk, monkeypatch,
                                                                          scope, previous):
    from g6.harness.workflow import _store, typed_writer as tw
    from tests.workflow.kit import OTHER_TASK, event
    from tests.workflow.w5_contract_fixture import sample
    d = deletion_disk
    if previous:
        d.files[str(d.other_file)] = b"retained"
        d.files[str(d.index)] = json.dumps({**body(), "next_seq": 7, "current_task": OTHER_TASK}).encode()
        d.files[str(d.usage)] = json.dumps({**accounting(), "event_count": 7,
                                          "runs": [] if previous == "bare" else [[OTHER_TASK, int(d.other_run, 16)]]}).encode()
    else:
        del d.files[str(d.index)], d.files[str(d.usage)]
    # LEAD NOTE (fu4 repair 1 completion): track the held locks so the run's os.stat can be checked under the
    # writer gate; the run chain carries its path and the writer stats it (disk_stat).
    held, base_lock, stats, appended = [], d.lc._locked, [], []
    @contextmanager
    def tracked(path):
        held.append(path.name)
        try:
            with base_lock(path):
                yield
        finally:
            held.pop()
    monkeypatch.setattr(d.lc, "_locked", tracked)
    disk_stat(monkeypatch, d, stats, held)
    monkeypatch.setattr(d.record, "append", lambda event: appended.append(event) or True, raising=False)
    monkeypatch.setattr(ss, "_locked", d.lc._locked)
    monkeypatch.setattr(tw, "_locked", d.lc._locked)
    # Earlier unit fixtures can first import the writer while the session module is injected.
    monkeypatch.setattr(tw, "session_path", ss.session_path)
    monkeypatch.setattr(tw, "load_session", ss.load_session)
    monkeypatch.setattr(tw, "load_accounting", ss.load_accounting)
    # LEAD NOTE (fu4, one atomic session state): the session store publishes through its own _replace binding.
    monkeypatch.setattr(ss, "_replace", _store._replace)
    monkeypatch.setattr(ss, "admit", lambda path: None)
    def chain(task, run):
        path = d.root / "tasks" / task / "runs" / (run + ".jsonl")
        return SimpleNamespace(exists=lambda: str(path) in d.files, path=path)
    monkeypatch.setattr(d.record, "run_chain", chain)
    real = tw.reserve_sequence
    def reserve(*args, **kwargs):
        seq = real(*args, **kwargs)
        d.files.pop(str(d.run_file))
        if scope == "project":
            # Simulate own-file removal before the writer's gate is taken by deletion's session pass.
            d.files.pop(str(d.other_file), None)
        return seq
    monkeypatch.setattr(tw, "reserve_sequence", reserve)
    # LEAD NOTE (fu4 R2): input only. _append now reserves at the event's own seq when it is above the persisted
    # next_seq (minimum=). The sample's seq 1 was always ignored before; seq 0 (the session's next position, as
    # append_typed supplies it) gives the same reservation at 0, the same withdrawal and the same files.
    own = event(d.run, "hook_observed", data={**sample("hook_observed"), **({} if previous else {"seq": 0})})
    usage = {**accounting(), "runs": [[TASK, int(d.run, 16)]], "event_count": 7 if previous else 0}
    with d.lc._locked(d.index.with_name(SESSION + "writer")), pytest.raises(
            tw.EventRefused, match="the run is no longer held"):
        tw._append(d.record, own, usage, [])
    # LEAD NOTE (fu4, one atomic session state): the session index is the legacy file or <session>.state.json;
    # its lock is the state file's; the kept prior positions are read from the one published document.
    state = d.index.with_name(SESSION + policy.SESSION_STATE)
    # LEAD NOTE (fu4 repair 1 completion, ruling 2): the withdrawal needs no session-byte read. The removed run's
    # chain was os.stat'ed under the writer gate and gave ENOENT; the reservation was withdrawn; nothing appended.
    import errno
    assert any(path == str(d.run_file) and error == errno.ENOENT and SESSION + "writer" in locks
               for path, error, locks in stats), stats
    assert appended == []
    if previous and scope == "run":
        kept = json.loads(d.files[str(state)])
        assert kept["index"]["next_seq"] == 7
        assert kept["accounting"]["event_count"] == 7
        assert kept["index"]["current_task"] == OTHER_TASK
    elif previous:
        # LEAD NOTE 2026-12-10 (w4c fu4 r2c step 2, ruling P1): a withdrawal removes ONLY this reservation from the
        # current state. The session existed with seven prior positions and OTHER_TASK's binding; removing the run
        # files during project deletion does not authorize erasing them (was: the state file is gone). The new
        # reservation is gone, the prior positions and binding survive, and no absent run stays listed.
        kept = json.loads(d.files[str(state)])
        assert kept["index"]["next_seq"] == 7
        assert kept["index"]["current_task"] == OTHER_TASK
        assert kept["accounting"]["event_count"] == 7
        assert kept["accounting"]["new_bytes"] == accounting()["new_bytes"]
        assert kept["accounting"]["runs"] == []
        assert str(d.index) not in d.files and str(d.usage) not in d.files
    else:
        assert str(state) not in d.files
        assert str(d.index) not in d.files and str(d.usage) not in d.files


def test_rl_h_project_deletion_waits_for_each_known_session_before_removing_it(deletion_disk):
    d = deletion_disk
    assert d.lc.delete(PROJECT, scope="project", by="P")["status"] == "deleted"
    writes = [row for row in d.log if row[0] == "unlink" and "/sessions/" in row[1]]
    # LEAD NOTE (fu4, one atomic session state): the session's index lock is now <session>.state.json's.
    assert writes and all(row[2][-2:] == (SESSION + "writer", SESSION + policy.SESSION_STATE) for row in writes)
    assert str(d.index) not in d.files and str(d.usage) not in d.files


def test_rl_c_session_directory_reparse_point_is_never_listed(deletion_disk, monkeypatch):
    import stat
    d = deletion_disk
    real = type(d.root).lstat
    def status(path):
        if path.name == "sessions":
            return SimpleNamespace(st_mode=stat.S_IFDIR, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
        return real(path)
    monkeypatch.setattr(type(d.root), "lstat", status)
    assert d.lc._session_paths(d.record) == []


def test_rl_l_preserving_write_uses_an_expiry_discoverable_part(monkeypatch, tmp_path):
    import re
    from pathlib import Path
    from g6.harness.workflow import _store, policy
    attempted = []
    monkeypatch.setattr(Path, "mkdir", lambda *args, **kwargs: None)
    def refuse(path, *args):
        attempted.append(path)
        raise OSError("injected write interruption")
    monkeypatch.setattr(_store.os, "open", refuse)
    with pytest.raises(OSError):
        # restated (lead ruling, 0.5.1): isolate this synthetic path from other test files.
        _store._replace_bytes((tmp_path / "unused") / (SESSION + policy.SESSION_SUFFIX), b"data", preserve_part=True)
    assert len(attempted) == 1
    assert re.fullmatch(r"[0-9a-f]{64}\.json\.part", attempted[0].name)


@pytest.mark.parametrize("session_only", [False, True])
@pytest.mark.parametrize("state", ["matching", "unrelated", "unreadable"])
def test_rl_h_busy_gate_cannot_hide_a_readable_scope_reference(deletion_disk, monkeypatch, session_only, state):
    from tests.workflow.kit import OTHER_TASK
    d = deletion_disk
    if state == "unrelated":
        d.files[str(d.index)] = json.dumps({**body(), "current_task": OTHER_TASK}).encode()
        d.files[str(d.usage)] = json.dumps({**accounting(), "runs": [[OTHER_TASK, 2]]}).encode()
    elif state == "unreadable":
        d.files[str(d.index)] = d.files[str(d.usage)] = b"\xff"
    if session_only:
        del d.files[str(d.run_file)]
    lock = d.lc._locked
    def busy(path):
        if path.name == SESSION + "writer":
            raise TimeoutError("injected gate wait expired")
        return lock(path)
    monkeypatch.setattr(d.lc, "_locked", busy)
    saved = {str(d.index): d.files[str(d.index)], str(d.usage): d.files[str(d.usage)]}
    result = d.lc.delete(PROJECT, scope="task", ident=TASK, by="P")
    assert result["status"] == ("incomplete" if state == "matching" else "refused" if session_only else "deleted")
    assert all(d.files[key] == data for key, data in saved.items())
    if state == "matching":
        assert "Ask again" in result["why"]
        assert d.lc.receipts(PROJECT)[0]["reason"] == "deletion_unfinished"
        monkeypatch.setattr(d.lc, "_locked", lock)
        assert d.lc.delete(PROJECT, scope="task", ident=TASK, by="P")["status"] == "deleted"


def test_lc4_busy_discovery_without_a_retry_line_writes_nothing(deletion_disk, monkeypatch):
    from g6.harness.workflow._store import RecordLockFailed

    d = deletion_disk
    d.files.clear()
    d.files[str(d.root / "unrelated")] = b"keep"
    saved = dict(d.files)
    def busy(*args):
        raise RecordLockFailed("its lock could not be acquired")
    monkeypatch.setattr(d.lc, "_holds", busy)
    result = d.lc.delete(PROJECT, scope="task", ident=TASK, by="P")
    assert (result["status"], result["removed"]) == ("incomplete", 0)
    assert d.files == saved


def test_lc4_receipt_read_error_precedes_every_removal(deletion_disk, monkeypatch):
    d = deletion_disk
    path = d.root / policy.RECEIPTS
    d.files[str(path)] = b"earlier receipts"
    saved = dict(d.files)
    read = type(path).read_bytes
    def failed_read(self):
        if str(self) == str(path):
            raise OSError("transient read failure")
        return read(self)
    monkeypatch.setattr(type(path), "read_bytes", failed_read)
    result = d.lc.delete(PROJECT, scope="task", ident=TASK, by="P")
    assert (result["status"], result["removed"]) == ("incomplete", 0)
    assert d.files == saved


def test_lc4_export_read_and_write_share_the_receipt_lock(deletion_disk, monkeypatch):
    d = deletion_disk
    def tasks(record):
        assert record is d.record
        assert d.log[-1] == ("lock", policy.RECEIPTS)
        return ()
    monkeypatch.setattr(d.lc, "_safe_tasks", tasks)
    assert str(d.lc.export(PROJECT)) == str(d.root / policy.INSPECTION)
    writes = [row for row in d.log if row[0] == "replace"]
    assert [row[1] for row in writes] == [str(d.root / policy.INSPECTION), str(d.root / policy.RECORD_MD)]
    assert all(row[2] == (policy.RECEIPTS,) for row in writes)


@pytest.mark.parametrize("action", ["annotate", "delete"])
def test_lc4_corrections_check_and_write_share_one_receipt_hold(deletion_disk, monkeypatch, action):
    d = deletion_disk
    target = d.record.events()[0]
    row = ({"action": "annotate", "target": target.event_id, "note": "a note", "by": "P"}
           if action == "annotate" else {"action": "delete", "scope": "task", "id": TASK, "by": "P"})
    d.files[str(d.root / policy.CORRECTIONS)] = json.dumps(
        {"schema": d.lc.CORRECTIONS_SCHEMA, "corrections": [row]}).encode()
    if action == "annotate":
        def check(record, row, events, moment):
            assert d.log[-1][0] == "read"
            assert d.log[-1][-1] == ("corrections", policy.RECEIPTS)
            def write():
                # Re-entering a real receipt lock would time out; the write must still own the original hold.
                with pytest.raises(TimeoutError):
                    with serial(d.root / policy.RECEIPTS):
                        pass
                return True
            return write
        monkeypatch.setitem(d.lc.ACTIONS, "annotate", check)
    lock, held = d.lc._locked, []
    @contextmanager
    def serial(path):
        if path.name == policy.RECEIPTS and policy.RECEIPTS in held:
            raise TimeoutError
        assert path.name not in held
        held.append(path.name)
        try:
            with lock(path):
                yield
        finally:
            held.pop()
    monkeypatch.setattr(d.lc, "_locked", serial)
    result = d.lc.apply_corrections(PROJECT)
    assert result["status"] == "applied" and result["applied"] == 1
    assert d.log.count(("lock", policy.RECEIPTS)) == 1
