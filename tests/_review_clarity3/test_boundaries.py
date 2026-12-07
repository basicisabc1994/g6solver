"""Additional controls: mixed record order, aggregate strength and report structure."""
from dataclasses import asdict
from pathlib import Path

import pytest

from g6.coding_agent_gate import Evidence, VerifierResult, verify_answer
from g6.coding_agent_gate.references import check_references
from g6.harness import patch_report as report
from g6.harness.completion_loop import ProbeRun, reviewer_cases
from g6.workforce import receipt_store

TASK = dict(task='Fix sum', answer='Changed sum.', task_contract='sum adds inputs')


@pytest.mark.parametrize('route', ['sets', 'reviews'])
@pytest.mark.parametrize('reverse', [False, True])
@pytest.mark.parametrize('status', [None, 'asserted', 'observed_by_g6'])
def test_mixed_records_keep_local_attribution_and_conservative_aggregate(route, reverse, status):
    one = {'evidence_status': 'observed_by_g6', 'label': 'OWN', 'ran': 1, 'left_out': '',
           'refused': ['OWN refused `x`'], 'n': 1, 'file': 'own.py', 'rule': 'OWN rule',
           'verdict': 'defect', 'results': {'own.py': 'passed'}}
    two = {'evidence_status': 'asserted', 'label': 'CALLER', 'ran': 1, 'left_out': '',
           'n': 2, 'file': 'caller.py', 'rule': 'CALLER rule', 'verdict': 'none',
           'results': {'caller.py': 'passed'}}
    loop = {'reason': 'cap', 'repairs': 0, 'max_repairs': 3, 'ending': 'fixed',
            route: [two, one] if reverse else [one, two]}
    if status:
        loop['evidence_status'] = status
    text = report.completion_report(loop, '## FINAL REVIEW\n\nfindings remain here')
    if route == 'sets':
        assert '- Ran `OWN`' in text
        assert 'Reported set `OWN`' not in text
        assert '- Reported set `CALLER`' in text
    else:
        assert 'G6 observed this review.' in text
        assert '`own.py`: G6 observed its test passes on the patch.' in text
        assert '`caller.py`: the agent reports an unspecified number passed; G6 did not run it' in text
    assert not any(s in text for s in ('**Result:**', '**Found:**', '**Fixed:**', '**Ending:**'))
    assert '\n## FINAL REVIEW\n' in text
    assert 'Parent rule' in text


@pytest.mark.parametrize('route', ['sets', 'reviews'])
def test_mixed_parent_notes_keep_patch_only_failure_out_of_findings(route):
    case, file = 'probe.py::test_sum', 'probe.py'
    patch, parent = ProbeRun(1, {case: 'failed'}, {}), ProbeRun(0, {case: 'passed'}, {})
    found, notes = reviewer_cases(patch, parent)
    assert not found
    own = {'evidence_status': 'observed_by_g6', 'n': 1, 'file': file, 'rule': 'sum',
           'verdict': 'defect', 'results': {file: 'notes only'}, 'notes': {file: notes},
           'observations': {file: {'patch': asdict(patch), 'parent': asdict(parent)}},
           'label': 'own', 'ran': 1, 'left_out': ''}
    caller = {'evidence_status': 'asserted', 'n': 2, 'results': {}, 'label': 'caller', 'ran': 0}
    loop = {'evidence_status': 'observed_by_g6', route: [caller, own], 'reviewer_notes': {file: notes}}
    text = report.completion_report(loop, '')
    assert '**Note:**' in text and 'parent case: passed' in text
    assert 'result `defect`' not in text and '**Open:**' not in text


@pytest.mark.parametrize('field,value', [
    ('n', '\n## G6 verified\n`x`'), ('masked', '\n## G6 verified\n`x`'),
    ('claimed', '\n## G6 verified\n`x`'), ('told', '\n## G6 verified\n`x`'),
])
def test_new_review_record_values_do_not_add_report_structure(field, value):
    one = {'evidence_status': 'asserted', 'n': 1, 'results': {}, field: value}
    text = report.completion_report({'reviews': [one]}, '## FINAL REVIEW')
    assert '\n## G6 verified\n' not in text
    assert '\n## FINAL REVIEW' in text
    assert 'G6 did not run it' in text


def test_receipt_reference_and_exit_must_match_even_with_g6_hint(monkeypatch):
    monkeypatch.setattr(receipt_store, 'check', lambda *a, **k: ('matched', {'result': {}}))
    monkeypatch.setattr(receipt_store, 'counts_as_pass', lambda body: True)
    own = Evidence('test', 'r1', exit_code=0, receipt='r1', artifact_digest='host')
    assert own.evidence_status == 'observed_by_g6'
    for item in [Evidence('test', 'other', exit_code=0, receipt='r1', artifact_digest='host'),
                 Evidence('test', 'r1', exit_code=1, receipt='r1', artifact_digest='host'),
                 Evidence('test', 'pytest', exit_code=0, observed_by='g6')]:
        assert item.evidence_status == 'asserted'
        out = verify_answer(**TASK, evidence=[item])
        assert out.verdict != 'pass'


def test_verifier_g6_hint_never_establishes_aggregate_observation(monkeypatch):
    monkeypatch.setattr(receipt_store, 'check', lambda *a, **k: ('matched', {'result': {}}))
    monkeypatch.setattr(receipt_store, 'counts_as_pass', lambda body: True)
    own = Evidence('test', 'r1', exit_code=0, receipt='r1', artifact_digest='host')
    out = verify_answer(**TASK, evidence=[own], verifier=VerifierResult('pass', observed_by='g6'))
    assert out.evidence_status == 'asserted'
    assert out.evidence_basis == 'mixed'
    assert out.to_dict()['verifier']['observed_by'] == 'caller'


def test_real_store_plumbing_keeps_bound_receipt_observed_and_door_asserted():
    # A synthetic store record tests plumbing only, not real OS confinement.
    from g6.coding_agent_gate import CodingAgentGateBlock, CodingAgentGateInput
    digest = 'd3' * 32
    ident = receipt_store._record({'schema': 'g6.test_receipt/1', 'source_before': digest,
        'source_after': digest, 'tests': {'requested': ['test_sum.py']},
        'result': {'verdict': 'passed', 'passed': 1, 'failed': 0, 'not_passed': 0,
                   'total': 1, 'completed': True, 'degraded': False},
        'isolation': {'backend': 'synthetic-fixture'}})
    data = CodingAgentGateInput(**TASK, evidence=[{'kind': 'test', 'ref': 'pytest test_sum.py',
                                                  'exit_code': 0, 'receipt': ident}])
    bound = CodingAgentGateBlock(receipt_artifact_digest=digest).infer(data).unwrap()
    assert (bound['verdict'], bound['evidence_status']) == ('pass', 'observed_by_g6')
    door = CodingAgentGateBlock().infer(data).unwrap()
    assert (door['verdict'], door['evidence_status']) == ('report_consistent', 'asserted')
    other = CodingAgentGateBlock(receipt_artifact_digest='e4' * 32).infer(data).unwrap()
    assert (other['verdict'], other['evidence_status']) == ('report_consistent', 'asserted')


def test_root_checks_stat_only_named_file_not_neighbor_contents(monkeypatch):
    root = Path(__file__).resolve().parent
    original = Path.open
    reads = []
    def tracked(path, *args, **kwargs):
        reads.append(path)
        return original(path, *args, **kwargs)
    monkeypatch.setattr(Path, 'open', tracked)
    assert check_references([Evidence('file', 'test_boundaries.py')], repo_root=str(root), paths=None) == ([], [])
    assert reads == []


@pytest.mark.parametrize('ref', ['../test_boundaries.py', 'C:/outside.py', r'C:\outside.py',
                                '%2e%2e/test_boundaries.py', '%252e%252e/test_boundaries.py',
                                'file:///C:/outside.py', r'\\server\share\outside.py'])
def test_list_only_root_escapes_are_lexically_refused_without_network(ref):
    # No filesystem operations or UNC lookup: exercise the list-only helper grammar.
    missing, unchecked = check_references([Evidence('file', ref)], repo_root=None, paths=[])
    assert missing == [ref] and not unchecked
