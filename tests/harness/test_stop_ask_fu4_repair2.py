# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Repair 2: distinguish committed continuations, review errors and unreadable Stop state."""
import json
import os
import threading
from pathlib import Path

import pytest

from g6.harness import completion_loop as loop, control, control_data, question_transport as qt
from g6.harness.workflow.typed_writer import WriteResult
from tests.harness.test_control_review import TASK
from tests.harness.test_stop_ask import Respondent
from tests.harness.test_stop_ask_fu import pending_stop
from tests.harness.test_stop_ask_fu3_repair3 import attributed_sink, real_sink  # noqa: F401
from tests.harness.test_stop_ask_fu4_repair1 import ordinary, send, unspent
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401

OLD = b'{ "used": 1, "extra": [7] }\n'
INTERNAL = "stop_step_error"


@pytest.fixture(autouse=True)
def cleanup():
    yield
    qt.mount(None)


def evidence(folder):
    return {p.name: p.read_bytes() for p in folder.iterdir() if p.name.startswith(qt.SLOTS)}


def spent(folder, rows):
    return (control._load(folder).get("used", 0), loop._load(folder).get("check_repairs", 0),
            [(r.data["action"], r.data["extra_continuations"]) for r in rows if r.kind == "control_decision"])


def healthy(folder, boundary, monkeypatch):
    qt.mount(Respondent(qt.Reply("not_stated")))
    assert send(boundary, folder).status == "sent"
    qt.mount(None)
    ordinary(folder, monkeypatch)


@pytest.mark.parametrize("fault", ["cancel", "cancel-oserror", "state-write", "intent-write",
                                   "backup-delete", "marker-delete", "intent-delete", "lock",
                                   "starting-intent-write", "starting-state-write"])
def test_post_spend_failure_honours_commit_and_retries_only_bookkeeping(
        tmp_path, attributed_sink, monkeypatch, fault):
    boundary, rows = attributed_sink
    (tmp_path / qt.SLOTS).write_bytes(OLD)
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    pending_stop(tmp_path, boundary, monkeypatch)
    real_gate, real_write, real_recover = qt.owned_by, boundary.write, qt._recover_start
    post, failed, cancellations = [], [], {}

    def no_worker(worker):
        post.append(True)
        raise RuntimeError("worker unavailable")

    def gate(action, *args):
        if (not failed and isinstance(action, tuple) and isinstance(action[2], dict)
                and ((fault == "starting-intent-write" and action[:2] == ("intent", "write")
                      and action[2].get("step") == "starting")
                     or (fault == "starting-state-write" and action[:2] == ("state", "write")
                         and action[2].get("start_outcome") == "unconfirmed"
                         and control._load(tmp_path).get("used") == 1))):
            failed.append(fault)
            raise OSError("sharing violation after callback")
        if (post and not failed and isinstance(action, tuple)
                and fault == f"{action[0]}-{action[1]}"):
            failed.append(fault)
            raise OSError("sharing violation")
        return real_gate(action, *args)

    def write(kind, data, **kwargs):
        if kind == "question_dispatch_cancelled":
            if not failed and fault in ("cancel", "cancel-oserror"):
                failed.append(fault)
                if fault == "cancel-oserror":
                    raise OSError("sharing violation")
                return WriteResult("missing")
            occurrence = kwargs["occurrence_id"]
            if occurrence in cancellations:
                return WriteResult("duplicate", cancellations[occurrence])
            result = real_write(kind, data, **kwargs)
            cancellations[occurrence] = result.event_id
            return result
        return real_write(kind, data, **kwargs)

    def recover(path):
        if post and fault == "lock" and not failed:
            failed.append(fault)
            raise qt.RecoveryUnknown("busy recovery lock")
        return real_recover(path)

    monkeypatch.setattr(boundary, "write", write)
    with monkeypatch.context() as cut:
        cut.setattr(threading.Thread, "start", no_worker)
        cut.setattr(qt, "owned_by", gate)
        cut.setattr(qt, "_recover_start", recover)
        first = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    assert failed
    assert first.action == loop.CONTINUE and first.code == ""
    assert spent(tmp_path, rows) == (1, 1, [("ask", 1)])
    assert control._load(tmp_path)["status"] == "consumed"
    assert (tmp_path / qt.SLOTS).read_bytes() == OLD
    assert not respondent.calls and not [r for r in rows if r.kind == "question_received"]
    ordinary(tmp_path, monkeypatch)
    for _ in range(2):
        assert loop.advance(tmp_path, TASK, "HEAD", tmp_path).code == ""
        assert spent(tmp_path, rows) == (1, 1, [("ask", 1)])
    assert (tmp_path / qt.SLOTS).read_bytes() == OLD
    assert not (tmp_path / (qt.SLOTS + ".intent")).exists()
    assert [r.kind for r in rows].count("question_dispatch_cancelled") == 1


def test_pre_spend_transient_is_unknown(tmp_path, attributed_sink, monkeypatch):
    boundary, rows = attributed_sink
    pending_stop(tmp_path, boundary, monkeypatch)
    qt.mount(Respondent(qt.Reply("not_stated")))
    with monkeypatch.context() as cut:
        cut.setattr(qt, "owned_by", lambda *a: (_ for _ in ()).throw(OSError("busy")))
        first = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    assert first.code == control.RECOVERY_UNKNOWN
    unspent(tmp_path, rows)
    assert control._load(tmp_path).get("recovery_failures", 0) == 0  # LEAD NOTE (w2b fu5 Q5): T15, non-sticky


@pytest.mark.parametrize("error", [RuntimeError, ValueError, OSError])
@pytest.mark.parametrize("times", [1, 4])
def test_unrelated_advance_errors_are_ephemeral(tmp_path, attributed_sink, monkeypatch, error, times):
    boundary, rows = attributed_sink
    healthy(tmp_path, boundary, monkeypatch)
    control._save(tmp_path, {"used": 0, "status": "consumed", "pending": False})
    before, state = evidence(tmp_path), (tmp_path / control.STATE).read_bytes()

    def broken(*args):
        raise error("unrelated review failure")

    with monkeypatch.context() as cut:
        cut.setattr(loop, "_advance", broken)
        for _ in range(times):
            reply = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
            assert reply.action == loop.STOP and reply.code == INTERNAL
            assert "archive" not in reply.note.lower()
    assert evidence(tmp_path) == before and (tmp_path / control.STATE).read_bytes() == state
    assert not control._load(tmp_path).get("recovery_failures")
    unspent(tmp_path, rows)
    assert loop.advance(tmp_path, TASK, "HEAD", tmp_path).code == ""


def test_definitive_admission_refusal_remains_sticky(tmp_path, attributed_sink, monkeypatch):
    ordinary(tmp_path, monkeypatch)
    target = tmp_path / (qt.SLOTS + ".intent")
    target.write_bytes(b"null")
    for _ in range(2):
        assert loop.advance(tmp_path, TASK, "HEAD", tmp_path).code == control.RECOVERY_REFUSED
        assert target.read_bytes() == b"null"
    unspent(tmp_path, attributed_sink[1])


@pytest.mark.parametrize("times", [1, 5])
@pytest.mark.parametrize("read_once", [False, True])
def test_unreadable_stop_state_preserves_spent_bytes(tmp_path, attributed_sink, monkeypatch, times, read_once):
    ordinary(tmp_path, monkeypatch)
    target = tmp_path / control.STATE
    original = b'{ "used": 1, "status": "consumed", "pending": false }\n'
    target.write_bytes(original)
    real = Path.read_bytes
    denied_reads = []

    def denied(path):
        if path == target and (not read_once or not denied_reads):
            denied_reads.append(path)
            raise PermissionError(13, "sharing violation")
        return real(path)

    with monkeypatch.context() as cut:
        cut.setattr(Path, "read_bytes", denied)
        for _ in range(times):
            denied_reads.clear()
            first = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
            assert first.action == loop.STOP and first.code == control.RECOVERY_UNKNOWN
            assert "archive" not in first.note.lower()
            assert real(target) == original
        retry = json.loads(real(tmp_path / control.READ_RETRY))
        assert retry["recovery_failures"] == min(times, control.MAX_RECOVERY_FAILURES)
    assert loop.advance(tmp_path, TASK, "HEAD", tmp_path).code == ""
    assert target.read_bytes() == original
    assert not (tmp_path / control.READ_RETRY).exists()
    assert loop._load(tmp_path).get("check_repairs", 0) == 0
    assert not attributed_sink[1]


@pytest.mark.parametrize("data", [b"{", b"null", b"[]", b" " * (qt.MAX_EVIDENCE_BYTES + 1),
                                  b'{"used":true}', b'{"pending":"yes"}', b'{"status":[]}',
                                  b'{"x":' + b"[" * 64 + b"0" + b"]" * 64 + b"}"])
def test_corrupt_stop_state_requires_operator(tmp_path, monkeypatch, data):
    ordinary(tmp_path, monkeypatch)
    target = tmp_path / control.STATE
    target.write_bytes(data)
    reply = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    assert reply.action == loop.STOP and reply.code == control.RECOVERY_REFUSED
    assert "archive the session" in reply.note.lower()
    assert target.read_bytes() == data


class Cancelled(BaseException):
    pass


@pytest.mark.parametrize("error", [KeyboardInterrupt, Cancelled])
@pytest.mark.parametrize("gate", ["load", "inventory", "recovery", "advance"])
def test_stop_signal_propagates_without_changes(tmp_path, attributed_sink, monkeypatch, error, gate):
    boundary, rows = attributed_sink
    healthy(tmp_path, boundary, monkeypatch)
    control._save(tmp_path, {"used": 0, "pending": False, "status": "consumed"})
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir() if p.is_file()}

    def boom(*args, **kwargs):
        raise error()

    with monkeypatch.context() as cut:
        if gate == "load":
            cut.setattr(control, "_load", boom)
        elif gate == "inventory":
            cut.setattr(qt, "owned_by", boom)
        elif gate == "recovery":
            cut.setattr(control, "_question_recovery_refused", boom)
        else:
            cut.setattr(loop, "_advance", boom)
        with pytest.raises(error):
            loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    after = {p.name: p.read_bytes() for p in tmp_path.iterdir() if p.is_file()}
    assert after == before
    assert loop.advance(tmp_path, TASK, "HEAD", tmp_path).code == ""
    unspent(tmp_path, rows)


@pytest.mark.parametrize("error", [KeyboardInterrupt, Cancelled])
@pytest.mark.parametrize("gate", ["loop-save", "stop-save", "decision", "ack", "worker"])
def test_stop_signal_at_commit_boundary_keeps_counters_and_decision_together(
        tmp_path, attributed_sink, monkeypatch, error, gate):
    boundary, rows = attributed_sink
    (tmp_path / qt.SLOTS).write_bytes(OLD)
    qt.mount(Respondent(qt.Reply("not_stated")))
    pending_stop(tmp_path, boundary, monkeypatch)
    real_loop_save, real_stop_save, real_decision = loop._save, control._save, control_data.write_decision
    injected = []

    def boom():
        if not injected:
            injected.append(True)
            raise error()

    def loop_save(folder, state, **kwargs):
        real_loop_save(folder, state, **kwargs)
        if gate == "loop-save":
            boom()

    def stop_save(folder, state, **kwargs):
        result = real_stop_save(folder, state, **kwargs)
        if state.get("used") == 1:
            if gate == "stop-save" or (gate == "ack" and state.get("decision_event")):
                boom()
        return result

    def decision(*args, **kwargs):
        if gate == "decision":
            boom()
        return real_decision(*args, **kwargs)

    with monkeypatch.context() as cut:
        cut.setattr(loop, "_save", loop_save)
        cut.setattr(control, "_save", stop_save)
        cut.setattr(control_data, "write_decision", decision)
        if gate == "worker":
            cut.setattr(threading.Thread, "start", lambda worker: boom())
        with pytest.raises(error):
            loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    assert injected
    used, repairs, decisions = spent(tmp_path, rows)
    continued = [d for d in decisions if d[1] == 1]
    assert used == repairs == len(continued)
    assert used in (0, 1)
    json.loads((tmp_path / control.STATE).read_bytes())
    assert not list(tmp_path.glob("*.tmp"))
    assert not list(tmp_path.glob("*.new"))
    assert (tmp_path / qt.SLOTS).read_bytes() == OLD
    ordinary(tmp_path, monkeypatch)
    assert loop.advance(tmp_path, TASK, "HEAD", tmp_path).code == ""


@pytest.mark.parametrize("error", [KeyboardInterrupt, Cancelled])
def test_signal_after_real_decision_publication_preserves_commit(tmp_path, real_sink, monkeypatch, error):
    boundary, events = real_sink
    (tmp_path / qt.SLOTS).write_bytes(OLD)
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    pending_stop(tmp_path, boundary, monkeypatch)
    real = control_data.write_decision

    def interrupted(*args, **kwargs):
        result = real(*args, **kwargs)
        assert result.event_id
        raise error()

    with monkeypatch.context() as cut:
        cut.setattr(control_data, "write_decision", interrupted)
        with pytest.raises(error):
            loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    rows = events()
    assert spent(tmp_path, rows) == (1, 1, [("ask", 1)])
    assert control._load(tmp_path)["decision_event"]
    assert not respondent.calls
    assert (tmp_path / qt.SLOTS).read_bytes() == OLD
    assert not list(tmp_path.glob("*.tmp"))
    ordinary(tmp_path, monkeypatch)
    assert loop.advance(tmp_path, TASK, "HEAD", tmp_path).code == ""
    assert spent(tmp_path, events()) == (1, 1, [("ask", 1)])


@pytest.mark.parametrize("error", [KeyboardInterrupt, Cancelled])
@pytest.mark.parametrize("gate", ["fsync", "replace-before", "replace-after"])
def test_stop_state_publication_is_atomic_on_stop_signal(tmp_path, monkeypatch, error, gate):
    control._save(tmp_path, {"used": 1, "status": "consumed"})
    real_replace = os.replace

    def replace(source, target):
        if gate == "replace-before":
            raise error()
        real_replace(source, target)
        if gate == "replace-after":
            raise error()

    with monkeypatch.context() as cut:
        cut.setattr(os, "replace", replace)
        if gate == "fsync":
            cut.setattr(os, "fsync", lambda fd: (_ for _ in ()).throw(error()))
        with pytest.raises(error):
            control._save(tmp_path, {"used": 1, "status": "reconciled"})
    assert control._load(tmp_path)["used"] == 1
    assert not list(tmp_path.glob("*.tmp"))
