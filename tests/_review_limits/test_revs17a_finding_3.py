# SPDX-License-Identifier: Apache-2.0
"""revs17a finding 3: the storage policy says an entry past its period in a file still in use is not read. Nothing
applies a period to an entry: the export lists it and the task's counters count it."""
from __future__ import annotations

import json
from datetime import UTC, datetime

from revs17a_kit import PROJECT, TASK, ago, event

from g6.harness.workflow import adapters, lifecycle, policy
from g6.harness.workflow import record as rec
from g6.harness.workflow.friction import friction


def test_entry_past_its_period_in_a_file_in_use_is_not_read(on):
    record = rec.ProjectRecord(PROJECT)
    long_ago = policy.RETENTION_DAYS["events"] + 120
    run = record.start_run(TASK, "tool_calls", "calls", baseline_sha256="", at=ago(days=long_ago))
    old = event(run, "tool_call", "g6_review_patch:old", at=ago(days=long_ago), data={"tool": "g6_review_patch"})
    new = event(run, "tool_call", "g6_review_patch:new", at=ago(days=1), data={"tool": "g6_review_patch"})
    assert record.append(old) and record.append(new)
    now = datetime.now(UTC)
    assert lifecycle.expire(PROJECT, now=now)["status"] == "nothing"      # the file is in use: its newest entry is fresh
    shown = json.dumps(json.loads(lifecycle.export(PROJECT, now=now).read_text(encoding="utf-8")))
    assert new.event_id in shown                                          # control: the fresh entry is listed
    # correct behaviour (the published policy): the entry past its period is not read
    assert old.event_id not in shown, "an entry 300 days old is listed by the inspection file"
    assert friction(adapters.task_view(PROJECT, TASK)).tool_calls == 1, "an entry past its period is counted"
