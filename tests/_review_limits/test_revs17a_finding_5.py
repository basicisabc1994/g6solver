# SPDX-License-Identifier: Apache-2.0
"""revs17a finding 5: G6's own cost reads zero where nothing was observed. With only a tool call recorded (no
finished review), provider calls are reported as 0 and not named as missing; with nothing readable at all the view's
cost line says 0 questions, 0 approvals and 0 tool calls."""
from __future__ import annotations

from revs17a_kit import PROJECT, TASK, ago, event

from g6.harness.workflow import record as rec
from g6.harness.workflow import view
from g6.harness.workflow.friction import friction


def test_provider_calls_are_unknown_until_a_review_reported_them(on):
    record = rec.ProjectRecord(PROJECT)
    run = record.start_run(TASK, "tool_calls", "calls", baseline_sha256="", at=ago(seconds=30))
    assert record.append(event(run, "tool_call", "g6_review_patch:1", at=ago(seconds=20),
                               data={"tool": "g6_review_patch", "seconds": 0.2}))
    cost = friction(record.events(task=TASK))
    # correct behaviour: no event says how many provider calls were made, so the count is None and named
    assert cost.provider_calls is None and "provider_calls" in cost.missing, \
        f"provider_calls={cost.provider_calls}, missing={cost.missing}"


def test_cost_line_states_no_zero_when_nothing_could_be_read():
    cost = friction((), missing=("questions", "record"))       # as view.build calls it when the stores cannot be read
    shown = {"level": "narrow", "outcome": None, "obstacles": [], "next_check": None, "friction": cost.to_dict(),
             "missing": list(cost.missing), "value_result": "not_measured"}
    line = next(one for one in view.block(shown) if "own cost" in one)
    # correct behaviour: what was not observed is said as not measured, never as a count of zero
    assert "0 question(s)" not in line and "0 tool call(s)" not in line, line
