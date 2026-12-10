# SPDX-License-Identifier: Apache-2.0
"""fu6 repair 1: deletion diagnostics, expiry progress and Windows inventories."""
import errno
import json
import os
from datetime import timedelta
from pathlib import Path

import pytest

from g6.harness.workflow import lifecycle, policy, typed_writer as tw
from g6.harness.workflow.record import ProjectRecord, RecordUnreadable, project_id
from tests.workflow.kit import T0, TASK, started

SESSION = "d" * 64
CODE = "G6_E_WORKFLOW_RECORD_UNREADABLE"


@pytest.fixture
def context(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    repo = tmp_path / "repo"
    repo.mkdir()
    record = ProjectRecord(project_id(repo))
    record.root.mkdir(parents=True, exist_ok=True)
    return repo, record


def session_run(record):
    run = started(record)
    assert tw.append_typed(record, TASK, run, "hook_observed", session_id=SESSION, phase="unknown",
                           data=dict(event="prompt", input_schema="valid")).seq == 0
    return run, record.root / policy.SESSIONS / (SESSION + policy.SESSION_STATE)


@pytest.mark.parametrize("failure", [PermissionError(errno.EACCES, "private sharing failure"),
                                     ValueError("private decode failure"),
                                     TypeError("private decode failure"), RecursionError(), MemoryError(),
                                     UnicodeDecodeError("utf-8", b"\xff", 0, 1, "private"),
                                     RecordUnreadable("private decode failure")],
                         ids=["oserror", "value", "type", "recursion", "memory", "unicode", "unreadable"])
def test_r1_gated_session_read_classifies_fault_and_stops(context, monkeypatch, failure):
    _, record = context
    run, state = session_run(record)
    before = state.read_bytes()
    original = Path.read_bytes
    hits = 0

    def failed(path):
        nonlocal hits
        if path == state:
            hits += 1
            raise failure
        return original(path)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "read_bytes", failed)
        result = lifecycle.delete(record.project, scope="run", ident=run, by="Ada", now=T0)
    assert hits == 2  # Initial read and the gated re-read; no later cleanup read.
    assert result["status"] == "incomplete", result
    assert result["removed"] > 0  # Scope removal precedes session cleanup.
    assert not record.run_chain(TASK, run).path.exists()
    assert state.read_bytes() == before  # Nothing more removed after the gated failure.
    if isinstance(failure, OSError):
        assert result.get("code") != CODE, result
        assert "A file may be open elsewhere" in result["why"], result
    else:
        assert result["code"] == CODE, result
        assert result["warning_card"]["code"] == CODE
        assert "cannot be read" in result["why"]
    assert "private" not in json.dumps(result)


@pytest.mark.parametrize("operation", ["export", "correct"])
def test_2a_late_expiry_fault_keeps_count_receipt_and_main_answer(context, monkeypatch, operation):
    from g6.mcp import workflow

    repo, record = context
    run = started(record, days=-400)
    run_file = record.run_chain(TASK, run).path
    watched = record.root / policy.INSPECTION
    original = os.lstat
    hits = 0

    def failed(path, *args, **kwargs):
        nonlocal hits
        if Path(path) == watched:
            hits += 1
            raise ValueError("private expiry failure " + str(watched))
        return original(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(os, "lstat", failed)
        expiry = workflow._expiry(record.project)
    assert hits > 0
    assert not run_file.exists()
    assert expiry["removed"] >= 1, expiry
    assert expiry["status"] == "expired"
    assert expiry["receipt"]["removed"] == expiry["removed"]
    assert expiry["receipt"] in lifecycle.receipts(record.project)
    assert expiry["warnings"] == [{
        "code": CODE, "message": "Part of expiry is unknown; the unreadable part was skipped.",
        "next_step": "Check access to the workflow record and retry expiry.",
        "part": {"name": "inspection files", "root": "workflow record", "path": policy.INSPECTION}}]
    assert expiry["unknown"] == 1
    assert "private" not in json.dumps(expiry) and str(record.root) not in json.dumps(expiry)
    # Exercise the door with a fresh expired run and the same real OS-boundary fault.
    second = started(record, origin="second", days=-400)
    with monkeypatch.context() as patch:
        # The one failed inspection probe belongs to housekeeping; the main export can then publish.
        fired = False

        def once(path, *args, **kwargs):
            nonlocal fired
            if Path(path) == watched and not fired:
                fired = True
                raise ValueError("private expiry failure")
            return original(path, *args, **kwargs)

        patch.setattr(os, "lstat", once)
        reply = getattr(workflow, operation)(str(repo))
    assert reply["result"]["status"] == ("written" if operation == "export" else "absent"), reply
    assert reply["result"]["housekeeping"]["removed"] >= 1
    assert not record.run_chain(TASK, second).path.exists()


@pytest.mark.skipif(os.name != "nt", reason="Windows case-insensitive file lookup")
def test_2b_uppercase_session_id_cannot_escape_run_deletion(context):
    _, record = context
    run, state = session_run(record)
    upper = state.with_name(SESSION.upper() + policy.SESSION_STATE)
    state.rename(upper)
    decoy = upper.with_name("e" * 64 + policy.SESSION_STATE + ".other")
    decoy.write_bytes(b"another suffix")
    listed = lifecycle._session_paths(record)
    assert listed == [(SESSION.upper(), upper)]  # Preserve the actual identifier spelling.
    result = lifecycle.delete(record.project, scope="run", ident=run, by="Ada", now=T0)
    assert result["status"] == "incomplete" or not upper.exists(), result
    assert decoy.read_bytes() == b"another suffix"


@pytest.mark.skipif(os.name != "nt", reason="Windows case-insensitive file lookup")
def test_2c_mixed_run_suffix_is_read_and_expired_without_admitting_other_suffix(context):
    _, record = context
    run = started(record)
    expected = record.events()
    path = record.run_chain(TASK, run).path
    mixed = path.with_name(run + policy.RUN_SUFFIX.upper())
    path.rename(mixed)
    assert record._run_ids(TASK) == [run]
    assert record.events() == expected
    result = lifecycle.expire(record.project, now=T0 + timedelta(days=400))
    assert result["removed"] >= 1 and not mixed.exists(), result
    decoy = mixed.with_name(run + policy.RUN_SUFFIX + ".other")
    decoy.parent.mkdir(parents=True, exist_ok=True)
    decoy.write_bytes(b"not a run")
    with pytest.raises(RecordUnreadable):
        record.events()


def test_expiry_entry_points_leave_not_plain_receipts_quiet_when_nothing_is_due(context, tmp_path):
    from datetime import UTC, datetime

    from g6.mcp import workflow

    _, record = context
    moment = datetime.now(UTC)
    days = (moment - T0).total_seconds() / 86400
    run = started(record, days=days)
    retained = started(record, origin="retained", days=days)
    assert lifecycle.delete(record.project, scope="run", ident=run, by="Ada", now=moment)["status"] == "deleted"
    path = record.root / policy.RECEIPTS
    before = path.read_bytes()
    retained_path = record.run_chain(TASK, retained).path
    retained_before = retained_path.read_bytes()
    backup = tmp_path / "receipts-second-name.jsonl"
    os.link(path, backup)
    try:
        assert workflow._expiry(record.project) == {"status": "nothing", "removed": 0}
        assert lifecycle.expire(record.project, now=moment) == {"status": "nothing", "removed": 0}
        assert path.read_bytes() == backup.read_bytes() == before
        assert retained_path.read_bytes() == retained_before
    finally:
        backup.unlink()
