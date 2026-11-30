"""Lifecycle follow-up review 3: a retry admitted only by its own `deletion_unfinished` line (ruling RV-R1).

RV-R1: "A request admitted only by its line removes nothing, replies `deleted` with removed 0, and turns the line
into `deletion_requested` with the earlier count". The line is written here as the earlier request left it.
"""
import hashlib
import json

from g6.core.cloud_consent import sha256
from g6.harness.workflow import lifecycle, policy
from g6.harness.workflow.record import ProjectRecord


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


PROJECT = sha("lc3 retry line project")
TASK, OTHER_TASK = sha("lc3 retry line task"), sha("lc3 retry line other")


def setup(with_export):
    record = ProjectRecord(PROJECT)
    record.start_run(OTHER_TASK, "loop_session", "origin", baseline_sha256=sha("b"))
    row = dict(zip(policy.RECEIPT_FIELDS, (policy.POLICY_VERSION, "task", sha256(TASK), 3, "2026-11-29T00:00:00Z",
                                           "deletion_unfinished"), strict=True))
    (record.root / policy.RECEIPTS).write_text(json.dumps(row) + "\n", encoding="utf-8")
    if with_export:
        lifecycle.export(PROJECT)                   # the person looked at the record after the stopped deletion
    return record


def test_r3_8_a_retry_admitted_only_by_its_line_removes_nothing(home):
    record = setup(with_export=True)
    reply = lifecycle.delete(PROJECT, scope="task", ident=TASK, by="reviewer")
    rows = lifecycle.receipts(PROJECT)
    assert reply["status"] == "deleted" and rows[-1]["reason"] == "deletion_requested"
    assert (reply["removed"], rows[-1]["removed"], (record.root / policy.INSPECTION).exists()) == (0, 3, True)


def test_r3_8_control_with_no_export_the_line_only_retry_completes_with_the_earlier_count(home):
    setup(with_export=False)
    reply = lifecycle.delete(PROJECT, scope="task", ident=TASK, by="reviewer")
    rows = lifecycle.receipts(PROJECT)
    assert (reply["status"], reply["removed"], rows[-1]["removed"], rows[-1]["reason"]) == (
        "deleted", 0, 3, "deletion_requested")
