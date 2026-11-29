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


def body():
    return dict(schema="workflow_session_v1", session_id=SESSION, current_task=TASK, next_seq=0, closed=False)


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
        assert log == ["admit", "lock", "write"]
        assert json.loads(text) == {**state, "next_seq": 1}
    monkeypatch.setattr(ss, "session_path", lambda *args: Index(""))
    monkeypatch.setattr(ss, "load_session", lambda *args: dict(state))
    monkeypatch.setattr(ss, "admit", lambda path: log.append("admit"))
    monkeypatch.setattr(ss, "_locked", lock)
    monkeypatch.setattr(ss, "write_whole", write)
    assert ss.reserve_sequence(SimpleNamespace(project=PROJECT), SESSION, TASK) == 0
    assert log == ["admit", "lock", "write", "release"]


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
    monkeypatch.setattr(lc.os.path, "lexists", lambda path: False)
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
        ss.reserve_sequence(None, SESSION, TASK)
    assert writes == []
    state.update(next_seq=0, closed=True)
    with pytest.raises(ss.SessionRefused, match="session_closed"):
        ss.reserve_sequence(None, SESSION, TASK)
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
