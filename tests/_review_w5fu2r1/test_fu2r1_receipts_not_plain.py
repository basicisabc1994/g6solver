"""Review 1 of the lifecycle follow-up 2 (d42f8126): what a person sees once receipts.jsonl is not a plain file.

FU4-3 now fails closed: `_receipt_lines` raises `_RemovalFailed(0)` on `RecordUnreadable`. Policy 196-197: "If
receipts.jsonl cannot be read because of a file error or because it is not a plain file (for example, it has a second
name), deletion is incomplete before removal and expiry skips receipt retention; the earlier receipts are kept."
`g6_workflow_export` in that state replies `unreadable`: "A part of the workflow record cannot be read; nothing was
changed." / "Delete that part of the record (g6_workflow_delete), or leave it: the review is not affected."
"""
import hashlib
import json
import os
from datetime import UTC, datetime, timedelta

import pytest

from g6.harness.workflow import lifecycle, policy
from g6.harness.workflow.record import ProjectRecord
from g6.mcp import workflow


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


TASK = sha("fu2r1 receipts task")
OTHER = sha("fu2r1 receipts other task")
FAR = datetime.now(UTC) + timedelta(days=4000)          # every entry, and the receipt line, is past its period


def card(reply):
    return json.dumps(reply.get("warning_card"), default=str)


def setup(tmp_path, link):
    """A project with two tasks, one completed task deletion (one receipt line), and an export on disk."""
    repo = tmp_path / "repo"
    repo.mkdir()
    project = workflow._project(str(repo))
    record = ProjectRecord(project)
    record.start_run(TASK, "loop_session", "origin", baseline_sha256=sha("b"))
    record.start_run(OTHER, "loop_session", "origin-2", baseline_sha256=sha("b"))
    assert lifecycle.delete(project, scope="task", ident=TASK, by="person")["status"] == "deleted"
    lifecycle.export(project)
    path = record.root / policy.RECEIPTS
    before = path.read_bytes()
    if link:
        os.link(path, tmp_path / "backup-receipts.jsonl")             # e.g. a hard-link backup of the G6 home
    return str(repo), project, record, path, before


# -- R1-1: the unreadable reply's next step (delete that part) can never finish ---------------------------------------
def test_r1_1_following_the_unreadable_reply_and_deleting_the_project_record_finishes(home, tmp_path):
    repo, project, _record, path, before = setup(tmp_path, link=True)
    reply = workflow.export(repo)
    assert reply["result"]["status"] == "unreadable", reply["result"]
    assert "g6_workflow_delete" in card(reply)                          # the advice the person is given
    first = lifecycle.delete(project, scope="project", by="person")
    second = lifecycle.delete(project, scope="project", by="person")   # "Ask again to finish the deletion."
    assert path.read_bytes() == before                                 # FU4-3 itself holds: nothing is lost
    # LEAD NOTE 2026-12-02 (ruling R1-1): the fail-closed state stays; deletion stays incomplete until the person puts
    # receipts.jsonl right by hand, and the reply and the policy now say so (the _obs_ node below shows the way out).
    assert (first["status"], second["status"]) == ("incomplete", "incomplete")
    assert "by hand" in card(reply)
    from pathlib import Path
    doc = (Path(__file__).resolve().parents[2] / "docs" / "product_global_specs"
           / "workflow_storage_policy.md").read_text(encoding="utf-8")
    assert "until receipts.jsonl is put right by hand" in " ".join(doc.split())


def test_r1_1_control_a_plain_receipts_jsonl_lets_the_project_record_be_deleted(home, tmp_path):
    repo, project, _record, _path, _before = setup(tmp_path, link=False)
    assert workflow.export(repo)["result"]["status"] == "written"
    assert lifecycle.delete(project, scope="project", by="person")["status"] == "deleted"


def test_r1_1_obs_putting_receipts_jsonl_right_by_hand_lets_the_deletion_finish(home, tmp_path):
    """What a policy sentence could tell the person: remove the second name, then ask again."""
    _repo, project, _record, path, before = setup(tmp_path, link=True)
    assert lifecycle.delete(project, scope="project", by="person")["status"] == "incomplete"
    (tmp_path / "backup-receipts.jsonl").unlink()
    done = lifecycle.delete(project, scope="project", by="person")
    assert done["status"] == "deleted" and path.read_bytes().startswith(before)


def test_r1_1_obs_the_unreadable_export_reply_says_nothing_was_changed_after_dropping_the_inspection_file(
        home, tmp_path):
    repo, _project, record, _path, _before = setup(tmp_path, link=True)
    assert (record.root / policy.INSPECTION).exists()
    reply = workflow.export(repo)
    assert reply["result"]["status"] == "unreadable"
    # LEAD NOTE 2026-12-02 (ruling R1-1 b, c): the export now reads the receipts before it drops anything, and the
    # reply no longer claims nothing was changed.
    assert "nothing was changed" not in card(reply)
    assert (record.root / policy.INSPECTION).exists()                 # nothing dropped before the refusal


# -- R1-2: corrections with a delete row, receipts not plain ------------------------------------------------------
def write_corrections(record, rows):
    (record.root / policy.CORRECTIONS).write_text(json.dumps({"schema": lifecycle.CORRECTIONS_SCHEMA,
                                                              "corrections": rows}), encoding="utf-8")


def test_r1_2_obs_a_delete_row_for_an_unheld_scope_fails_the_whole_call_with_nothing_applied(home, tmp_path):
    repo, project, record, path, before = setup(tmp_path, link=True)
    target = record.events(task=OTHER)[0].event_id
    write_corrections(record, [{"target": target, "action": "annotate", "note": "a note", "by": "person"},
                               {"action": "delete", "scope": "task", "id": sha("never recorded"), "by": "person"}])
    with pytest.raises(OSError):
        lifecycle.apply_corrections(project)
    assert record.annotations(OTHER) == () and path.read_bytes() == before
    assert workflow.correct(repo)["result"] == {"status": "incomplete"}


def test_r1_2_obs_a_delete_row_for_a_held_task_is_an_unfinished_problem_and_removes_nothing(home, tmp_path):
    _repo, project, record, path, before = setup(tmp_path, link=True)
    write_corrections(record, [{"action": "delete", "scope": "task", "id": OTHER, "by": "person"}])
    result = lifecycle.apply_corrections(project)
    assert result["status"] == "incomplete" and result["applied"] == 0, result
    assert result["problems"][0].startswith("entry 1: Removed 0 record files")
    assert (record.root / "tasks" / OTHER).is_dir() and path.read_bytes() == before


# -- R1-3: expiry that removes something, receipts not plain ------------------------------------------------------
def test_r1_3_obs_an_expiry_removes_what_is_past_its_period_and_leaves_receipts_jsonl_as_it_was(home, tmp_path):
    _repo, project, record, path, before = setup(tmp_path, link=True)
    result = lifecycle.expire(project, now=FAR)
    assert result["status"] == "expired" and result["removed"] > 0 and "receipt" not in result, result
    assert not (record.root / "tasks" / OTHER).exists()
    assert path.read_bytes() == before                                 # the 4000-day-old line is kept, no new line


def test_r1_3_control_with_a_plain_receipts_jsonl_the_old_line_goes_and_the_expiry_has_its_line(home, tmp_path):
    _repo, project, _record, path, _before = setup(tmp_path, link=False)
    result = lifecycle.expire(project, now=FAR)
    assert result["status"] == "expired" and "receipt" in result
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert [row["reason"] for row in rows] == ["expired"]


# -- R1-4: the plain (non-linked) refusal for an unknown scope becomes incomplete ---------------------------------
def test_r1_4_obs_deleting_a_task_never_recorded_replies_incomplete_not_refused(home, tmp_path):
    _repo, project, _record, _path, _before = setup(tmp_path, link=True)
    reply = lifecycle.delete(project, scope="task", ident=sha("never recorded"), by="person")
    assert (reply["status"], reply["removed"]) == ("incomplete", 0), reply


def test_r1_4_control_plain_receipts_refuse_a_task_never_recorded(home, tmp_path):
    _repo, project, _record, _path, _before = setup(tmp_path, link=False)
    assert lifecycle.delete(project, scope="task", ident=sha("never recorded"), by="person")["status"] == "refused"
