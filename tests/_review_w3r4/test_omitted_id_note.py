"""An omitted recognised identifier must not reappear in the Investigated not-reached notes."""
import json

import pytest
from g6.core import keys
from g6.harness import completion_loop as loop, investigator as inv, patch_report


@pytest.fixture(autouse=True)
def synthetic_settings(monkeypatch):
    monkeypatch.setattr(keys, 'read', lambda: {})


def exercise(ident):
    # Synthetic recognisable shape only; no credential is read or used.
    probe = inv.Probe(id=ident, kind='symptom', path='tests/test_rule.py',
        quotes=['different rule words'], target='calc:add', rationale='Rule was not quoted')
    result = inv.ProbeResult(probe=probe, quotes_verified=False, base='failed', patch='passed',
        receipts=inv.Receipts(base='b', patch='p'), written_by='investigator', round=1).model_dump(mode='json')
    report = inv.InvestigationReport(results=[result], sources={probe.path: 'assert True\n'})
    assert loop._investigation_evidence(report, 'task') is None
    original = report.model_dump(mode='json')
    token = loop._STOP_INVESTIGATION.set({'report': report})
    try:
        prefix = loop._reproduction_prefix(masked=True)
    finally:
        loop._STOP_INVESTIGATION.reset(token)
    text = '\n'.join(patch_report._investigated(report.model_dump(mode='json')))
    assert report.model_dump(mode='json') == original
    return json.loads(prefix.split('\n', 2)[2]), prefix, text


def test_omitted_identifier_does_not_reappear_via_unbound_note():
    ident = 'ghp_' + 'a' * 24
    assert loop._seen(ident).masked() != ident
    data, prefix, text = exercise(ident)
    assert data['results'] == [] and data['results_dropped'] == 1
    assert ident not in prefix
    assert ident not in text, 'omitted identifier leaked back through _investigation_evidence not_reached'
    assert 'results omitted' in text and 'no binding to the stated task rule' in text


def test_control_plain_unbound_identifier_is_shown_exactly():
    data, prefix, text = exercise('rule')
    assert len(data['results']) == 1
    assert 'rule: no binding to the stated task rule' in text
    assert 'results omitted' not in text
