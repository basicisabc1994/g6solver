# SPDX-License-Identifier: Apache-2.0
"""Settlement uncertainty must not change ordinary workflow store behavior."""
from dataclasses import replace
import os
from pathlib import Path

import pytest

from g6.harness.workflow._store import Chain, RecordUnreadable
from g6.harness.workflow.record import EventRefused, ProjectRecord, workflow_source
from g6.harness.workflow.typed_writer import append_typed
from tests.workflow.kit import OTHER_PROJECT, PROJECT, TASK, started


@pytest.fixture
def record(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    return ProjectRecord(PROJECT)


@pytest.mark.parametrize("head", [False, True])
def test_ordinary_missing_parent_is_empty(tmp_path, head):
    path = tmp_path / "unstarted" / "entries.jsonl"
    assert Chain(path, head=head).entries() == []
    assert not path.parent.exists()


@pytest.mark.parametrize("damage", ["missing", "unlistable"])
def test_settlement_destination_is_unknown(record, monkeypatch, damage):
    if damage == "unlistable":
        started(record)
        iterdir = Path.iterdir

        def unreadable(path):
            if path == record.root / "tasks":
                raise PermissionError("injected destination listing failure")
            return iterdir(path)

        monkeypatch.setattr(Path, "iterdir", unreadable)
    with pytest.raises(RecordUnreadable):
        record.approval_events("a" * 64, task=TASK)
    # A refused scan must release its strict read scope as well as its locks.
    assert Chain(record.root / "unstarted" / "run.jsonl").entries() == []


@pytest.mark.parametrize("error", [PermissionError, OSError, FileNotFoundError])
def test_settlement_ledger_metadata_error_is_unknown(record, monkeypatch, error):
    run = started(record)
    path = record.run_chain(TASK, run).path
    lstat = os.lstat

    def unreadable(file, *args, **kwargs):
        if Path(file) == path:
            raise error("injected ledger metadata failure")
        return lstat(file, *args, **kwargs)

    monkeypatch.setattr(os, "lstat", unreadable)
    with pytest.raises(RecordUnreadable):
        record.approval_events("a" * 64, task=TASK)


def approval(record, run, *, receipt=True):
    data = dict(gate_event="b" * 64, candidate_sha256="c" * 64,
                actor="person", result="approved", generation=0)
    if receipt:
        data["approval_sha256"] = "a" * 64
    return append_typed(record, TASK, run, "candidate_approval", session_id="d" * 64,
                        phase="unknown", data=data)


@pytest.mark.parametrize("other_project", [False, True])
def test_second_receipt_approval_is_refused(record, other_project):
    # LEAD NOTE 2026-12-09 (w4c fu2 r2, ruling 3: one approval per (project, receipt))
    run = started(record)
    assert approval(record, run).status == "written"
    first = record.events()[-1]
    target = ProjectRecord(OTHER_PROJECT) if other_project else record
    target_run = started(target, "second")
    second = replace(first, project=target.project, run=target_run, event_id="e" * 64,
                     sources=(workflow_source(target.project),))
    if other_project:
        assert target.append(second)
        target_run = started(target, "third")
        second = replace(second, run=target_run, event_id="f" * 64)
    before = target.run_chain(TASK, target_run).path.read_bytes()
    with pytest.raises(EventRefused) as refused:
        target.append(second)
    assert refused.value.code == "G6_E_WORKFLOW_APPROVAL_EXISTS"
    assert target.run_chain(TASK, target_run).path.read_bytes() == before
    retry = approval(target, target_run)
    assert retry.status == "missing"
    assert retry.missing == ("G6_E_WORKFLOW_APPROVAL_EXISTS",)
    assert target.run_chain(TASK, target_run).path.read_bytes() == before


@pytest.mark.parametrize("receipt", [False, True])
def test_candidate_approval_is_written(record, receipt):
    run = started(record)
    result = approval(record, run, receipt=receipt)
    assert result.status == "written", result
    assert record.events()[-1].event_id == result.event_id
    assert Chain(record.root / "unstarted" / "run.jsonl").entries() == []
