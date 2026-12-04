"""Non-candidate controls for exact transformation, mask ordering and omission counts."""
import copy
import json

import pytest
from g6.harness import completion_loop as loop, investigator as inv, patch_report


def result(ident='rule', path='tests/test_rule.py'):
    return inv.ProbeResult(probe=inv.Probe(id=ident, kind='symptom', path=path,
        quotes=['add returns the sum'], target='calc.add', rationale='check'), quotes_verified=True,
        base='failed', patch='passed', receipts=inv.Receipts(base='b', patch='p'),
        written_by='investigator', round=1).model_dump(mode='json')


def test_code_display_limits():
    assert patch_report.code('a' * 65, 64) == '`' + 'a' * 61 + '...`'
    assert patch_report.code('a' * 64, 64) == '`' + 'a' * 64 + '`'


@pytest.mark.parametrize('path,kept', [
    ('tests/caf\u00e9/test_rule.py', True),
    ('tests/cafe\u0301/test_rule.py', True),
    ('tests/one space/test_rule.py', True),
    ('tests/two  spaces/test_rule.py', False),
    ('tests/nonbreaking\u00a0space/test_rule.py', False),
    ('tests/control\u200bfolder/test_rule.py', False),
    ('tests/control\x7ffolder/test_rule.py', False),
    ('tests/' + 'a' * 101 + '/test_rule.py', True),
    ('tests/' + 'a' * 102 + '/test_rule.py', False),
    ('tests/' + 'x' * 100 + 'ghp_' + 'a' * 24 + '/test_rule.py', False),
])
def test_display_gate_matches_report_transform(path, kept):
    one = result(path=path)
    before = copy.deepcopy(one)
    shown = patch_report._code_text(loop._seen(path).masked(), 120)
    assert (shown == path) is kept
    assert loop._displayable_reproductions([one]) == (([one], 0) if kept else ([], 1))
    assert one == before


def test_omission_and_capacity_drop_count_is_union_without_double_counting_notes():
    records = [result('p' + str(i), 'tests/test_p' + str(i) + '.py') for i in range(8)]
    records[2]['probe']['path'] = 'tests/two  spaces/test_p2.py'
    report = inv.InvestigationReport(results=records, not_reached=[
        'p2: no binding to the stated task rule; retained as a note',
        'p2: different execution digests; retained as a note'])
    original = report.model_dump(mode='json')
    token = loop._STOP_INVESTIGATION.set({'report': report})
    try:
        data = json.loads(loop._reproduction_prefix().split('\n', 2)[2])
    finally:
        loop._STOP_INVESTIGATION.reset(token)
    assert len(data['results']) == 6
    assert data['results_dropped'] == 2  # one identifier loss plus one capacity loss
    assert sum(data['results_dropped_reasons'].values()) == 1
    assert len(data['not_reached']) == 2
    assert report.model_dump(mode='json') == original


def test_generated_note_omits_by_one_result_and_preserves_stored_identifier():
    one = result('ghp_' + 'a' * 24)
    one['quotes_verified'] = False
    report = inv.InvestigationReport(results=[one])
    loop._investigation_evidence(report, 'task')
    assert report.not_reached == [one['probe']['id'] + ': no binding to the stated task rule; retained as a note']
    assert loop._reproduction_text(report.not_reached[0], report.results) == \
        '1 result omitted: no binding to the stated task rule; retained as a note'
