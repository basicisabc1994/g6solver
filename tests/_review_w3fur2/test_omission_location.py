"""A wholly omitted investigation still needs a route to its retained source."""
from g6.harness import investigator as inv, patch_report


def exercise(path):
    one = inv.ProbeResult(probe=inv.Probe(id='rule', path=path, kind='symptom',
        quotes=['add returns the sum'], target='calc.add', rationale='check'), quotes_verified=True,
        base='failed', patch='passed', receipts=inv.Receipts(base='b', patch='p'),
        written_by='investigator', round=1).model_dump(mode='json')
    report = inv.InvestigationReport(results=[one], sources={path: 'def test_rule(): assert True'})
    before = report.model_dump(mode='json')
    text = '\n'.join(patch_report._investigated(before))
    assert report.model_dump(mode='json') == before
    assert 'assessment.completion.investigated' in text, 'omission leaves no retained-evidence location'
    return text


def test_all_omitted_results_still_name_retained_evidence():
    assert 'display' in exercise('tests/two  spaces/test_rule.py')


def test_control_visible_result_names_retained_evidence():
    assert 'save the retained source' in exercise('tests/plain/test_rule.py')
