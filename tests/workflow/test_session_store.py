# SPDX-License-Identifier: Apache-2.0
"""The small session body refuses damage, including duplicate keys, before reserving."""
import json
from contextlib import contextmanager, nullcontext
from datetime import timedelta
from types import SimpleNamespace

import pytest

from g6.harness.workflow import session_store as ss
from tests.workflow.kit import PROJECT, TASK

SESSION = "a" * 64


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
    with pytest.raises(ValueError):
        ss.load_session(SimpleNamespace(project=PROJECT), SESSION, TASK)


def test_reservation_is_synced_while_locked_and_returns_before_append(monkeypatch):
    log, state = [], body()
    @contextmanager
    def lock(path):
        log.append("lock")
        yield
        log.append("release")
    def write(path, text):
        log.append("write")
        assert json.loads(text) == (accounting() if len(log) == 3 else {**state, "next_seq": 1})
    monkeypatch.setattr(ss, "session_path", lambda *args: Index(""))
    monkeypatch.setattr(ss, "load_session", lambda *args: dict(state))
    monkeypatch.setattr(ss, "admit", lambda path: log.append("admit"))
    monkeypatch.setattr(ss, "_locked", lock)
    monkeypatch.setattr(ss, "write_whole", write)
    assert ss.reserve_sequence(SimpleNamespace(project=PROJECT), SESSION, TASK, accounting=accounting()) == 0
    assert log == ["admit", "lock", "write", "write", "release"]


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
def session_lifetime(monkeypatch):
    from g6.harness.workflow import lifecycle as lc
    from tests.workflow.kit import T0
    removed = []
    state = body()
    class File:
        name = SESSION + ".json"
        def __lt__(self, other):
            return self.name < other.name
        def stat(self):
            return SimpleNamespace(st_mtime=T0.timestamp())
        def with_name(self, name):
            return name
    path = File()
    class Folder:
        def __truediv__(self, name):
            return self
        def is_dir(self):
            return True
        def glob(self, pattern):
            return [path]
    record = SimpleNamespace(root=Folder(), tasks=lambda: (TASK,))
    monkeypatch.setattr(lc, "_locked", lambda path: nullcontext())
    monkeypatch.setattr(lc, "_session_times", lambda record: {})
    monkeypatch.setattr(ss, "load_session", lambda *args: state.copy())
    monkeypatch.setattr(lc, "_remove", lambda paths: removed.extend(paths) or len(paths))
    return lc, record, state, removed, T0


def test_expiry_does_not_keep_old_index_for_a_newer_task(session_lifetime):
    lc, record, state, removed, t0 = session_lifetime
    lc._remove_sessions(record, moment=t0 + timedelta(days=181))
    assert removed  # R-11: current task exists, index itself has expired


def test_young_current_task_reservation_keeps_index(session_lifetime):
    lc, record, state, removed, t0 = session_lifetime
    old_event = (t0 - timedelta(days=400)).strftime(lc.TIME_FORMAT)
    lc._remove_sessions(record, moment=t0 + timedelta(days=100), before={SESSION: [old_event]})
    assert removed == []  # M36/M37: neither missing guard nor 18-day retention


def test_current_task_does_not_retain_index_at_the_period_boundary(session_lifetime):
    lc, record, state, removed, t0 = session_lifetime
    old_event = (t0 - timedelta(days=400)).strftime(lc.TIME_FORMAT)
    lc._remove_sessions(record, moment=t0 + timedelta(days=180), before={SESSION: [old_event]})
    assert removed


def test_task_removal_before_pruning_keeps_other_task_reservation(session_lifetime):
    from tests.workflow.kit import OTHER_TASK
    lc, record, state, removed, t0 = session_lifetime
    # The just-emptied TASK folder is still in tasks() when _remove_sessions runs.
    state["current_task"] = OTHER_TASK
    lc._remove_sessions(record, task=TASK)
    assert removed == []  # M38: no retained events and no relation to the deleted task


def test_last_task_removal_deletes_session_before_pruning(session_lifetime):
    lc, record, state, removed, t0 = session_lifetime
    lc._remove_sessions(record, task=TASK)
    assert removed  # TASK still appears in tasks(), but cannot retain its own index
    assert SESSION + ".usage.json" in removed


def test_orphan_accounting_expires_if_crash_preceded_first_index(session_lifetime, monkeypatch):
    lc, record, state, removed, t0 = session_lifetime
    orphan = SimpleNamespace(name=SESSION + ".usage.json", stat=lambda: SimpleNamespace(st_mtime=t0.timestamp()),
                             with_name=lambda name: name)
    monkeypatch.setattr(record.root, "glob", lambda pattern: [orphan])
    monkeypatch.setattr(lc.os.path, "lexists", lambda path: getattr(path, "name", path) == SESSION + ".usage.json")
    monkeypatch.setattr(ss, "load_accounting", lambda *args: {"runs": [[TASK, 1]]})
    lc._remove_sessions(record, moment=t0 + timedelta(days=181))
    assert SESSION + ".usage.json" in removed


@pytest.mark.parametrize("fault", ["foreign_session", "oversize_valid"])
def test_index_refuses_foreign_identity_and_oversize_valid_json(monkeypatch, fault):
    data = body()
    if fault == "foreign_session":
        data["session_id"] = "b" * 64
    text = json.dumps(data) + (" " * 1025 if fault == "oversize_valid" else "")
    monkeypatch.setattr(ss, "session_path", lambda *args: Index(text))
    monkeypatch.setattr(ss, "plain", lambda path: True)
    with pytest.raises(ss.SessionRefused):
        ss.load_session(None, SESSION, TASK)


def test_sequence_exhaustion_closed_index_and_durable_close(monkeypatch):
    state, writes = body(), []
    monkeypatch.setattr(ss, "session_path", lambda *args: Index(""))
    monkeypatch.setattr(ss, "admit", lambda path: None)
    monkeypatch.setattr(ss, "_locked", lambda path: nullcontext())
    monkeypatch.setattr(ss, "load_session", lambda *args: state.copy())
    monkeypatch.setattr(ss, "write_whole", lambda path, text: writes.append(json.loads(text)))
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
    assert writes[-1]["closed"] is True


def test_accounting_is_durable_before_sequence_and_contains_no_events(monkeypatch):
    from pathlib import Path
    writes = []
    usage = dict(schema="workflow_session_usage_v1", session_id=SESSION, event_count=1, new_bytes=1200,
                 runs=[[TASK, 12]])
    monkeypatch.setattr(ss, "session_path", lambda *args: Path("unused") / (SESSION + ".json"))
    monkeypatch.setattr(ss, "admit", lambda path: None)
    monkeypatch.setattr(ss, "_locked", lambda path: nullcontext())
    monkeypatch.setattr(ss, "load_session", lambda *args: body())
    monkeypatch.setattr(ss, "write_whole", lambda path, text: writes.append((path.name, json.loads(text))))
    assert ss.reserve_sequence(None, SESSION, TASK, accounting=usage) == 0
    assert writes == [(SESSION + ".usage.json", usage), (SESSION + ".json", {**body(), "next_seq": 1})]


@pytest.mark.parametrize("next_seq,count", [(0, 0), (4, 1)])
def test_default_reservation_charges_gap_under_writer_gate_before_index(monkeypatch, next_seq, count):
    # V-6/V-12: restoring the default must not restore an index-only write or lose existing usage.
    from pathlib import Path
    writes, held = [], []
    state = {**body(), "next_seq": next_seq}
    usage = {**accounting(), "event_count": count}
    @contextmanager
    def lock(path):
        held.append(path.name)
        yield
        held.pop()
    def write(path, text):
        assert held == [SESSION + "writer", SESSION + ".json"]
        writes.append((path.name, json.loads(text)))
    monkeypatch.setattr(ss, "session_path", lambda *args: Path("unused") / (SESSION + ".json"))
    monkeypatch.setattr(ss, "load_session", lambda *args: dict(state))
    monkeypatch.setattr(ss, "load_accounting", lambda *args: dict(usage))
    monkeypatch.setattr(ss, "admit", lambda path: None)
    monkeypatch.setattr(ss, "_locked", lock)
    monkeypatch.setattr(ss, "write_whole", write)
    assert ss.reserve_sequence(None, SESSION, TASK) == next_seq
    assert writes == [(SESSION + ".usage.json", {**usage, "event_count": next_seq + 1}),
                      (SESSION + ".json", {**state, "next_seq": next_seq + 1})]
    assert usage["event_count"] == count and held == []


def test_default_reservation_refuses_accounting_counter_overflow_before_writes(monkeypatch):
    # A reservation without an event still cannot write a counter outside U.
    monkeypatch.setattr(ss, "session_path", lambda *args: Index(""))
    monkeypatch.setattr(ss, "admit", lambda path: None)
    monkeypatch.setattr(ss, "_locked", lambda path: nullcontext())
    monkeypatch.setattr(ss, "load_session", lambda *args: body())
    monkeypatch.setattr(ss, "load_accounting", lambda *args: {**accounting(), "event_count": 2**53 - 1})
    writes = []
    monkeypatch.setattr(ss, "write_whole", lambda *args: writes.append(args))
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
    with pytest.raises(ss.SessionRefused, match="session_invalid"):
        ss.load_accounting(None, SESSION)


def test_reservation_updates_current_task_and_preserves_accounting_order(monkeypatch):
    # A08: a reservation in a second task must update the index's current task.
    from pathlib import Path
    from tests.workflow.kit import OTHER_TASK
    writes = []
    state = {**body(), "next_seq": 4}
    usage = dict(schema=ss.ACCOUNTING_SCHEMA, session_id=SESSION, event_count=5, new_bytes=5000,
                 runs=[[TASK, 1], [OTHER_TASK, 2]])
    monkeypatch.setattr(ss, "session_path", lambda *args: Path("unused") / (SESSION + ".json"))
    monkeypatch.setattr(ss, "load_session", lambda *args: state.copy())
    monkeypatch.setattr(ss, "admit", lambda path: None)
    monkeypatch.setattr(ss, "_locked", lambda path: nullcontext())
    monkeypatch.setattr(ss, "write_whole", lambda path, text: writes.append((path.name, json.loads(text))))
    assert ss.reserve_sequence(None, SESSION, OTHER_TASK, accounting=usage) == 4
    assert writes == [(SESSION + ".usage.json", usage),
                      (SESSION + ".json", {**state, "next_seq": 5, "current_task": OTHER_TASK})]


def test_session_removal_deletes_index_before_accounting(session_lifetime):
    # V-8: a failed index unlink must leave its accounting intact.
    lc, record, state, removed, t0 = session_lifetime
    lc._remove_sessions(record, task=TASK)
    assert removed.index(SESSION + ".json") < removed.index(SESSION + ".usage.json")


def test_failed_index_removal_is_not_reported_deleted(session_lifetime, monkeypatch):
    lc, record, state, removed, t0 = session_lifetime
    monkeypatch.setattr(lc, "ProjectRecord", lambda project: record)
    monkeypatch.setattr(lc, "_bound_chains", lambda *args: [])
    monkeypatch.setattr(lc, "_drop_export", lambda *args: 0)
    monkeypatch.setattr(lc, "_prune", lambda *args: None)
    monkeypatch.setattr(lc, "_receipt", lambda *args: {})
    def remove(paths):
        for path in paths:
            if path == SESSION + ".json":
                raise OSError("injected index unlink failure")
            removed.append(path)
        return len(paths)
    monkeypatch.setattr(lc, "_remove", remove)
    result = lc.delete(PROJECT, scope="task", ident=TASK, by="person", now=t0)
    assert result["status"] == "incomplete"
    assert SESSION + ".usage.json" not in removed


@pytest.mark.parametrize("fail_index", [False, True])
def test_shared_task_cleanup_handles_both_files_from_one_directory_snapshot(session_lifetime, monkeypatch,
                                                                          fail_index):
    # V-8/regression: revisiting the removed usage path must not turn successful deletion into incomplete.
    from tests.workflow.kit import OTHER_TASK
    lc, record, state, removed, t0 = session_lifetime
    state["current_task"] = OTHER_TASK
    index = next(iter(record.root.glob("*.json")))
    usage = type(index)()
    usage.name = SESSION + ".usage.json"
    live = {index.name, usage.name}
    retained = {SESSION: [t0.strftime(lc.TIME_FORMAT)]}
    def stat(path):
        if path.name not in live:
            raise FileNotFoundError("already removed from directory snapshot")
        return SimpleNamespace(st_mtime=t0.timestamp())
    def remove(paths):
        for path in paths:
            if path == index.name and fail_index:
                raise PermissionError("injected index unlink failure")
            if isinstance(path, str) and path in live:
                live.remove(path)
                removed.append(path)
        return 0
    monkeypatch.setattr(type(index), "stat", stat)
    monkeypatch.setattr(record.root, "glob", lambda pattern: [index, usage])
    monkeypatch.setattr(record, "tasks", lambda: (TASK, OTHER_TASK))
    monkeypatch.setattr(lc.os.path, "lexists", lambda path: getattr(path, "name", path) in live)
    monkeypatch.setattr(lc, "ProjectRecord", lambda project: record)
    monkeypatch.setattr(lc, "_session_times", lambda record: dict(retained))
    monkeypatch.setattr(ss, "load_accounting", lambda *args: {**accounting(), "runs": []})
    monkeypatch.setattr(lc, "_bound_chains", lambda *args: [])
    monkeypatch.setattr(lc, "_drop_export", lambda *args: 0)
    monkeypatch.setattr(lc, "_prune", lambda *args: None)
    monkeypatch.setattr(lc, "_receipt", lambda *args: {})
    monkeypatch.setattr(lc, "_remove", remove)
    assert lc.delete(PROJECT, scope="task", ident=TASK, by="person", now=t0)["status"] == "deleted"
    assert live == {index.name, usage.name}
    retained.clear()
    result = lc.delete(PROJECT, scope="task", ident=OTHER_TASK, by="person", now=t0)
    assert result["status"] == ("incomplete" if fail_index else "deleted")
    assert live == ({index.name, usage.name} if fail_index else set())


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
    monkeypatch.setattr(ss, "load_accounting", lambda record, session: {
        **accounting(), "session_id": session, "event_count": 0, "new_bytes": 0, "runs": []})
    monkeypatch.setattr(ss, "write_whole", lambda *args: None)
    for n in range(8):
        assert ss.reserve_sequence(record, f"{n:064x}", TASK) == 0
    monkeypatch.setattr(record.root, "glob", lambda pattern: paths)
    monkeypatch.setattr(lc, "_expire_chain_files", lambda *args: 0)
    monkeypatch.setattr(lc, "_drop_export", lambda *args: 0)
    monkeypatch.setattr(lc, "_prune", lambda *args: None)
    monkeypatch.setattr(lc, "receipts", lambda *args: ())
    monkeypatch.setattr(lc, "_receipt", lambda *args: {})
    assert lc.expire(PROJECT, now=t0 + timedelta(days=181))["status"] == "expired"
    assert calls == [1]


def test_accounting_beside_index_is_not_an_orphan(session_lifetime, monkeypatch):
    # L01: only the index may decide deletion of an existing pair.
    from tests.workflow.kit import OTHER_TASK
    lc, record, state, removed, t0 = session_lifetime
    state["current_task"] = OTHER_TASK
    path = next(iter(record.root.glob("*.json")))
    usage = type(path)()
    usage.name = SESSION + ".usage.json"
    monkeypatch.setattr(record.root, "glob", lambda pattern: [path, usage])
    monkeypatch.setattr(record, "tasks", lambda: (OTHER_TASK,))
    monkeypatch.setattr(lc.os.path, "lexists", lambda path: True)
    monkeypatch.setattr(ss, "load_accounting", lambda *args: {"runs": [[TASK, 1]]})
    lc._remove_sessions(record, task=TASK)
    assert removed == []


def test_orphan_accounting_retains_its_own_other_task(session_lifetime, monkeypatch):
    # L02: the orphan's task comes from its touched run identities.
    from tests.workflow.kit import OTHER_TASK
    lc, record, state, removed, t0 = session_lifetime
    path = next(iter(record.root.glob("*.json")))
    usage = SimpleNamespace(name=SESSION + ".usage.json", stat=path.stat, with_name=path.with_name)
    monkeypatch.setattr(record.root, "glob", lambda pattern: [usage])
    monkeypatch.setattr(record, "tasks", lambda: (OTHER_TASK,))
    monkeypatch.setattr(lc.os.path, "lexists", lambda path: getattr(path, "name", path) == SESSION + ".usage.json")
    monkeypatch.setattr(ss, "load_accounting", lambda *args: {"runs": [[OTHER_TASK, 1]]})
    lc._remove_sessions(record, task=TASK, before={SESSION: ["old"]})
    assert removed == []


def test_deleted_tasks_prior_session_reference_allows_cleanup(session_lifetime):
    # L04: the current task can be absent while the deleted task formerly held the session.
    from tests.workflow.kit import OTHER_TASK
    lc, record, state, removed, t0 = session_lifetime
    state["current_task"] = OTHER_TASK
    lc._remove_sessions(record, task=TASK, before={SESSION: ["old"]})
    assert SESSION + ".json" in removed and SESSION + ".usage.json" in removed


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
    assert lc._remove_sessions(record, moment=t0 + timedelta(days=181)) == 0
    assert removed == []


@pytest.mark.parametrize("retained_run", [False, True])
def test_expiry_snapshot_tracks_whole_run_removal(session_lifetime, monkeypatch, retained_run):
    # Removing a run removes its references from the one scan; an old event in a live run still retains its index.
    from tests.workflow.kit import event
    from tests.workflow.w5_contract_fixture import sample
    lc, record, state, removed, t0 = session_lifetime
    old = event("b" * 32, "hook_observed", data=sample("hook_observed"))
    recent = event("b" * 32, "hook_observed", "recent", days=181,
                   data={**old.data, "session_id": "b" * 64})
    monkeypatch.setattr(record, "events", lambda **kwargs: [old, recent] if retained_run else [old], raising=False)
    monkeypatch.setattr(record, "annotations", lambda task: (), raising=False)
    monkeypatch.setattr(lc, "ProjectRecord", lambda project: record)
    times = {SESSION: [old.at], **({"b" * 64: [recent.at]} if retained_run else {})}
    monkeypatch.setattr(lc, "_session_times", lambda record: times)
    monkeypatch.setattr(lc, "_run_files", lambda *args: ["run-file"])
    monkeypatch.setattr(lc, "_expire_chain_files", lambda *args: 0)
    monkeypatch.setattr(lc, "_drop_export", lambda *args: 0)
    monkeypatch.setattr(lc, "_prune", lambda *args: None)
    monkeypatch.setattr(lc, "receipts", lambda *args: ())
    monkeypatch.setattr(lc, "_receipt", lambda *args: {})
    lc.expire(PROJECT, now=t0 + timedelta(days=181))
    assert (SESSION + ".json" in removed) is (not retained_run)
    assert ("run-file" in removed) is (not retained_run)


def test_expiry_defers_index_changed_since_snapshot(session_lifetime):
    lc, record, state, removed, t0 = session_lifetime
    lc._remove_sessions(record, moment=t0 + timedelta(days=181), snapshot=({}, t0))
    assert removed == []


@pytest.mark.parametrize("usage", [None, {}, {"extra": 1}])
def test_explicit_invalid_accounting_cannot_advance_index(monkeypatch, usage):
    def unexpected(*args):
        pytest.fail("invalid accounting reached reservation I/O")
    monkeypatch.setattr(ss, "session_path", unexpected)
    with pytest.raises(ss.SessionRefused):
        ss.reserve_sequence(None, SESSION, TASK, accounting=usage)
