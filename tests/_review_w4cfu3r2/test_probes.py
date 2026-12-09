"""Review 2 of w4c-fu3: probes. Production is imported only from the runner's git archive of REV.

Real ProjectRecords, typed writer, session files and Windows reader handles. The only injections are the refused
record append (as in the repair's own tests), real open() handles held by a simulated concurrent reader, and, in
one case, one injected OSError at the index restore step (as the repair's own step-fault test does).
"""
import os
from pathlib import Path

import pytest

from g6.harness.workflow import lifecycle, policy
from g6.harness.workflow.record import EventRefused, ProjectRecord
from g6.harness.workflow.session_store import load_accounting, load_session, session_path
from g6.harness.workflow.typed_writer import append_typed
from tests.workflow.kit import PROJECT, TASK, started

SESSION, OCCURRENCE = "d" * 64, "f" * 64
APPROVAL = dict(gate_event="b" * 64, candidate_sha256="c" * 64, actor="person", result="approved",
                generation=0, approval_sha256="a" * 64)
WINDOWS = pytest.mark.skipif(os.name != "nt", reason="reader handles block rename and removal only on Windows")


@pytest.fixture
def record(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    return ProjectRecord(PROJECT)


def approval(record, run):
    return append_typed(record, TASK, run, "candidate_approval", session_id=SESSION, phase="unknown",
                        occurrence_id=OCCURRENCE, data=APPROVAL)


def hook(record, run):
    return append_typed(record, TASK, run, "hook_observed", session_id=SESSION, phase="unknown",
                        data=dict(event="prompt", input_schema="valid"))


def close(record, run, count):
    return append_typed(record, TASK, run, "session_close", session_id=SESSION, phase="unknown",
                        data=dict(turn_count=0, entry_count=0, event_count=count, inventories_complete=True,
                                  meter_complete=True, end="normal"))


def files(record):
    index = session_path(record, SESSION)
    return index, index.with_name(SESSION + policy.SESSION_ACCOUNTING)


def snapshot(record):
    return tuple(path.read_bytes() if path.exists() else None for path in files(record))


def refuse_into(reserved, record):
    def refuse(candidate):
        reserved.append(snapshot(record))
        raise EventRefused("a clean refusal before any record write")
    return refuse


def is_aside(path, index, accounting, reserved):
    return (reserved and Path(path) not in (index, accounting) and Path(path).name.endswith(policy.PART)
            and Path(path).exists() and Path(path).read_bytes() == reserved[0][0])


# -- (b)/(c) a second reader inside the rollback: the restored index is read while the aside is held ---------------

@WINDOWS
def test_reader_of_restored_index_during_held_aside_rollback_leaves_no_mixed_pair(record, monkeypatch):
    """Claim F2: if ANY step fails, including a reader's sharing violation, the exact reserved pair of BOTH files
    is kept, never a mix. The repair's own case holds only the aside at cleanup. Here an ordinary session reader
    has also opened the just-restored index (it is the file every session reader opens) at that moment. The
    rollback restores the reserved accounting first, then cannot rename the aside or replace the held index, and
    re-raises from inside the except block: index = prior, accounting = reserved."""
    run = started(record)
    assert hook(record, run).status == "written"
    index, accounting = files(record)
    before, reserved, held = snapshot(record), [], []
    unlink = Path.unlink

    def hold_aside_and_index(path, *args, **kwargs):
        if not held and is_aside(path, index, accounting, reserved):
            held.append(path.open("rb"))        # a reader of the aside (the repair's own scenario)
            held.append(index.open("rb"))       # an ordinary reader of the restored index
        return unlink(path, *args, **kwargs)

    try:
        with monkeypatch.context() as patch:
            patch.setattr(record, "append", refuse_into(reserved, record))
            patch.setattr(Path, "unlink", hold_aside_and_index)
            result = approval(record, run)
    finally:
        for handle in held:
            handle.close()
    state, usage = load_session(record, SESSION, TASK), load_accounting(record, SESSION)
    after = snapshot(record)
    following = hook(record, run)
    closed = close(record, run, 3)
    assert after in (before, reserved[0]), (
        "mixed session pair", result, state["next_seq"], usage["event_count"], following, closed)


# -- (c) the rollback's own restore of accounting is blocked by a reader while the index is aside -----------------

@WINDOWS
def test_blocked_accounting_rollback_after_index_restore_fault_keeps_the_index(record, monkeypatch):
    """The index restore step fails (one injected OSError, as the repair's own step-fault case does). By then the
    accounting already holds the prior bytes and an ordinary reader has it open. The rollback's first action,
    rewriting accounting, raises from inside the except block, so the reserved index is never brought back from
    the aside: no session index at all, the reserved one hidden in an aside no scan sees."""
    run = started(record)
    assert hook(record, run).status == "written"
    index, accounting = files(record)
    before, reserved, held, fired = snapshot(record), [], [], []
    replace = os.replace

    def fault_index_restore(source, destination, *args, **kwargs):
        if (reserved and not fired and Path(destination) == index
                and Path(source).name.endswith(policy.PART) and Path(source).read_bytes() == before[0]):
            fired.append(True)
            held.append(accounting.open("rb"))   # a reader of the just-restored accounting
            raise PermissionError("injected index restore fault")
        return replace(source, destination, *args, **kwargs)

    try:
        with monkeypatch.context() as patch:
            patch.setattr(record, "append", refuse_into(reserved, record))
            patch.setattr(os, "replace", fault_index_restore)
            result = approval(record, run)
    finally:
        for handle in held:
            handle.close()
    after = snapshot(record)
    asides = sorted(p.name for p in index.parent.iterdir() if ".withdraw-" in p.name)
    following = hook(record, run)
    assert after in (before, reserved[0]), ("mixed session pair", result, after[0] is None, asides, following)
    assert following.status == "written", following


# -- (b) a stranded aside is outside every session scan, so it outlives the deletion of the task it names ----------

@WINDOWS
def test_stranded_aside_does_not_outlive_task_deletion(record, monkeypatch):
    """The repair's own held-aside case leaves the aside behind on purpose ('outside session scans'). That copy of
    the reserved index names the session and its current_task. Deleting that task reports 'deleted' and scrubs
    the session pair, but no scan ever sees the aside, so a file naming the deleted task stays for good."""
    run = started(record)
    assert hook(record, run).status == "written"
    index, accounting = files(record)
    reserved, held = [], []
    unlink = Path.unlink

    def hold_aside(path, *args, **kwargs):
        if not held and is_aside(path, index, accounting, reserved):
            held.append(path.open("rb"))
        return unlink(path, *args, **kwargs)

    try:
        with monkeypatch.context() as patch:
            patch.setattr(record, "append", refuse_into(reserved, record))
            patch.setattr(Path, "unlink", hold_aside)
            approval(record, run)
    finally:
        for handle in held:
            handle.close()
    deleted = lifecycle.delete(PROJECT, scope="task", ident=TASK, by="P")
    assert deleted["status"] == "deleted", deleted
    naming = sorted(p.name for p in index.parent.iterdir()
                    if p.is_file() and TASK.encode() in p.read_bytes())
    assert naming == [], naming
