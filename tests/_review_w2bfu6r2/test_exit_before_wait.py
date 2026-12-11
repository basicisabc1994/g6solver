"""Review 2 of w2b fu6, look-hard (a): a real process exit between the started intent and its started state.

_dispatch publishes the intent at step "started" (qt _write_start) and only then the .state start_outcome
"started" (qt _mark_slots), and only then lets the worker send. A process that exits between those two writes has
sent nothing, yet leaves a started intent that start replay must settle from a receipt ledger. On a boundary with no
readable ledger replay raises OwedWriteFailed, and repair 2's status fallback (_slots) only accepts a state whose
start_outcome is already "started", so the one reserved slot reads as the cap (3). The child process really exits
(os._exit) at the Path.replace that would publish that state; nothing is cleaned up in-process.
"""
import json
import subprocess
import sys

from g6.harness import question_transport as qt

CHILD = r'''
import hashlib, os, sys
from pathlib import Path
from types import SimpleNamespace
from g6.harness import question_transport as qt, session_frame
from g6.harness.workflow.typed_writer import WriteResult

folder, rows = Path(sys.argv[1]), []


class Boundary:  # the observer boundary of tests/harness attributed_sink: no readable event ledger
    session_id, task, run, phase, invocation_id = "b" * 64, "c" * 64, "c" * 64, "repair", None
    record = SimpleNamespace(project="b" * 64)

    def write(self, kind, data, **kwargs):
        rows.append(kind)
        return WriteResult("written", hashlib.sha256(str(len(rows)).encode()).hexdigest())


class Never:
    def ask(self, question, binding):
        os._exit(9)  # the worker must not send before the started state


session_frame.write = lambda boundary, kind, data, **kwargs: boundary.write(kind, data, **kwargs)
original = Path.replace


def replace(path, target):
    if Path(target).name == qt.SLOTS + ".state" and b'"start_outcome": "started"' in path.read_bytes():
        os._exit(17)  # the process dies before this publication
    return original(path, target)


Path.replace = replace
qt.mount(Never())
qt.dispatch(Boundary(), folder, "inert", candidate_event="a" * 64, pre_checkpoint_sha256="a" * 64)
os._exit(0)
'''


def test_exit_before_started_state_keeps_spent_count(tmp_path):
    child = subprocess.run([sys.executable, "-B", "-c", CHILD, str(tmp_path)],
                           capture_output=True, text=True, timeout=120)
    assert child.returncode == 17, child.stdout + child.stderr
    assert json.loads((tmp_path / (qt.SLOTS + ".intent")).read_bytes())["step"] == "started"
    counts = [qt.used(tmp_path) for _ in range(3)]
    assert counts == [1, 1, 1], f"one reserved, never-sent slot reads as {counts} after a process exit"
