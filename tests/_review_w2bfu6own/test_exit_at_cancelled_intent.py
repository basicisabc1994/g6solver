"""Owner-round review of w2b fu6: R3-F1 at the NEXT exit point, while publishing the "cancelled" intent.

The fix (3c977158) lets status observe the restored primary only when the intent says "restored" AND the state
says start_outcome "restored" (qt:566-570). Start replay writes the cancellation row, then marks the state
"cancelled" (qt:872-874), then publishes the "cancelled" intent (qt:875). A process that dies while publishing that
intent leaves intent "restored" + state "cancelled". Nothing was sent (no worker ever started). Every later status
read replays the start, must rewrite the (idempotent) cancellation row, and with no readable ledger that write fails:
_slots then falls through both fallback branches and returns {"used": MAX_QUESTIONS} (qt:591).

Test 1 is review 3's own harness (observer boundary, no readable ledger in the reader) with only the exit point and a
worker that cannot start changed. Test 2 is the fix's own harness (real ledger, transient chain read fault).
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from g6.harness import question_transport as qt
from tests.harness.test_stop_ask import Respondent
from tests.harness.test_stop_ask_fu3_repair3 import real_sink  # noqa: F401

OBSERVER_CHILD = r'''
import hashlib, os, sys, threading
from pathlib import Path
from types import SimpleNamespace
from g6.harness import question_transport as qt, session_frame
from g6.harness.workflow.typed_writer import WriteResult

folder, step, rows = Path(sys.argv[1]), sys.argv[2], []


class Boundary:  # observer boundary as in tests/harness attributed_sink: no readable event ledger
    session_id, task, run, phase, invocation_id = "b" * 64, "c" * 64, "c" * 64, "repair", None
    record = SimpleNamespace(project="b" * 64)

    def write(self, kind, data, **kwargs):
        rows.append(kind)
        return WriteResult("written", hashlib.sha256(str(len(rows)).encode()).hexdigest())


class Never:
    def ask(self, question, binding):
        (folder / "sent").touch()
        os._exit(9)


def no_worker(thread):
    raise RuntimeError("no worker capacity")


session_frame.write = lambda boundary, kind, data, **kwargs: boundary.write(kind, data, **kwargs)
original = Path.replace


def replace(path, target):
    if Path(target).name == qt.SLOTS + ".intent" and ('"step": "%s"' % step).encode() in path.read_bytes():
        # "cancelled": the cancellation was already recorded in this process; "restored" is a control.
        assert (step == "cancelled") == ("question_dispatch_cancelled" in rows)
        os._exit(17)  # the process dies while publishing this intent step
    return original(path, target)


Path.replace = replace
threading.Thread.start = no_worker
qt.mount(Never())
qt.dispatch(Boundary(), folder, "inert", candidate_event="a" * 64, pre_checkpoint_sha256="a" * 64)
os._exit(0)
'''


REAL_CHILD = r'''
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
os._exit(0)
'''


def _sidecar(folder, suffix):
    return json.loads((folder / (qt.SLOTS + suffix)).read_bytes())


@pytest.mark.parametrize("step", ["restored", "cancelled"])
def test_observer_exit_at_cancelled_intent_never_reads_as_cap(tmp_path, step):
    child = subprocess.run([sys.executable, "-B", "-c", OBSERVER_CHILD, str(tmp_path), step],
                           capture_output=True, text=True, timeout=120)
    assert child.returncode == 17, child.stdout + child.stderr
    assert _sidecar(tmp_path, ".intent")["step"] == ("restored" if step == "cancelled" else "starting")
    assert _sidecar(tmp_path, ".state")["start_outcome"] == ("cancelled" if step == "cancelled" else "restored")
    counts = [qt.used(tmp_path) for _ in range(3)]
    assert not (tmp_path / "sent").exists()
    assert max(counts) <= 1, f"an exit while publishing the cancelled intent (nothing sent) reads as {counts}"


def test_real_ledger_exit_at_cancelled_intent_never_reads_as_cap(tmp_path, real_sink, monkeypatch):
    boundary, events = real_sink
    child = subprocess.run(
        [sys.executable, "-B", "-c", REAL_CHILD, str(tmp_path), boundary.record.project,
         boundary.task, boundary.run, boundary.session_id], capture_output=True, text=True, timeout=120)
    assert child.returncode == 17, child.stdout + child.stderr
    assert len([e for e in events() if e.kind == "question_dispatch_cancelled"]) == 1
    assert _sidecar(tmp_path, ".intent")["step"] == "restored"
    assert _sidecar(tmp_path, ".state")["start_outcome"] == "cancelled"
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
        counts = [qt.used(tmp_path) for _ in range(3)]
        # Safety half: dispatch must stay refused while the replay cannot finish.
        with pytest.raises(qt.RecoveryUnknown):
            qt.dispatch(boundary, tmp_path, "inert", candidate_event="a" * 64, pre_checkpoint_sha256="a" * 64)
    assert faults and respondent.calls == [] and not (tmp_path / "sent").exists()
    assert max(counts) <= 1, f"an exit while publishing the cancelled intent (nothing sent) reads as {counts}"
