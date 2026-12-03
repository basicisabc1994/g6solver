"""Independent CL-2 controls for patch-only failures on each report route."""
from dataclasses import asdict

import pytest

from g6.harness import completion_loop, patch_report


@pytest.mark.parametrize('status', [None, 'asserted', 'observed_by_g6'])
@pytest.mark.parametrize('route', ['scout', 'reviews'])
def test_patch_only_failure_keeps_parent_rule_note(status, route):
    case, file = 'probe.py::test_sum', 'probe.py'
    patch = completion_loop.ProbeRun(1, {case: 'failed'}, {})
    parent = completion_loop.ProbeRun(0, {case: 'passed'}, {})
    admitted, notes = completion_loop.reviewer_cases(patch, parent)
    assert admitted == set()
    loop = {'reason': 'cap', 'repairs': 0, 'max_repairs': 3}
    if status is not None:
        loop['evidence_status'] = status
    if route == 'scout':
        loop.update(sets=[{'label': 'scout', 'ran': 1, 'left_out': ''}], failing=[],
                    critic={'verdict': 'defect'}, reviewer_notes={file: notes})
    else:
        loop['reviews'] = [{'n': 1, 'file': file, 'rule': 'sum', 'why': 'counterexample',
                            'verdict': 'defect', 'results': {file: 'notes only'}, 'notes': {file: notes},
                            'observations': {file: {'patch': asdict(patch), 'parent': asdict(parent)}}}]
    report = patch_report.completion_report(loop, 'FINAL REVIEW')
    assert '**Note:**' in report and case in report and 'parent case: passed' in report
    assert 'result `defect`' not in report and '**Open:**' not in report
