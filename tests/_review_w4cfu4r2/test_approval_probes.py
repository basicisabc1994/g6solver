# ruff: noqa: F811
"""Review 2 of w4c-fu4: approval read probes (focus e). Production is imported only from the runner's archive of REV.

The real improvement.approve, the real surface receipt and the real recorded-versions file. Injection: a Windows
handle with share mode 0 on the recorded-versions file, opened only while approve holds the state mutex (a real
sharing violation, no patch of the read itself).
"""
import ctypes
import os
from contextlib import contextmanager

import pytest

from tests.harness import test_improvement as T
from tests.harness.test_improvement import session  # noqa: F401
from tests.workflow.test_typed_writer_units import memory_writer  # noqa: F401

pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows sharing violations")


@contextmanager
def exclusive(path):
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.restype = ctypes.c_void_p
    handle = kernel.CreateFileW(str(path), 0x80000000, 0, None, 3, 0x80, None)  # GENERIC_READ, no sharing
    assert handle not in (None, ctypes.c_void_p(-1).value), ctypes.get_last_error()
    try:
        yield
    finally:
        kernel.CloseHandle(ctypes.c_void_p(handle))


@pytest.mark.parametrize("held", [False, True])
def test_unreadable_recorded_versions_under_the_state_lock_is_unknown_not_a_recorded_refusal(session, monkeypatch,
                                                                                            held):
    """Claim 5 / focus (e): the person approved through the dialog and activated. While approve holds the state
    mutex, the file-backed recorded-versions read meets a sharing violation. That read is unknown: blocked/unknown
    with G6_E_WORKFLOW_RECORD_UNREADABLE and nothing recorded, never an 'invalid' approval event and row decided
    from an empty version list. held=False is the control (the same call approves)."""
    from g6.metaharness.api import versions_path

    s = session
    harness, made = T.enrol(s.imp)
    _, gated = T.drafted(s, harness)
    decision = gated.detail["decision_digest"]
    assert T.person_approves(s.imp, made, decision)["code"] == "G6_E_META_ACTIVATED"
    path = versions_path(harness.workspace)
    assert path.is_file()
    writing = s.imp._State.writing
    seen = []

    @contextmanager
    def writing_state(state):
        with writing(state) as ledger:
            with exclusive(path) if held else contextmanager(lambda: (yield))():
                seen.append(True)
                yield ledger

    with monkeypatch.context() as patch:
        patch.setattr(s.imp._State, "writing", writing_state)
        got = s.imp.approve(decision, frame=s.frame, harness=harness)
    assert seen
    if not held:
        assert got.status == "approved", got
        return
    rows = s.imp._of(s.imp._State().rows(), "approval")
    events = T.typed(s, "candidate_approval")
    assert (got.status, got.reason) == ("blocked", "unknown"), (got, rows, [e.data["result"] for e in events])
    assert got.detail.get("code") == "G6_E_WORKFLOW_RECORD_UNREADABLE", got
    assert not rows and not events
