# SPDX-License-Identifier: Apache-2.0
"""Reading a workflow session never opens its writer gate or creates durable state."""
from pathlib import Path
import json
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from g6.harness import session_frame
from g6.harness.workflow import session_store, typed_writer
from g6.harness.workflow.record import ProjectRecord
from g6.harness.workflow_boundary import EventBoundary
from tests.workflow.kit import PROJECT, TASK, started


@pytest.mark.parametrize("published", [False, True])
def test_frame_history_read_never_acquires_a_writer_lock(tmp_path, monkeypatch, published):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    record = ProjectRecord(PROJECT)
    run = started(record)
    session = "d" * 64
    if published:
        result = typed_writer.append_typed(record, TASK, run, "hook_observed", session_id=session,
                                           phase="unknown", data={"event": "stop", "input_schema": "valid"})
        assert result.status == "written"
    frame = session_frame.Frame(EventBoundary(record, TASK, run, session, "unknown"), tmp_path, "task")

    def tree():
        return {str(p.relative_to(record.root)): p.read_bytes() if p.is_file() else None
                for p in record.root.rglob("*")}

    before = tree()

    def no_writer(*args, **kwargs):
        pytest.fail("a history read acquired the session writer gate")

    monkeypatch.setattr(typed_writer, "_locked", no_writer)
    monkeypatch.setattr(session_store, "_locked", no_writer)
    events = frame._events()
    assert [e.kind for e in events] == (["hook_observed"] if published else [])
    assert tree() == before
    assert session_store.session_path(record, session).parent.exists() is published


def test_bound_history_uses_one_read_without_a_writer_lock(monkeypatch):
    event = SimpleNamespace(kind="state_bound", task=TASK, run="b" * 32,
                            data={"w_version": 1, "session_id": "d" * 64, "seq": 0, "phase": "unknown"})
    record = SimpleNamespace(events=lambda **kw: [event])
    monkeypatch.setattr(session_frame.adapters, "identities", lambda *args: (PROJECT, TASK))
    monkeypatch.setattr(session_frame.record, "ProjectRecord", lambda *args: record)
    monkeypatch.setattr(session_frame, "Frame", lambda *args, **kw: (args, kw))
    monkeypatch.setattr(session_frame.policy, "enabled", lambda: (True, ""))
    reads = []

    def read(held, session, task):
        reads.append((held, session, task, typed_writer._cleanup_legacy.get()))
        return {"closed": False, "current_task": TASK, "next_seq": 1}

    monkeypatch.setattr(typed_writer, "load_session", read)
    monkeypatch.setattr(typed_writer, "_locked", lambda *args: pytest.fail("bound read acquired a writer lock"))
    assert session_frame.bound(Path("repository"), "task") is not None
    assert reads == [(record, "d" * 64, TASK, False)]


@pytest.mark.parametrize("reader", ["load_session", "load_accounting", "load_pair"])
def test_published_session_reads_leave_legacy_peers_and_lock_names_untouched(tmp_path, monkeypatch, reader):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    record = ProjectRecord(PROJECT)
    session = "d" * 64
    session_store.reserve_sequence(record, session, TASK)
    path = session_store.session_path(record, session)
    document = json.loads(path.read_bytes())
    peers = session_store.legacy_paths(path, session)
    for peer, body in zip(peers, (document["index"], document["accounting"])):
        peer.write_text(json.dumps(body), encoding="utf-8")
    for lock in path.parent.glob("*.lock"):
        lock.unlink()
    before = {p.name: p.read_bytes() for p in path.parent.iterdir()}

    def no_writer(*args, **kwargs):
        pytest.fail("a session read acquired a writer lock for legacy cleanup")

    monkeypatch.setattr(session_store, "_locked", no_writer)
    args = (record, session) if reader == "load_accounting" else (record, session, TASK)
    # restated (lead ruling, repair 2): an ordinary read still finishes legacy cleanup (the fu4 migration-cut and
    # fu5 probe contracts); the frame's review-time history and binding reads run with cleanup off, as here.
    token = session_store._cleanup_legacy.set(False)
    try:
        got = getattr(session_store, reader)(*args)
    finally:
        session_store._cleanup_legacy.reset(token)
    expected = (document["index"], document["accounting"]) if reader == "load_pair" else document[
        "accounting" if reader == "load_accounting" else "index"]
    assert got == expected
    assert {p.name: p.read_bytes() for p in path.parent.iterdir()} == before


def test_tool_inventory_without_write_allowance_never_opens_a_lock(tmp_path, monkeypatch):
    record = SimpleNamespace(project=PROJECT, root=tmp_path / "workflow" / PROJECT)
    frame = session_frame.Frame(EventBoundary(record, TASK, "b" * 32, "d" * 64, "unknown"), tmp_path, "task")
    path = tmp_path / "absent" / "memo.tool.json"
    inventory = SimpleNamespace(policy=None, attachments=(), paths=(), status="incomplete", unsafe=())
    monkeypatch.setattr(frame, "_tool_inventory_path", lambda: path)
    monkeypatch.setattr(session_frame.protection, "compose_protected_set", lambda *a, **kw: inventory)
    monkeypatch.setattr(session_frame, "_observation_allowed", lambda: False)
    monkeypatch.setattr(typed_writer, "_locked", lambda *a: pytest.fail("read-only inventory opened a writer lock"))
    assert frame.tool_inventory() is inventory
    assert not path.parent.exists()


def test_absent_task_binding_noop_never_opens_a_session_lock(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    record = ProjectRecord(PROJECT)
    session = "d" * 64
    monkeypatch.setattr(session_store, "_locked", lambda *a: pytest.fail("no-op binding opened a writer lock"))
    session_store.bind_current_task(record, session, TASK)
    assert not session_store.session_path(record, session).parent.exists()


def test_protection_frame_persistence_locks_its_own_document(tmp_path, monkeypatch):
    from g6.harness.workflow import _store

    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    record = SimpleNamespace(project=PROJECT, root=tmp_path / "workflow" / PROJECT,
                             run_chain=lambda *args: SimpleNamespace(exists=lambda: True))
    frame = session_frame.Frame(EventBoundary(record, TASK, "b" * 32, "d" * 64, "unknown"), tmp_path, "task")
    path = tmp_path / "frame.json"
    locks, writes = [], []

    @contextmanager
    def lock(target):
        locks.append(target)
        yield

    monkeypatch.setattr(frame, "_state_path", lambda: path)
    monkeypatch.setattr(frame, "_saved_held", lambda: False)
    monkeypatch.setattr(session_frame, "_observation_allowed", lambda: True)
    monkeypatch.setattr(typed_writer, "_locked", lock)
    monkeypatch.setattr(_store, "write_whole", lambda target, body: writes.append((target, json.loads(body))))
    frame._persist()
    assert locks == [path]
    assert writes == [(path, {"schema": "g6.session_frame.manifest.v1", "baseline": None,
                             "previous": None, "held": False})]
    assert not record.root.exists()


def test_protection_frame_save_repeats_under_the_gate_once_its_session_publishes(tmp_path, monkeypatch):
    from g6.harness.workflow import _store, policy

    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    record = SimpleNamespace(project=PROJECT, root=tmp_path / "workflow" / PROJECT,
                             run_chain=lambda *args: SimpleNamespace(exists=lambda: True))
    frame = session_frame.Frame(EventBoundary(record, TASK, "b" * 32, "d" * 64, "unknown"), tmp_path, "task")
    path = tmp_path / "frame.json"
    gate = typed_writer.session_path(record, "d" * 64).with_name("d" * 64 + policy.SESSION_WRITER)
    published, saved, locks, writes = iter((False, True)), iter((False, True)), [], []

    @contextmanager
    def lock(target):
        locks.append(target)
        yield

    # A gated save of another frame stored a hold between this frame's check and its first save.
    monkeypatch.setattr(frame, "_session_stored", lambda: next(published))
    monkeypatch.setattr(frame, "_state_path", lambda: path)
    monkeypatch.setattr(frame, "_saved_held", lambda: next(saved))
    monkeypatch.setattr(session_frame, "_observation_allowed", lambda: True)
    monkeypatch.setattr(typed_writer, "_locked", lock)
    monkeypatch.setattr(_store, "write_whole", lambda target, body: writes.append(json.loads(body)["held"]))
    frame._persist()
    assert locks == [path, gate]
    assert writes == [False, True] and frame._held is True
    assert not record.root.exists()
