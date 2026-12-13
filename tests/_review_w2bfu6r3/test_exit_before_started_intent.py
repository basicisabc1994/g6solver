"""Review 3 of w2b fu6, R2-F1 at other exit points: an exit BEFORE the started intent still reads as the cap.

Repair 3 widened the status fallback (qt:566-569) to the cut between the started intent and the started state.
Two earlier cuts in _dispatch are also before the started state and before any send: the process dies while
publishing the intent step "starting" (on disk: "published") or "started" (on disk: "starting"; the worker thread
already exists but waits on start_confirmed). The dispatch row was written to an observer sink, so start replay must
record question_dispatch_cancelled; with no readable ledger that write fails, replay raises plain RecoveryUnknown
(not OwedWriteFailed), and _slots returns {"used": MAX_QUESTIONS} (qt:580-581) on every read, although the first
replay already restored the primary to its pre-reservation bytes. Nothing was sent. The child really exits
(os._exit) at the Path.replace that would publish that intent step; nothing is cleaned up in-process.
"""
import json
import subprocess
import sys

import pytest

from g6.harness import question_transport as qt

CHILD = r'''
import hashlib, os, sys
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


session_frame.write = lambda boundary, kind, data, **kwargs: boundary.write(kind, data, **kwargs)
original = Path.replace


def replace(path, target):
    if Path(target).name == qt.SLOTS + ".intent" and ('"step": "%s"' % step).encode() in path.read_bytes():
        os._exit(17)  # the process dies before this intent step is published
    return original(path, target)


Path.replace = replace
qt.mount(Never())
qt.dispatch(Boundary(), folder, "inert", candidate_event="a" * 64, pre_checkpoint_sha256="a" * 64)
os._exit(0)
'''


@pytest.mark.parametrize("step", ["starting", "started"])
def test_exit_before_started_intent_never_reads_as_cap(tmp_path, step):
    child = subprocess.run([sys.executable, "-B", "-c", CHILD, str(tmp_path), step],
                           capture_output=True, text=True, timeout=120)
    assert child.returncode == 17, child.stdout + child.stderr
    assert json.loads((tmp_path / (qt.SLOTS + ".intent")).read_bytes())["step"] != "started"
    counts = [qt.used(tmp_path) for _ in range(3)]
    assert not (tmp_path / "sent").exists()
    assert max(counts) <= 1, f"an exit before the started intent (nothing sent) reads as {counts}"
