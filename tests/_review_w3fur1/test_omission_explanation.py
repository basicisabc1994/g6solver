"""F3 omission reasons must describe non-mask display losses truthfully."""
import json

from g6.harness import completion_loop as loop, investigator as inv, patch_report


def exercise(path):
    one = inv.ProbeResult(probe=inv.Probe(id='rule', kind='symptom', path=path,
        quotes=['add returns the sum'], target='calc.add', rationale='check'), quotes_verified=True,
        base='failed', patch='passed', receipts=inv.Receipts(base='b', patch='p'),
        written_by='investigator', round=1).model_dump(mode='json')
    report = inv.InvestigationReport(results=[one])
    token = loop._STOP_INVESTIGATION.set({'report': report})
    try:
        data = json.loads(loop._reproduction_prefix().split('\n', 2)[2])
    finally:
        loop._STOP_INVESTIGATION.reset(token)
    return data, '\n'.join(patch_report._investigated(report.model_dump(mode='json')))


def test_display_only_omission_reason_does_not_claim_a_mask_changed_identifier():
    path = 'tests/two  spaces/test_rule.py'
    assert loop._seen(path).masked() == path
    data, text = exercise(path)
    assert data['results_dropped'] == 1
    reasons = ' '.join(data['results_dropped_reasons'])
    assert any(term in reasons for term in ('display', 'whitespace', 'length')) and any(
        term in text for term in ('display', 'whitespace', 'length')), 'non-mask omission is labelled masking only'


def test_control_unchanged_path_needs_no_omission_explanation():
    data, text = exercise('tests/test_rule.py')
    assert len(data['results']) == 1 and 'results_dropped_reasons' not in data
    assert 'results omitted' not in text
