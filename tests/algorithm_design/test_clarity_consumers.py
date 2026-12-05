# SPDX-License-Identifier: Apache-2.0
"""Ported consumer expectations, alongside the unchanged conflicting 1.0 tests."""
from pathlib import Path
import runpy

_fixtures = runpy.run_path(str(Path(__file__).with_name('test_autonomous.py')))
Producer, Runner, _mission, _run_agent, queue = (
    _fixtures[name] for name in ('Producer', 'Runner', '_mission', '_run_agent', 'queue'))


def test_rule1_W10_autonomous_consistent_report_keeps_qualified_draft():
    mission = _mission()
    producer = Producer(['def f(x):\n    return x - 1\n', 'def f(x):\n    return x + 2\n'])
    report = _run_agent(mission, producer, Runner(['failed', 'failed', 'passed']))
    assert report.completion_state == 'qualified-draft'
    assert report.reason == 'report_consistent_pending_observation'
    assert report.gate_verdict == 'report_consistent'
    assert report.attempts == 3
    assert report.patch.source.endswith('return x + 2\n')
