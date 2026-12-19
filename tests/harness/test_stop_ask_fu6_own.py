# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Unsent cancellations block dispatch; completed marker cleanup retries with a bound."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from g6.harness import control, question_transport as qt
from tests.harness.test_stop_ask import Respondent
from tests.harness.test_stop_ask_fu3_repair3 import real_sink  # noqa: F401
from tests.harness.test_stop_ask_fu4_repair1 import ordinary
from tests.harness.test_stop_ask_fu5_repair2 import run
from tests.harness.test_stop_ask_fu6_repair1 import broken_owe, read


@pytest.fixture(autouse=True)
def unmount():
    yield
    qt.mount(None)


EARLY_EXIT = r'''
import os, sys
from pathlib import Path
from g6.harness import question_transport as qt
from g6.harness.workflow.record import ProjectRecord
from g6.harness.workflow_boundary import EventBoundary

folder, step, project, task, run, session = sys.argv[1:]
folder = Path(folder)
boundary = EventBoundary(ProjectRecord(project), task, run, session, "repair")

class Never:
    def ask(self, question, binding):
        (folder / "sent").touch()
        os._exit(9)

original = Path.replace
def replace(path, target):
    if Path(target).name == qt.SLOTS + ".intent" and ('"step": "%s"' % step).encode() in path.read_bytes():
        os._exit(17)
    return original(path, target)

Path.replace = replace
qt.mount(Never())
qt.dispatch(boundary, folder, "inert", candidate_event="a" * 64, pre_checkpoint_sha256="a" * 64)
'''


@pytest.mark.parametrize("step", ["starting", "started"])
def test_unsent_cancel_blocks_dispatch_until_ledger_returns(tmp_path, real_sink, monkeypatch, step):
    """A pending cancellation must neither inflate spend nor admit another send."""
    boundary, events = real_sink
    child = subprocess.run(
        [sys.executable, "-B", "-c", EARLY_EXIT, str(tmp_path), step, boundary.record.project,
         boundary.task, boundary.run, boundary.session_id], capture_output=True, text=True, timeout=120)
    assert child.returncode == 17, child.stdout + child.stderr
    chain = boundary.record.run_chain(boundary.task, boundary.run).path
    original = Path.read_bytes
    faults = []

    def unread(path):
        if path == chain:
            faults.append(True)
            raise OSError("event ledger temporarily unavailable")
        return original(path)

    ordinary(tmp_path, monkeypatch)
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    with monkeypatch.context() as fault:
        fault.setattr(Path, "read_bytes", unread)
        for _ in range(3):
            with pytest.raises(qt.RecoveryUnknown):
                qt.dispatch(boundary, tmp_path, "inert", candidate_event="a" * 64,
                            pre_checkpoint_sha256="a" * 64)
            assert respondent.calls == [] and not (tmp_path / "sent").exists()
            assert qt.used(tmp_path) <= 1
            assert read(tmp_path, ".intent")["step"] == "restored"
        assert run(tmp_path).code == control.RECOVERY_UNKNOWN
    assert faults
    assert run(tmp_path).code == ""
    assert qt.used(tmp_path) == 0 and respondent.calls == []
    assert not (tmp_path / (qt.SLOTS + ".intent")).exists()
    rows = events()
    sent = [e for e in rows if e.kind == "question_dispatched"]
    cancelled = [e for e in rows if e.kind == "question_dispatch_cancelled"]
    assert len(sent) == len(cancelled) == 1
    assert cancelled[0].data["dispatch_event"] == sent[0].event_id
    assert not (tmp_path / "sent").exists()


def _inside(name):
    frame = sys._getframe(2)
    while frame is not None:
        if frame.f_code.co_name == name:
            return True
        frame = frame.f_back
    return False


@pytest.mark.parametrize("persistent", [False, True])
def test_merge_marker_cleanup_retries_or_reaches_bound(tmp_path, real_sink, monkeypatch, persistent):
    """A completed primary survives cleanup faults; only repeated failures exhaust retries."""
    boundary, events = real_sink
    broken_owe(tmp_path, boundary, monkeypatch)
    answer = next(e.event_id for e in events() if e.kind == "question_received")
    marker = tmp_path / (qt.SLOTS + ".restore.state")
    backup = tmp_path / (qt.SLOTS + ".restore")
    original = Path.unlink
    faults = []

    def unlink(path, *args, **kwargs):
        if (path == marker and path.exists()
                and (faults or (_inside("_publish_slots") and _inside("merge_owed_answer")))
                and (persistent or not faults)):
            faults.append(True)
            raise OSError("marker cleanup temporarily unavailable")
        return original(path, *args, **kwargs)

    with monkeypatch.context() as fault:
        fault.setattr(Path, "unlink", unlink)
        assert run(tmp_path).code == control.RECOVERY_UNKNOWN
        assert faults and marker.exists() and not backup.exists()
        primary = (tmp_path / qt.SLOTS).read_bytes()
        assert json.loads(primary)["pending"]["answer_event"] == answer
        assert control._load(tmp_path)["recovery_failures"] == 1
        if persistent:
            for count in range(2, control.MAX_RECOVERY_FAILURES + 1):
                expected = control.RECOVERY_REFUSED if count == control.MAX_RECOVERY_FAILURES else control.RECOVERY_UNKNOWN
                assert run(tmp_path).code == expected
                assert control._load(tmp_path)["recovery_failures"] == count
                assert marker.exists() and (tmp_path / qt.SLOTS).read_bytes() == primary
            assert run(tmp_path).code == control.RECOVERY_REFUSED
    if not persistent:
        assert run(tmp_path).code == ""
        assert not marker.exists() and not backup.exists()
        assert (tmp_path / qt.SLOTS).read_bytes() == primary
        assert not read(tmp_path, ".state").get("owed_answer")
        assert control._load(tmp_path)["recovery_failures"] == 0
        assert qt.used(tmp_path) == 1


CANCELLED_EXIT = r'''
import os, sys, threading
from pathlib import Path
from g6.harness import question_transport as qt
from g6.harness.workflow.record import ProjectRecord
from g6.harness.workflow_boundary import EventBoundary

folder, project, task, run, session = sys.argv[1:]
folder = Path(folder)
boundary = EventBoundary(ProjectRecord(project), task, run, session, "repair")

class Never:
    def ask(self, question, binding):
        (folder / "sent").touch()
        os._exit(9)

def no_worker(thread):
    raise RuntimeError("no worker capacity")

original = Path.replace
def replace(path, target):
    if Path(target).name == qt.SLOTS + ".intent" and b'"step": "cancelled"' in path.read_bytes():
        os._exit(17)
    return original(path, target)

Path.replace = replace
threading.Thread.start = no_worker
qt.mount(Never())
qt.dispatch(boundary, folder, "inert", candidate_event="a" * 64, pre_checkpoint_sha256="a" * 64)
'''


def _exit_at_cancelled_intent(folder, boundary):
    child = subprocess.run(
        [sys.executable, "-B", "-c", CANCELLED_EXIT, str(folder), boundary.record.project,
         boundary.task, boundary.run, boundary.session_id], capture_output=True, text=True, timeout=120)
    assert child.returncode == 17, child.stdout + child.stderr
    assert read(folder, ".intent")["step"] == "restored"
    assert read(folder, ".state")["start_outcome"] == "cancelled"
    assert not (folder / "sent").exists()


@pytest.mark.parametrize("prior_spend", [0, 1])
def test_cancelled_intent_exit_preserves_spend_and_blocks_until_stop(
        tmp_path, real_sink, monkeypatch, prior_spend):
    """The cancelled-state cut must report the rollback without admitting another send."""
    boundary, events = real_sink
    primary = tmp_path / qt.SLOTS
    if prior_spend:
        primary.write_bytes(b'{ "used": 1 }\n')
    _exit_at_cancelled_intent(tmp_path, boundary)
    ordinary(tmp_path, monkeypatch)
    chain = boundary.record.run_chain(boundary.task, boundary.run).path
    original = Path.read_bytes
    faults = []

    def unread(path):
        if path == chain:
            faults.append(True)
            raise OSError("event ledger temporarily unavailable")
        return original(path)

    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    with monkeypatch.context() as fault:
        fault.setattr(Path, "read_bytes", unread)
        for _ in range(3):
            with pytest.raises(qt.RecoveryUnknown):
                qt.dispatch(boundary, tmp_path, "inert", candidate_event="a" * 64,
                            pre_checkpoint_sha256="a" * 64)
            assert respondent.calls == [] and not (tmp_path / "sent").exists()
            assert qt.used(tmp_path) == prior_spend
            assert read(tmp_path, ".intent")["step"] == "restored"
        assert run(tmp_path).code == control.RECOVERY_UNKNOWN
    assert faults
    assert run(tmp_path).code == ""
    assert qt.used(tmp_path) == prior_spend
    assert not (tmp_path / (qt.SLOTS + ".intent")).exists()
    assert len([e for e in events() if e.kind == "question_dispatch_cancelled"]) == 1
    assert respondent.calls == []
    assert qt.dispatch(boundary, tmp_path, "inert", candidate_event="a" * 64,
                       pre_checkpoint_sha256="a" * 64).status == "sent"
    assert len(respondent.calls) == 1
    assert qt.used(tmp_path) == prior_spend + 1


@pytest.mark.parametrize("damage", ["owner", "generation", "primary"])
def test_cancelled_state_status_fallback_requires_bound_restoration(tmp_path, real_sink, monkeypatch, damage):
    """Widening the status fallback must not accept unrelated state or changed primary bytes."""
    boundary, _ = real_sink
    primary = tmp_path / qt.SLOTS
    primary.write_text(json.dumps({"used": 1, "record_id": "a" * 64}), encoding="utf-8")
    _exit_at_cancelled_intent(tmp_path, boundary)
    if damage == "primary":
        primary.write_text(json.dumps({"used": 2, "record_id": "a" * 64}), encoding="utf-8")
    else:
        state = read(tmp_path, ".state")
        if damage == "owner":
            state["owner"]["nonce"] = "e" * 64
        else:
            state["generation"] += 1
        (tmp_path / (qt.SLOTS + ".state")).write_text(json.dumps(state), encoding="utf-8")

    def unavailable(folder):
        raise qt.RecoveryUnknown("open unavailable; inspect only the status fallback")

    # Isolate fallback admission: an ordinary invalid-inventory open can instead
    # report the primary through its separate historical status path.
    with monkeypatch.context() as fault:
        fault.setattr(qt, "_open_slots", unavailable)
        assert qt.used(tmp_path) == qt.MAX_QUESTIONS
    assert read(tmp_path, ".intent")["step"] == "restored"
    assert not (tmp_path / "sent").exists()
