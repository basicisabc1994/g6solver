"""Lifecycle follow-up review 3: what the person's tool reply is when a file of the record is open elsewhere.

On Windows a file another program holds open cannot be removed; ``unlink_refused`` makes that failure here.
"""
import hashlib
import json
import pathlib

import pytest

from g6.harness.workflow import lifecycle, policy
from g6.harness.workflow.record import ProjectRecord, project_id


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


TASK = sha("lc3 replies task")


def refuse_unlink(monkeypatch, name):
    real = pathlib.Path.unlink

    def unlink(self, *args, **kwargs):
        if self.name == name:
            raise PermissionError("in use")
        return real(self, *args, **kwargs)
    monkeypatch.setattr(pathlib.Path, "unlink", unlink)


def a_record_with_an_export_and_a_correction(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    project = project_id(str(repo))
    record = ProjectRecord(project)
    record.start_run(TASK, "loop_session", "origin", baseline_sha256=sha("b"))
    lifecycle.export(project)
    target = record.events()[0].event_id
    (record.root / policy.CORRECTIONS).write_text(json.dumps({"schema": lifecycle.CORRECTIONS_SCHEMA, "corrections": [
        {"target": target, "action": "annotate", "note": "a note", "by": "person"}]}), encoding="utf-8")
    return repo, project, record


def test_r3_5_corrections_applied_while_record_md_is_open_elsewhere_get_a_reply(home, tmp_path, monkeypatch):
    from g6.mcp import workflow as tool

    repo, project, record = a_record_with_an_export_and_a_correction(tmp_path)
    refuse_unlink(monkeypatch, policy.RECORD_MD)
    try:
        reply = tool.correct(str(repo))
    except Exception as raised:                     # noqa: BLE001
        applied = len(record.annotations(TASK))
        pytest.fail(f"g6_workflow_correct raised {type(raised).__name__} with no envelope; "
                    f"annotations now held: {applied}")
    assert reply["result"]["status"] in ("applied", "incomplete"), reply["result"]


def test_r3_5_control_the_same_corrections_with_nothing_open_are_applied(home, tmp_path):
    from g6.mcp import workflow as tool

    repo, project, record = a_record_with_an_export_and_a_correction(tmp_path)
    reply = tool.correct(str(repo))
    assert reply["result"]["status"] == "applied" and len(record.annotations(TASK)) == 1
