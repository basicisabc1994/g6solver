# SPDX-License-Identifier: Apache-2.0
"""Review 1 of w4c fu6: boundary probes (not findings). They record what the code does today."""
import errno
import os
from pathlib import Path

import pytest

from g6.harness.workflow import lifecycle, policy, typed_writer as tw
from g6.harness.workflow.record import ProjectRecord, project_id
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


@pytest.mark.parametrize("errno_", [errno.EACCES, errno.EIO])
def test_a_probe_gated_name_probe_oserror_label(context, monkeypatch, errno_):
    """An OSError from os.lstat of the state (the plain() name probe inside _read_state) on the gated re-read:
    _store.plain maps it to RecordUnreadable before preserve_io_errors applies. Recorded, not asserted as wrong."""
    _, record = context
    run = started(record)
    assert tw.append_typed(record, TASK, run, "hook_observed", session_id=SESSION, phase="unknown",
                           data=dict(event="prompt", input_schema="valid")).seq == 0
    state = record.root / policy.SESSIONS / (SESSION + policy.SESSION_STATE)
    before = state.read_bytes()
    original = os.lstat

    def failed(path, *args, **kwargs):
        if Path(path) == state:
            raise OSError(errno_, "private probe failure")
        return original(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(os, "lstat", failed)
        result = lifecycle.delete(record.project, scope="run", ident=run, by="Ada", now=T0)
    assert state.read_bytes() == before
    assert result["status"] == "incomplete"
    print("PROBE", errno_, result.get("code"), result["why"])
