"""Candidate: masking serialized reproduction data must leave valid JSON.

Offline prompt construction only; no caller or runner is launched.
"""
import copy
import json

import pytest
from g6.core import keys
from g6.harness import completion_loop as loop, investigator as inv


@pytest.fixture(autouse=True)
def synthetic_settings(monkeypatch):
    monkeypatch.setattr(keys, 'read', lambda: {})


def exercise(target, masked):
    probe = dict(id='rule', kind='symptom', path='tests/test_rule.py',
                 quotes=['add returns the sum'], target=target, rationale='Check arithmetic')
    result = inv.ProbeResult(probe=probe, quotes_verified=True, base='failed', patch='passed',
        receipts=inv.Receipts(base='b' * 64, patch='c' * 64), written_by='investigator', round=1).model_dump()
    report = inv.InvestigationReport(results=[result] * 7,
                                    sources={'tests/test_rule.py': 'def test_rule():\n    assert True\n'})
    before = copy.deepcopy(report.model_dump())
    token = loop._STOP_INVESTIGATION.set({'report': report})
    try:
        prefix = loop._reproduction_prefix(masked=masked)
        assert len(prefix) <= 16_000
        assert report.model_dump() == before
        data = json.loads(prefix.split('\n', 2)[2])
        assert data['results_dropped'] == 1
        assert len(data['results']) == 6
        assert data['results'][0]['receipts'] == result['receipts']
        return data
    finally:
        loop._STOP_INVESTIGATION.reset(token)


def test_masked_pem_marker_keeps_json_and_drop_count():
    exercise('-----BEGIN ' 'PRIVATE KEY-----', True)


def test_control_unmasked_marker_keeps_json_and_drop_count():
    exercise('-----BEGIN ' 'PRIVATE KEY-----', False)


def test_control_masked_plain_target_keeps_json_and_drop_count():
    exercise('calc:add', True)


def sized_prefix(masked):
    path = 'tests/test_rule.py'
    probe = inv.Probe(id='rule', kind='symptom', path=path, quotes=['add returns the sum'],
                     target='x' * 6500, rationale='Check arithmetic')
    # Synthetic assignment in comments, not an actual secret. Mask expansion costs six characters per value.
    source = "# password = 'abcd'\n" * 350
    report = inv.InvestigationReport(results=[inv.ProbeResult(probe=probe, quotes_verified=True,
        base='failed', patch='passed', receipts=inv.Receipts(base='b' * 64, patch='c' * 64),
        written_by='investigator', round=1).model_dump()], sources={path: source})
    token = loop._STOP_INVESTIGATION.set({'report': report})
    try:
        prefix = loop._reproduction_prefix(masked=masked)
    finally:
        loop._STOP_INVESTIGATION.reset(token)
    json.loads(prefix.split('\n', 2)[2])
    return prefix


def test_mask_expansion_keeps_complete_prefix_within_16000():
    prefix = sized_prefix(True)
    assert len(prefix) <= 16_000, ('masking exceeded the complete serialized prefix cap', len(prefix))


def test_control_before_mask_expansion_fits_16000():
    prefix = sized_prefix(False)
    assert len(prefix) <= 16_000
