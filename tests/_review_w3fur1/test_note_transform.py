"""F1 note replacement must not undo masking or rewrite unrelated G6 reasons."""
import copy
import json

from g6.harness import completion_loop as loop, investigator as inv, patch_report


def exercise(ident, note):
    probe = inv.Probe(id=ident, kind='symptom', path='tests/two  spaces/test_rule.py',
        quotes=['add returns the sum'], target='calc.add', rationale='check')
    one = inv.ProbeResult(probe=probe, quotes_verified=False, base='failed', patch='passed',
        receipts=inv.Receipts(base='b', patch='p'), written_by='investigator', round=1).model_dump(mode='json')
    report = inv.InvestigationReport(results=[one], not_reached=[note])
    before = copy.deepcopy(report.model_dump(mode='json'))
    token = loop._STOP_INVESTIGATION.set({'report': report})
    try:
        prefix = loop._reproduction_prefix(masked=True)
    finally:
        loop._STOP_INVESTIGATION.reset(token)
    data = json.loads(prefix.split('\n', 2)[2])
    assert data['results'] == [] and data['results_dropped'] == 1
    texts = [prefix, report.markdown(), '\n'.join(patch_report._investigated(before))]
    assert report.model_dump(mode='json') == before
    return texts


def test_note_omission_substitution_cannot_destroy_token_masking():
    secret = 'ghp_' + 'a' * 24
    assert 'a' * 24 not in loop._seen(secret).masked()
    for text in exercise('ghp_', 'could not inspect ' + secret):
        assert 'a' * 24 not in text, 'replacing ghp_ before masking exposes the recognised token body'


def test_control_nonoverlapping_omitted_id_preserves_token_masking():
    for text in exercise('other', 'could not inspect ghp_' + 'a' * 24):
        assert 'a' * 24 not in text


def test_short_omitted_id_does_not_corrupt_unrelated_stop_reason():
    for text in exercise('a', 'wall-clock limit'):
        assert 'wall-clock limit' in text, 'substring replacement corrupts G6 own stop reason'


def test_control_nonoverlapping_id_keeps_stop_reason():
    for text in exercise('z', 'wall-clock limit'):
        assert 'wall-clock limit' in text
