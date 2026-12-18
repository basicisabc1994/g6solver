"""Review 2 of w4c-fu4: probes. Production is imported only from the runner's git archive of REV.

Real ProjectRecords, typed writer and session state. Injections: Windows file handles on the session/run locator
hints that repair 2 writes before every positioned append (a real sharing violation, no patch), and, to model a
process cut, a BaseException raised instead of the one os.replace that publishes the session state (as the repair's
own hint-window tests do).
"""
import ctypes
import os
from contextlib import contextmanager
from pathlib import Path

import pytest

from g6.core.storage import state_path
from g6.harness.workflow.record import ProjectRecord
from g6.harness.workflow.session_store import load_session, session_path
from g6.harness.workflow.typed_writer import append_typed
from tests.workflow.kit import PROJECT, TASK, started

SESSION = "d" * 64
OCCURRENCE = "f" * 64

pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows sharing violations")


class Cut(BaseException):
    """A process cut: no ordinary rollback runs."""


@pytest.fixture
def record(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    return ProjectRecord(PROJECT)


def hook(record, run):
    return append_typed(record, TASK, run, "hook_observed", session_id=SESSION, phase="unknown",
                        data=dict(event="prompt", input_schema="valid"))


def decision(record, run, kind):
    data = dict(gate_event="b" * 64, candidate_sha256="c" * 64, actor="person", result=kind, generation=0)
    if kind == "approved":
        data["approval_sha256"] = "a" * 64
    return append_typed(record, TASK, run, "candidate_approval", session_id=SESSION, phase="unknown",
                        occurrence_id=OCCURRENCE, data=data)


def hints():
    folder = state_path("improvement", "record_approvals")
    return sorted(folder.glob("*.json")) if folder.is_dir() else []


@contextmanager
def exclusive(paths):
    """Open each file with share mode 0 (as a backup/indexing tool may): other opens fail with a sharing violation."""
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.restype = ctypes.c_void_p
    handles = []
    try:
        for path in paths:
            handle = kernel.CreateFileW(str(path), 0x80000000, 0, None, 3, 0x80, None)  # GENERIC_READ, no sharing
            assert handle not in (None, ctypes.c_void_p(-1).value), ctypes.get_last_error()
            handles.append(handle)
        yield
    finally:
        for handle in handles:
            kernel.CloseHandle(ctypes.c_void_p(handle))


def positions(record):
    return sorted((e.data["seq"], e.kind) for e in record.events() if e.data.get("session_id") == SESSION)


@pytest.mark.parametrize("kind", ["declined", "approved"])
def test_unreadable_hint_never_lets_the_next_writer_reuse_an_unpublished_approval_position(record, monkeypatch,
                                                                                          kind):
    """Claims 1 and 2 / focus (a)(b): an approval reaches the ledger as its run's first session event and the state
    publication is cut. Its only evidence for a writer in ANOTHER run is the locator hint. While that hint cannot be
    read (sharing violation), the next writer must not take the approval's position: written at a fresh position, or
    unknown (record_unreadable) with nothing published. Never a second event at seq 1."""
    first = started(record)
    assert hook(record, first).seq == 0
    own_run = started(record, "approval")
    path = session_path(record, SESSION)
    chain = record.run_chain(TASK, own_run).path
    real_replace = os.replace

    def replace(source, destination, *args, **kwargs):
        if Path(destination) == path and chain.exists() and b"candidate_approval" in chain.read_bytes():
            raise Cut("after append, before publish")
        return real_replace(source, destination, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", replace)
        with pytest.raises(Cut):
            decision(record, own_run, kind)
    assert [s for s, k in positions(record) if k == "candidate_approval"] == [1]
    assert load_session(record, SESSION, TASK)["next_seq"] == 1  # unpublished
    # Hold only the approval run's evidence: its session/run hint and (approved) its receipt locator. The first run's
    # own hint stays writable, so the next writer's own hint rewrite is not what fails.
    from g6.core.ledger import digest
    own = "session-" + digest(["workflow.session_run", record.project, SESSION, TASK, own_run]) + ".json"
    found = [p for p in hints() if p.name in (own, "a" * 64 + ".json")]
    assert found or not any(p.name.startswith("session-") for p in hints())
    with exclusive(found):
        following = hook(record, first)
    seqs = [s for s, _ in positions(record)]
    assert len(seqs) == len(set(seqs)), ("a position was reused while the hint was unreadable", following,
                                         positions(record), [p.name for p in found])
    assert following.status == "written" and following.seq == 2 or following.missing == ("record_unreadable",), \
        following


def test_a_reader_on_the_run_hint_does_not_fail_an_ordinary_append(record):
    """Claim 6 / focus (a)(b): repair 2 rewrites the session/run hint before EVERY ordinary append, also when it is
    already there. A reader holding that hint (e.g. another session's writer reading hints, or an indexer; ordinary
    Windows read sharing without delete) must not turn an ordinary append into a failure that strands a reserved
    position (a permanent sequence gap). The state file itself is not held."""
    run = started(record)
    assert hook(record, run).seq == 0
    found = [p for p in hints() if p.name.startswith("session-")]
    if found:
        with found[0].open("rb"):
            second = hook(record, run)
    else:  # revisions without run hints: nothing to hold
        second = hook(record, run)
    third = hook(record, run)
    assert second.status == "written" and second.seq == 1, (second, positions(record))
    assert third.status == "written" and third.seq == 2, (third, positions(record))
    assert [s for s, _ in positions(record)] == [0, 1, 2]
