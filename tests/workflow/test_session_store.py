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
        def glob(self, pattern):
            return [path]
    record = SimpleNamespace(root=Folder(), tasks=lambda: (TASK,))
    monkeypatch.setattr(lc, "_locked", lambda path: nullcontext())
    monkeypatch.setattr(lc, "_session_times", lambda record: {})
    monkeypatch.setattr(ss, "load_session", lambda *args: state.copy())
    monkeypatch.setattr(ss, "load_accounting", lambda *args, **kwargs: {**accounting(), "runs": []})
    monkeypatch.setattr(lc, "receipts", lambda *args: ())
    monkeypatch.setattr(lc, "plain", lambda path: False)  # this fixture supplies no temporary accounting body
    real_exists = lc.os.path.lexists
    monkeypatch.setattr(lc.os.path, "lexists", lambda path: True if isinstance(path, Name) else real_exists(path))
    monkeypatch.setattr(lc, "_remove", lambda paths: removed.extend(paths) or len(paths))
    monkeypatch.setattr(lc, "_change_session_files", lambda paths, replacements=None:
                        lc._remove(paths) if replacements is None else 0)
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
    index = next(iter(record.root.glob("*.json")))
    orphan = SimpleNamespace(name=SESSION + ".usage.json", stat=lambda: SimpleNamespace(st_mtime=t0.timestamp()),
                             with_name=index.with_name)
    monkeypatch.setattr(record.root, "glob", lambda pattern: [orphan])
    monkeypatch.setattr(lc.os.path, "lexists", lambda path: getattr(path, "name", path) == SESSION + ".usage.json")
    monkeypatch.setattr(ss, "load_accounting", lambda *args, **kwargs: {"runs": [[TASK, 1]]})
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
    monkeypatch.setattr(ss, "load_accounting", lambda *args, **kwargs: dict(usage))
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
    monkeypatch.setattr(ss, "load_accounting", lambda *args, **kwargs: {**accounting(), "event_count": 2**53 - 1})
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
    monkeypatch.setattr(ss, "load_accounting", lambda *args, **kwargs: {**accounting(), "runs": []})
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
    monkeypatch.setattr(ss, "load_accounting", lambda record, session, **kwargs: {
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


def test_accounting_deleted_identity_with_no_retained_events_removes_pair(session_lifetime, monkeypatch):
    # D-2 supersedes L01: touched identities also bind a pair to deletion, even if its current task differs.
    from tests.workflow.kit import OTHER_TASK
    lc, record, state, removed, t0 = session_lifetime
    state["current_task"] = OTHER_TASK
    path = next(iter(record.root.glob("*.json")))
    usage = type(path)()
    usage.name = SESSION + ".usage.json"
    monkeypatch.setattr(record.root, "glob", lambda pattern: [path, usage])
    monkeypatch.setattr(record, "tasks", lambda: (OTHER_TASK,))
    monkeypatch.setattr(lc.os.path, "lexists", lambda path: True)
    monkeypatch.setattr(ss, "load_accounting", lambda *args, **kwargs: {"runs": [[TASK, 1]]})
    lc._remove_sessions(record, task=TASK)
    assert SESSION + ".json" in removed and SESSION + ".usage.json" in removed


def test_orphan_accounting_retains_its_own_other_task(session_lifetime, monkeypatch):
    # L02: the orphan's task comes from its touched run identities.
    from tests.workflow.kit import OTHER_TASK
    lc, record, state, removed, t0 = session_lifetime
    path = next(iter(record.root.glob("*.json")))
    usage = SimpleNamespace(name=SESSION + ".usage.json", stat=path.stat, with_name=path.with_name)
    monkeypatch.setattr(record.root, "glob", lambda pattern: [usage])
    monkeypatch.setattr(record, "tasks", lambda: (OTHER_TASK,))
    monkeypatch.setattr(lc.os.path, "lexists", lambda path: getattr(path, "name", path) == SESSION + ".usage.json")
    monkeypatch.setattr(ss, "load_accounting", lambda *args, **kwargs: {"runs": [[OTHER_TASK, 1]]})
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
    def write(path, text):
        data = json.loads(text)
        (state if "next_seq" in data else usage).update(data)
        writes.append(data)
    monkeypatch.setattr(ss, "write_whole", write)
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
        def glob(self, pattern):
            return [File(key) for key in sorted(files) if key.startswith(self.key + "/")
                    and "/" not in key[len(self.key) + 1:] and fnmatch.fnmatch(File(key).name, pattern)]
        def rglob(self, pattern):
            return [File(key) for key in sorted(files) if key.startswith(self.key + "/")]
        def iterdir(self):
            names = {key[len(self.key) + 1:].split("/", 1)[0] for key in files if key.startswith(self.key + "/")}
            return [self / name for name in sorted(names)]
        def stat(self):
            return SimpleNamespace(st_mtime=T0.timestamp(), st_size=len(files[self.key]))
        def read_bytes(self):
            log.append(("read", self.key, tuple(locks)))
            return files[self.key]
        def read_text(self, **kwargs):
            return self.read_bytes().decode(kwargs.get("encoding", "utf-8"))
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
        return [row for key, row in rows.items() if key in files
                and all(getattr(row, key) == value for key, value in kwargs.items())]
    record = SimpleNamespace(project=PROJECT, root=root, events=events,
        tasks=lambda: tuple(task for task in (TASK, OTHER_TASK) if (root / "tasks" / task).is_dir()),
        annotations=lambda task: (),
        run_chain=lambda task, run: SimpleNamespace(path=root / "tasks" / task / "runs" / (run + policy.RUN_SUFFIX),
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
    real_exists = lc.os.path.lexists
    monkeypatch.setattr(lc.os.path, "lexists", lambda path: (str(path) in files or path.is_dir()) if isinstance(path, File)
                        else real_exists(path))
    monkeypatch.setattr(lc, "ProjectRecord", lambda project: record)
    monkeypatch.setattr(lc, "_locked", lock)
    monkeypatch.setattr(lc, "plain", lambda path: str(path) in files)
    monkeypatch.setattr(ss, "plain", lambda path: str(path) in files)
    monkeypatch.setattr(lc, "write_whole", replace)
    monkeypatch.setattr(lc, "_bound_chains", lambda *args: [])
    monkeypatch.setattr(lc, "_prune", lambda *args: None)
    monkeypatch.setattr(lc, "_expire_chain_files", lambda *args: 0)
    def remove_tree(path, **kwargs):
        for child in path.rglob("*"):
            child.unlink()
    monkeypatch.setattr(lc.shutil, "rmtree", remove_tree)
    # _replace is the existing removal-only rewrite primitive, including when collection is off.
    from g6.harness.workflow import _store
    monkeypatch.setattr(_store, "_replace", replace)
    return SimpleNamespace(lc=lc, record=record, files=files, denied=denied, log=log, root=root, index=index,
        usage=usage, run=run, run_file=run_file, other_run=other_run, other_file=other_file, now=T0)


@pytest.mark.parametrize("scope", ["task", "run"])
@pytest.mark.parametrize("failed", ["index", "usage"])
def test_partial_deletion_can_finish_with_one_truthful_receipt(deletion_disk, scope, failed):
    # D-1: zeroing partial progress, deleting usage separately, or refusing session-only targets fails this.
    d = deletion_disk
    d.denied.add(str(getattr(d, failed)))
    ident = TASK if scope == "task" else d.run
    first = d.lc.delete(PROJECT, scope=scope, ident=ident, by="person", now=d.now)
    assert first["status"] == "incomplete" and first["removed"] == 1, (first, d.log)
    assert str(d.run_file) not in d.files
    assert str(d.index) in d.files and str(d.usage) in d.files
    assert len(d.lc.receipts(PROJECT)) == 1
    d.denied.clear()
    second = d.lc.delete(PROJECT, scope=scope, ident=ident, by="person", now=d.now)
    assert second["status"] == "deleted" and second["removed"] == 2
    assert str(d.index) not in d.files and str(d.usage) not in d.files
    receipt, = d.lc.receipts(PROJECT)
    assert receipt["removed"] == 3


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
def test_receipt_update_failure_after_all_removals_cannot_make_a_retry_target(deletion_disk, monkeypatch,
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
    saved = dict(d.files)
    monkeypatch.setattr(d.lc, "write_whole", write)
    again = d.lc.delete(PROJECT, scope="task", ident=TASK, by="person", now=d.now + timedelta(days=2))
    assert again["status"] == "refused" and again["removed"] == 0
    assert d.files == saved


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
    kept = json.loads(d.files[str(d.usage)])
    assert kept["runs"] == [[OTHER_TASK, int(d.other_run, 16)]]
    assert kept["event_count"] == 9 and kept["new_bytes"] == usage["new_bytes"]
    if scope == "task":
        assert json.loads(d.files[str(d.index)])["current_task"] == OTHER_TASK
    rewrites = [row for row in d.log if row[0] == "replace" and row[1] in (str(d.index), str(d.usage))]
    assert rewrites and all(SESSION + "writer" in row[2] and row[2][-1] == SESSION + ".json"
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
    def fail(path, text):
        if str(path) == str(d.index):
            raise PermissionError("injected second rewrite failure")
        return replace(path, text)
    monkeypatch.setattr(_store, "_replace", fail)
    result = d.lc.delete(PROJECT, scope="task", ident=TASK, by="person", now=d.now)
    assert result["status"] == "incomplete" and result["removed"] == 1
    assert json.loads(d.files[str(d.usage)]) == original
    assert json.loads(d.files[str(d.index)])["current_task"] == TASK
    monkeypatch.setattr(_store, "_replace", replace)
    assert d.lc.delete(PROJECT, scope="task", ident=TASK, by="person", now=d.now)["status"] == "deleted"
    assert json.loads(d.files[str(d.index)])["current_task"] == OTHER_TASK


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
    assert reads and all(row[2] == (SESSION + "writer", SESSION + ".json") for row in reads)
    second = d.lc.delete(PROJECT, scope=scope, ident=ident, by="person", now=d.now + timedelta(days=1))
    assert second["status"] == "deleted" and part not in d.files
    unlink, = [row for row in d.log if row[0] == "unlink"]
    assert unlink[1] == part and unlink[2][0] == SESSION + "writer" and unlink[2][-1] == SESSION + ".json"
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
    d.lc.expire(PROJECT, now=d.now + timedelta(days=201))
    assert str(d.index) in d.files and str(d.usage) in d.files
