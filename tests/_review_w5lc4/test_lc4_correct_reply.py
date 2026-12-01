"""Review 4, finding LC4-2: g6_workflow_correct raises, with no envelope, when an old export file cannot be removed
BEFORE the corrections are applied.

The repair wrapped only the drop after the corrections are applied. `apply_corrections` still calls
`_drop_export(record, moment)` unguarded at its start (lifecycle.py:959 and :961), and the repair made `_drop_export`
always remove the export's `.part` files first (lifecycle.py:208). A stopped export's `.part` that is open elsewhere
(on Windows a file another program holds cannot be removed; `refuse_unlink` makes that failure here, as review 3's
R3-5 test does) therefore makes the tool raise `_RemovalFailed` out of `g6.mcp.workflow.correct`, which catches only
RecordUnreadable. An expired inspection that cannot be removed does the same.
"""
import hashlib
import json
import os
import pathlib
from datetime import UTC, datetime, timedelta

import pytest

from g6.harness.workflow import lifecycle, policy
from g6.harness.workflow.record import ProjectRecord, project_id


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


TASK = sha("lc4 correct reply task")


def refuse_unlink(monkeypatch, name):
    real = pathlib.Path.unlink

    def unlink(self, *args, **kwargs):
        if self.name == name:
            raise PermissionError("in use")
        return real(self, *args, **kwargs)
    monkeypatch.setattr(pathlib.Path, "unlink", unlink)


def a_record_with_a_correction(tmp_path, leftover):
    repo = tmp_path / "repo"
    repo.mkdir()
    project = project_id(str(repo))
    record = ProjectRecord(project)
    record.start_run(TASK, "loop_session", "origin", baseline_sha256=sha("b"))
    if leftover == "part":
        lifecycle.export(project)
        (record.root / (policy.INSPECTION + policy.PART)).write_text("{}", encoding="utf-8")   # a stopped export
    elif leftover == "expired":
        lifecycle.export(project, now=datetime.now(UTC) - timedelta(days=40))
    else:
        lifecycle.export(project)
    target = record.events()[0].event_id
    (record.root / policy.CORRECTIONS).write_text(json.dumps({"schema": lifecycle.CORRECTIONS_SCHEMA, "corrections": [
        {"target": target, "action": "annotate", "note": "a note", "by": "person"}]}), encoding="utf-8")
    return repo, project, record


@pytest.mark.parametrize("leftover,name", [("part", policy.INSPECTION + policy.PART),
                                           ("expired", policy.RECORD_MD)])
def test_lc4_2_correct_replies_when_an_old_export_file_cannot_be_removed(home, tmp_path, monkeypatch, leftover, name):
    from g6.mcp import workflow as tool

    repo, project, record = a_record_with_a_correction(tmp_path, leftover)
    refuse_unlink(monkeypatch, name)
    try:
        reply = tool.correct(str(repo))
    except Exception as raised:                     # noqa: BLE001
        pytest.fail(f"g6_workflow_correct raised {type(raised).__name__} with no envelope; "
                    f"annotations held: {len(record.annotations(TASK))}")
    assert reply["result"]["status"] in ("applied", "incomplete"), reply["result"]


@pytest.mark.skipif(os.name != "nt", reason="Windows: a file open elsewhere can be neither removed nor replaced")
def test_lc4_2b_export_replies_when_record_md_is_open_elsewhere(home, tmp_path):
    """Ruling R3-5: "The MCP replies of correct and export therefore always carry an envelope." On Windows the usual
    reason an old RECORD.md cannot be removed (it is open in another program) also stops the new one replacing it."""
    from g6.mcp import workflow as tool

    repo, project, record = a_record_with_a_correction(tmp_path, "none")
    with open(record.root / policy.RECORD_MD, "rb"):               # the person has RECORD.md open
        try:
            reply = tool.export(str(repo))
        except Exception as raised:                 # noqa: BLE001
            pytest.fail(f"g6_workflow_export raised {type(raised).__name__} with no envelope")
    assert isinstance(reply, dict) and "result" in reply, reply


def test_lc4_2b_control_export_with_nothing_open_is_written(home, tmp_path):
    from g6.mcp import workflow as tool

    repo, project, record = a_record_with_a_correction(tmp_path, "none")
    reply = tool.export(str(repo))
    assert reply["result"]["status"] == "written"


def test_lc4_2_control_a_fresh_export_with_nothing_left_over_is_applied_and_replied(home, tmp_path, monkeypatch):
    from g6.mcp import workflow as tool

    repo, project, record = a_record_with_a_correction(tmp_path, "none")
    refuse_unlink(monkeypatch, policy.INSPECTION + policy.PART)     # nothing by that name exists
    reply = tool.correct(str(repo))
    assert reply["result"]["status"] == "applied" and len(record.annotations(TASK)) == 1
