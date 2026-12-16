# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Early start exits keep one reservation; completed merge cleanup remains retryable."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from g6.harness import control, question_transport as qt
from tests.harness.test_stop_ask import Respondent
from tests.harness.test_stop_ask_fu3_repair3 import attributed_sink, real_sink  # noqa: F401
from tests.harness.test_stop_ask_fu5_repair2 import run
from tests.harness.test_stop_ask_fu6_repair1 import broken_owe, read
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401


@pytest.fixture(autouse=True)
def unmount():
    yield
    qt.mount(None)


EARLY_EXIT = r'''
import hashlib, os, sys
from pathlib import Path
from types import SimpleNamespace
from g6.harness import question_transport as qt, session_frame
from g6.harness.workflow.typed_writer import WriteResult

folder = Path(sys.argv[1])

class Observer:
    session_id, task, run, phase, invocation_id = "b" * 64, "c" * 64, "c" * 64, "repair", None
    record = SimpleNamespace(project="b" * 64)

    def write(self, kind, data, **kwargs):
        return WriteResult("written", hashlib.sha256(kind.encode()).hexdigest())

class Respondent:
    def ask(self, question, binding):
        (folder / "sent").touch()
        os._exit(9)

session_frame.write = lambda boundary, kind, data, **kwargs: boundary.write(kind, data, **kwargs)
replace = Path.replace

def cut(path, target):
    if Path(target).name == qt.SLOTS + ".state" and b'"start_outcome": "started"' in path.read_bytes():
        os._exit(17)
    return replace(path, target)

Path.replace = cut
qt.mount(Respondent())
qt.dispatch(Observer(), folder, "inert", candidate_event="a" * 64, pre_checkpoint_sha256="a" * 64)
'''


def test_exit_before_started_state_observes_one_reserved_slot(tmp_path, attributed_sink):
    """R2-F1 keeps one reservation; uncertain recovery must still block a send (F2)."""
    boundary, rows = attributed_sink
    child = subprocess.run([sys.executable, "-B", "-c", EARLY_EXIT, str(tmp_path)],
                           capture_output=True, text=True, timeout=120)
    assert child.returncode == 17, child.stdout + child.stderr
    assert not (tmp_path / "sent").exists()
    intent = tmp_path / (qt.SLOTS + ".intent")
    before = intent.read_bytes()
    assert json.loads(before)["step"] == "started"
    assert read(tmp_path, ".state")["start_outcome"] == "unconfirmed"
    assert [qt.used(tmp_path) for _ in range(3)] == [1, 1, 1]
    assert intent.read_bytes() == before  # Observation cannot settle or authorize another send.
    evidence = {p: p.read_bytes() for p in tmp_path.glob(qt.SLOTS + "*") if p.is_file()}
    respondent = Respondent(qt.Reply("unavailable"))
    qt.mount(respondent)
    for _ in range(3):
        # The public checkpoint API reports unknown rather than leaking its I/O exception.
        assert qt.checkpoint(boundary, tmp_path, "b" * 64) == "question_recovery_unknown"
        with pytest.raises(qt.OwedWriteFailed):
            qt.dispatch(boundary, tmp_path, "inert", candidate_event="a" * 64, pre_checkpoint_sha256="a" * 64)
        assert respondent.calls == []
        assert rows == []
        assert not (tmp_path / "sent").exists()
        assert qt.used(tmp_path) == 1 and intent.read_bytes() == before
        assert {p: p.read_bytes() for p in tmp_path.glob(qt.SLOTS + "*") if p.is_file()} == evidence


def test_merge_backup_cleanup_fault_keeps_debt_and_retries(tmp_path, real_sink, monkeypatch):
    """Classifying completed-start cleanup as refusal makes a single fault sticky."""
    boundary, events = real_sink
    broken_owe(tmp_path, boundary, monkeypatch)
    answer = next(e.event_id for e in events() if e.kind == "question_received")
    backup = tmp_path / (qt.SLOTS + ".restore")
    intent = tmp_path / (qt.SLOTS + ".intent")
    unlink = Path.unlink
    failed = []

    def cut(path, *args, **kwargs):
        # Start cleanup still has an intent; the gate's merge publication does not.
        if path == backup and path.exists() and not intent.exists() and not failed:
            failed.append(True)
            raise OSError("one transient merge backup cleanup fault")
        return unlink(path, *args, **kwargs)

    with monkeypatch.context() as fault:
        fault.setattr(Path, "unlink", cut)
        assert run(tmp_path).code == control.RECOVERY_UNKNOWN
    assert failed and backup.exists()
    assert read(tmp_path, ".state")["owed_answer"]["answer_event"] == answer
    assert read(tmp_path)["pending"]["answer_event"] == answer
    assert run(tmp_path).code == ""
    assert not backup.exists() and not read(tmp_path, ".state").get("owed_answer")
    for _ in range(control.MAX_RECOVERY_FAILURES + 1):
        assert run(tmp_path).code == ""
    assert qt.used(tmp_path) == 1
    assert qt.checkpoint(boundary, tmp_path, "b" * 64) == "changed"
    assert qt.checkpoint(boundary, tmp_path, "c" * 64) == ""
    assert [e.data["answer_event"] for e in events() if e.kind == "answer_checkpoint"] == [answer]
