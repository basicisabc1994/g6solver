# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Storage policy v7 (0.5.1): the record's receipt locator lapses with the locators period, and
the improvement store's own approval rows still refuse a receipt that was used before.

Real project record, typed writer, improvement state and approval surface; only the existing offline review fixture
substitutes review execution.
"""
from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta

from g6.core.storage import state_path
from g6.harness import session_frame as sf
from g6.harness.workflow import lifecycle, policy
from g6.harness.workflow.record import TIME_FORMAT
from tests.harness import test_improvement as T
from tests.harness.test_improvement_fu import disk_session  # noqa: F401
from tests.harness.test_improvement_repair1 import approved


def test_a_reused_receipt_is_refused_by_the_approval_rows_after_its_locator_lapses(disk_session, monkeypatch):
    s = disk_session
    harness, made, decision = approved(s)
    record = s.frame.boundary.record
    receipt = harness.ledger.rows("client_consent")[-1]["_id"]
    locator = state_path(*policy.LOCATOR_FOLDER, policy.locator(policy.RECEIPT_LOCATOR, receipt))
    binding = json.loads(locator.read_bytes())["projects"][record.project]
    assert "event" in binding and len(record.approval_events(receipt, task=T.H)) == 1
    written = datetime.strptime(binding["at"], TIME_FORMAT).replace(tzinfo=UTC)
    assert [row["consent"] for row in s.imp._of(s.imp._State().rows(), "approval", result="approved")] == [receipt]

    lapsed = lifecycle.expire(record.project, now=written + timedelta(days=policy.RETENTION_DAYS["locators"],
                                                                       seconds=1))
    assert lapsed["status"] == "expired", lapsed
    run = record.start_run(T.H, "loop_session", "after-lapse", baseline_sha256=T.H)
    # The record holds nothing more that could refuse this receipt: its locator and its approved event are gone.
    assert not locator.exists() and record.approval_events(receipt, task=T.H) == ()
    frame = sf.Frame(replace(s.frame.boundary, record=record, run=run, session_id="e" * 64, invocation_id="d" * 64),
                     s.tmp, "task", client="claude_code", attachments=())
    monkeypatch.setattr(frame, "_scan", lambda: s.manifests[-1])
    assert frame.snapshot("before").snapshot.status == "written"
    again = s.imp.approve(decision, frame=frame, harness=harness)
    assert again.status == "invalid", again
    retried = [e for e in record.events(task=T.H) if e.kind == "candidate_approval"]
    assert [e.data["result"] for e in retried] == ["invalid"] and "approval_sha256" not in retried[0].data
    assert not locator.exists()
    # The refusal is the improvement store's: its one approved row for this receipt, and no second one.
    assert [row["consent"] for row in s.imp._of(s.imp._State().rows(), "approval", result="approved")] == [receipt]
