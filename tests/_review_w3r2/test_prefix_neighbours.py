"""Repair 1 neighbour controls: six results, several rounds, escaped Unicode.

These assert the stated contract directly; the original report must be unchanged.
"""
import json

import pytest
from g6.core import keys
from g6.harness import completion_loop as loop, investigator as inv


@pytest.fixture(autouse=True)
def synthetic_settings(monkeypatch):
    monkeypatch.setattr(keys, 'read', lambda: {})


@pytest.mark.parametrize('masked', [False, True])
@pytest.mark.parametrize('value', ['\U0001f9ea' * 400, ('x"\\\n\U0001f9ea') * 1000])
def test_six_results_from_three_rounds_keep_valid_bounded_json(masked, value):
    records, sources = [], {}
    for i in range(6):
        path = f'tests/test_rule_{i}.py'
        record = inv.ProbeResult(probe=inv.Probe(id=f'rule_{i}', kind='symptom', path=path,
            quotes=['add returns the sum'], target=value, rationale='Check arithmetic'),
            quotes_verified=True, base='failed', patch='passed',
            receipts=inv.Receipts(base='b' * 64, patch='c' * 64),
            written_by='investigator', round=i // 2 + 1).model_dump()
        records.append(record)
        sources[path] = '#' + 'a' * 8100
    report = inv.InvestigationReport(results=records, sources=sources, not_reached=['no kept probes executed'])
    before = report.model_dump(mode='json')
    token = loop._STOP_INVESTIGATION.set({'report': report})
    try:
        prefix = loop._reproduction_prefix(masked=masked)
    finally:
        loop._STOP_INVESTIGATION.reset(token)
    assert len(prefix) <= 16_000
    data = json.loads(prefix.split('\n', 2)[2])
    assert len(data['results']) + data.get('results_dropped', 0) == 6
    for original, shown in zip(records, data['results']):
        assert shown['probe']['target'].endswith('[cut]')
        assert shown['probe']['target'].encode('utf-8')
        assert shown['probe']['path'] == original['probe']['path']
        assert all(shown[key] == original[key] for key in ('base', 'patch', 'receipts', 'quotes_verified', 'round'))
    assert data['results']
    assert report.model_dump(mode='json') == before
