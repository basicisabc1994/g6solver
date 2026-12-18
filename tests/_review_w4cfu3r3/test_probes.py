"""Review 3 of w4c-fu3: probes. Production is imported only from the runner's git archive of REV.

Real ProjectRecords, typed writer, session files and lifecycle. Injections: the refused record append (as in the
repair's own tests) and, to model a process cut, a BaseException raised right after the restore intent's O_EXCL
creation (the file exists, nothing was written or synced yet, no session byte moved). One test re-plants an intent
built from the session's own earlier exact bytes (a stale journal, e.g. a file restored by a sync or backup tool).
"""
import base64
import hashlib
import json
import os
from pathlib import Path

import pytest

from g6.harness.workflow import lifecycle, policy
from g6.harness.workflow.record import EventRefused, ProjectRecord
from g6.harness.workflow.session_store import load_accounting, load_session, session_path
from g6.harness.workflow.typed_writer import append_typed
from tests.workflow.kit import OTHER_TASK, PROJECT, TASK, started

SESSION, OCCURRENCE = "d" * 64, "f" * 64
APPROVAL = dict(gate_event="b" * 64, candidate_sha256="c" * 64, actor="person", result="approved",
                generation=0, approval_sha256="a" * 64)
INTENT = ".restore-intent"


class Crash(BaseException):
    """A process cut: no ordinary rollback runs."""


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


def files(record):
    index = session_path(record, SESSION)
    return index, index.with_name(SESSION + policy.SESSION_ACCOUNTING)


def snapshot(record):
    return tuple(path.read_bytes() if path.exists() else None for path in files(record))


def pending(record):
    index, _ = files(record)
    return sorted(p.name for p in index.parent.iterdir() if ".withdraw-" in p.name or INTENT in p.name)


def crash_after_intent_creation(record, run, monkeypatch):
    """Cut the process right after os.open(O_EXCL) created the intent: an empty marker, the pair untouched."""
    index, _ = files(record)
    marker = index.with_name(index.name + INTENT)
    real_open = os.open
    reserved, cut = [], []

    def opened(path, flags, *args, **kwargs):
        descriptor = real_open(path, flags, *args, **kwargs)
        if Path(path) == marker and not cut:
            cut.append(True)
            os.close(descriptor)
            raise Crash
        return descriptor

    def refuse(candidate):
        reserved.append(snapshot(record))
        raise EventRefused("a clean refusal before any record write")

    with monkeypatch.context() as patch:
        patch.setattr(record, "append", refuse)
        patch.setattr(os, "open", opened)
        try:
            approval(record, run)
        except Crash:
            pass
    return reserved, cut


def test_process_cut_inside_intent_creation_recovers_a_whole_pair(record, monkeypatch):
    """Claim 3 / focus (a): the next open reaches a whole journalled pair. Nothing moved before the cut."""
    run = started(record)
    assert hook(record, run).status == "written"
    before = snapshot(record)
    reserved, cut = crash_after_intent_creation(record, run, monkeypatch)
    if cut:
        assert snapshot(record) == reserved[0], "no session byte moved before the cut"
    load_session(record, SESSION, TASK)  # 6790e3cd: RecordUnreadable on every later open
    load_accounting(record, SESSION)
    assert snapshot(record) in (before, *reserved)
    assert pending(record) == []
    result = hook(record, run)
    assert result.status == "written", result


@pytest.mark.parametrize("damage", ["cut_at_creation", "truncated_after_aside_move"])
def test_damaged_intent_in_one_session_does_not_block_deleting_an_unrelated_task(record, monkeypatch, damage):
    """Claims 3-4 / focus (e): one session's unknown restore must not fail every other task's deletion."""
    run = started(record)
    assert hook(record, run).status == "written"
    if damage == "cut_at_creation":
        crash_after_intent_creation(record, run, monkeypatch)
    else:
        index, _ = files(record)
        marker = index.with_name(index.name + INTENT)
        real_replace = os.replace
        cut = []

        def replaced(source, destination, *args, **kwargs):
            result = real_replace(source, destination, *args, **kwargs)
            if Path(source) == index and not cut:
                cut.append(True)
                raise Crash
            return result

        def refuse(candidate):
            raise EventRefused("a clean refusal before any record write")

        with monkeypatch.context() as patch:
            patch.setattr(record, "append", refuse)
            patch.setattr(os, "replace", replaced)
            try:
                approval(record, run)
            except Crash:
                pass
        if marker.exists():
            data = marker.read_bytes()
            marker.write_bytes(data[: len(data) // 2])  # disk damage to the journal
    other_run = started(record, "session-b", task=OTHER_TASK)
    assert other_run
    # Session SESSION never names OTHER_TASK: its state cannot be a reason to refuse this deletion.
    result = lifecycle.delete(PROJECT, scope="task", ident=OTHER_TASK, by="P")
    again = lifecycle.delete(PROJECT, scope="task", ident=OTHER_TASK, by="P") if result["status"] != "deleted" else None
    assert result["status"] == "deleted", (result, again)


def _pack(data):
    return {"bytes": None if data is None else base64.b64encode(data).decode("ascii"),
            "sha256": None if data is None else hashlib.sha256(data).hexdigest()}


def test_stale_intent_from_an_earlier_restore_never_rolls_back_a_session_that_moved_on(record, monkeypatch):
    """Claim 3 / focus (d): a stale journal (its reserved pair is not on disk, no aside exists) gives unknown,
    never a rewind to its prior pair, which would leave the session session_invalid for good."""
    run = started(record)
    assert hook(record, run).status == "written"
    prior = snapshot(record)
    reserved = []

    def refuse(candidate):
        reserved.append(snapshot(record))
        raise EventRefused("a clean refusal before any record write")

    with monkeypatch.context() as patch:
        patch.setattr(record, "append", refuse)
        approval(record, run)
    assert snapshot(record) == prior and pending(record) == []
    assert hook(record, run).status == "written"
    assert hook(record, run).status == "written"
    current = snapshot(record)
    index, _ = files(record)
    aside = index.name + ".withdraw-" + "e" * 32 + policy.PART
    body = dict(schema="workflow_session_restore_v1", task=TASK, session=SESSION,
                prior=[_pack(d) for d in prior], reserved=[_pack(d) for d in reserved[0]],
                asides=[aside, aside + ".index" + policy.PART, aside + ".usage" + policy.PART])
    marker = index.with_name(index.name + INTENT)
    marker.write_bytes((json.dumps(body, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8"))
    try:
        load_session(record, SESSION, TASK)
    except Exception:  # noqa: BLE001 - unknown is an acceptable outcome; a rewind is not
        pass
    rewound = snapshot(record) != current
    result = hook(record, run)
    assert not rewound, ("a stale journal rewound the session's pair; the next write:", result)
    assert result.status == "written" or result.missing == ("record_unreadable",), result


@pytest.mark.skipif(os.name != "nt", reason="a reader handle blocks removal only on Windows")
def test_partial_project_deletion_is_not_undone_from_the_journal(record, monkeypatch):
    """Claim 4 / focus (e): project deletion removes the accounting, then a held aside stops it (incomplete).
    A later session open must not re-create the deleted session pair from the journal's prior bytes."""
    run = started(record)
    assert hook(record, run).status == "written"
    index, accounting = files(record)
    real_replace = os.replace
    cut = []

    def replaced(source, destination, *args, **kwargs):
        result = real_replace(source, destination, *args, **kwargs)
        if Path(source) == index and not cut:
            cut.append(True)
            raise Crash
        return result

    def refuse(candidate):
        raise EventRefused("a clean refusal before any record write")

    with monkeypatch.context() as patch:
        patch.setattr(record, "append", refuse)
        patch.setattr(os, "replace", replaced)
        try:
            approval(record, run)
        except Crash:
            pass
    asides = [index.with_name(n) for n in pending(record) if ".withdraw-" in n]
    handles = [path.open("rb") for path in asides]
    try:
        result = lifecycle.delete(PROJECT, scope="project", by="P")
        removed_pair = snapshot(record)
    finally:
        for handle in handles:
            handle.close()
    if cut and result["status"] != "deleted":
        assert removed_pair == (None, None), (result, removed_pair)
        try:
            load_session(record, SESSION, TASK)
        except Exception:  # noqa: BLE001 - unknown is acceptable; re-creating deleted bytes is not
            pass
        assert snapshot(record) == (None, None), ("deleted session bytes came back from the journal", result)