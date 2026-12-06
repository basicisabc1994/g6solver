# SPDX-License-Identifier: Apache-2.0
"""A resumed run still requires its own measured wall span after its opening expires."""
from __future__ import annotations

from g6.harness.workflow.friction import friction
from tests.workflow.kit import TASK, event


def test_resumed_run_requires_a_measured_wall_span():
    resumed, measured = "a" * 32, "b" * 32
    rows = [event(resumed, "run_resumed"), event(measured, "report_returned", data={"run_seconds": 60.0})]
    result = friction(rows)
    assert result.wall_seconds is None and "wall_seconds" in result.missing
    assert result.wait_seconds is None
    rows.append(event(resumed, "report_returned", data={"run_seconds": 10.0}))
    assert all(row.task == TASK for row in rows)
    assert friction(rows).wall_seconds == 70.0
