"""Review 4 of w2b fu3: a transient sidecar read failure on an ORDINARY Stop of a HEALTHY session.

No start is being recovered and no ask is pending: the session once sent a question, so the only
recovery sidecar is the completed ``.state``. Another process (indexer, antivirus, backup) holds that
file open without sharing for one Stop. control._question_recovery_refused turns the OSError into
question_recovery_refused and persists it (control.py, the ``except (OSError, ValueError)`` branch);
every later Stop then finds ``.state`` "present" and stays refused, though owned_by admits the set and
there is nothing to reconcile. Same-process helpers; a real Windows sharing violation, no model or network.
"""
import sys

import pytest

from g6.harness import completion_loop as loop, control, question_transport as qt
from tests._review_w2bfu3r4.conftest import REFUSED, evidence, send
from tests.harness.test_control_review import TASK
from tests.harness.test_stop_ask import Respondent
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="uses a real Windows sharing violation")


class Exclusive:
    """Hold ``path`` open with share mode 0, as another process would: reads fail with a sharing violation."""

    def __init__(self, path):
        import ctypes
        from ctypes import wintypes

        self.k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self.k32.CreateFileW.restype = wintypes.HANDLE
        self.k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                         wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
        self.k32.CloseHandle.argtypes = [wintypes.HANDLE]
        self.handle = self.k32.CreateFileW(str(path), 0x80000000, 0, None, 3, 0x80, None)
        assert self.handle not in (None, wintypes.HANDLE(-1).value), ctypes.get_last_error()

    def close(self):
        self.k32.CloseHandle(self.handle)


@pytest.fixture
def attributed(sink):  # noqa: F811
    boundary, rows = sink
    boundary.record = type("Record", (), {"project": "b" * 64})()
    boundary.run = "c" * 64
    boundary.phase = "repair"
    boundary.invocation_id = None
    return boundary, rows


def healthy(folder, boundary, monkeypatch):
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    assert send(boundary, folder).status == "sent" and len(respondent.calls) == 1
    qt.mount(None)
    monkeypatch.setattr(loop, "settle", lambda: None)
    monkeypatch.setattr(loop, "_advance", lambda *args: loop.Step(loop.STOP, "report"))
    names = sorted(name for name in evidence(folder) if name != qt.SLOTS)
    assert names == [qt.SLOTS + ".state"], names          # completed: no intent, marker or backup
    qt.owned_by("inventory", folder / qt.SLOTS, None)      # admitted
    return respondent


def test_transient_state_read_on_ordinary_stop_does_not_refuse_forever(tmp_path, attributed, monkeypatch):
    boundary, rows = attributed
    healthy(tmp_path, boundary, monkeypatch)
    before, count = evidence(tmp_path), len(rows)
    assert loop.advance(tmp_path, TASK, "HEAD", tmp_path).code != REFUSED   # ordinary Stop, no fault

    lock = Exclusive(tmp_path / (qt.SLOTS + ".state"))
    try:
        first = loop.advance(tmp_path, TASK, "HEAD", tmp_path)          # one Stop meets the sharing violation
    finally:
        lock.close()

    # The other process has gone. The evidence is byte-identical and admitted; nothing awaits recovery.
    assert evidence(tmp_path) == before and len(rows) == count
    qt.owned_by("inventory", tmp_path / qt.SLOTS, None)
    assert qt.used(tmp_path) == 1
    later = [loop.advance(tmp_path, TASK, "HEAD", tmp_path) for _ in range(3)]
    assert [step.code for step in later] == [""] * 3, (
        f"one transient read made a healthy session refuse every Stop: first={first.code}, "
        f"later={[step.code for step in later]}, control={control._load(tmp_path)}")


def test_control_transient_primary_read_on_ordinary_stop_is_not_refused(tmp_path, attributed, monkeypatch):
    """Contrast: the same transient failure on the PRIMARY does not refuse the Stop at all."""
    boundary, rows = attributed
    healthy(tmp_path, boundary, monkeypatch)
    before, count = evidence(tmp_path), len(rows)
    lock = Exclusive(tmp_path / qt.SLOTS)
    try:
        first = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    finally:
        lock.close()
    # LEAD NOTE (w2b fu4 r1, 2026-12-10): a transient primary read on a Stop is retryable uncertainty: the first
    # Stop gives question_recovery_unknown, spends nothing, advances the durable retry count and changes no evidence.
    held = control._load(tmp_path)
    assert held["status"] == "question_recovery_unknown" and held.get("recovery_failures", 0) == 0  # LEAD NOTE (w2b fu5 Q5): T8
    assert held.get("used", 0) == 0 and loop._load(tmp_path).get("check_repairs", 0) == 0
    assert evidence(tmp_path) == before and len(rows) == count
    second = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    # LEAD NOTE (w2b fu4 r1, 2026-12-10): was ("", ""). The NEXT Stop, with the file released, retries and succeeds.
    assert (first.code, second.code) == ("question_recovery_unknown", "")
    assert control._load(tmp_path)["recovery_failures"] == 0
    assert control._load(tmp_path).get("used", 0) == 0 and loop._load(tmp_path).get("check_repairs", 0) == 0
    assert evidence(tmp_path) == before and len(rows) == count
