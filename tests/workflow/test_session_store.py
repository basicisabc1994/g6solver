# SPDX-License-Identifier: Apache-2.0
"""The small session body refuses damage, including duplicate keys, before reserving."""
import json
from contextlib import contextmanager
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
