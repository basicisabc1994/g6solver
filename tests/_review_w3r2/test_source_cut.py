"""Candidate: model source truncation must be visible in the critic's data."""
import json

import pytest
from g6.core import keys
from g6.harness import completion_loop as loop, investigator as inv


@pytest.fixture(autouse=True)
def synthetic_settings(monkeypatch):
    monkeypatch.setattr(keys, 'read', lambda: {})


def exercise(source):
    path = 'tests/test_rule.py'
    probe = inv.Probe(id='rule', kind='symptom', path=path, quotes=['add returns the sum'],
                     target='calc:add', rationale='Check arithmetic')
    report = inv.InvestigationReport(results=[inv.ProbeResult(probe=probe, quotes_verified=True,
        base='failed', patch='passed', receipts=inv.Receipts(base='b'*64, patch='c'*64),
        written_by='investigator', round=1).model_dump()], sources={path: source})
    token = loop._STOP_INVESTIGATION.set({'report': report})
    try:
        prefix = loop._reproduction_prefix()
        assert len(prefix) <= 16_000
        return json.loads(prefix.split('\n', 2)[2]), path
    finally:
        loop._STOP_INVESTIGATION.reset(token)


def test_cut_source_is_visibly_marked():
    source = '#' + 'a' * 8100 + '\ndef test_rule():\n    assert False\n'
    assert len(source.encode('utf-8')) < inv.MAX_SOURCE_BYTES
    data, path = exercise(source)
    assert '[cut]' in data['sources'][path], 'executed source lost its tail without a cut marker'


def test_control_short_source_is_complete():
    source = 'def test_rule():\n    assert False\n'
    data, path = exercise(source)
    assert data['sources'][path] == source
