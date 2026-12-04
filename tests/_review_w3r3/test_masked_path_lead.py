"""Lead copy (ruling R3-1) of the candidate: a masked probe path and its source lookup must stay consistent."""
import json
import time

import pytest
from g6.core import keys
from g6.harness import completion_loop as loop, investigator as inv


@pytest.fixture(autouse=True)
def synthetic_settings(monkeypatch):
    monkeypatch.setattr(keys, 'read', lambda: {})


def exercise(tmp_path, directory):
    path = f'tests/{directory}/test_rule.py'
    record = dict(id='rule', kind='symptom', path=path, quotes=['add returns the sum'],
                  target='calc:add', rationale='Exercise the rule')
    source = 'def test_rule():\n    assert True\n'

    class Caller:
        timeout = 600

        def complete(self, *args):
            return json.dumps({'probes': [record | {'source': source}]})

    request = inv.RoundRequest(workspace=tmp_path, base=tmp_path / 'base', patch=tmp_path / 'patch',
        issue='add returns the sum', diff='', instruction='plan', round=1, seconds=10,
        results=[], refused=[], change_map={}, grep=[], context_cuts={}, repo=tmp_path, data={})
    before = inv._inventory(tmp_path, time.monotonic() + 30)
    inv.CompletionSession(Caller(), 'codex').run(request)
    report = inv.InvestigationReport()
    admitted, edited = inv._admit(tmp_path, before, inv._inventory(tmp_path, time.monotonic() + 30),
                                  report, 1, set(), set())
    assert not edited and len(admitted) == 1, report.refused
    report.results = [inv.ProbeResult(probe=admitted[0][0], quotes_verified=True,
        base='failed', patch='passed', receipts=inv.Receipts(base='b', patch='p'),
        written_by='investigator', round=1).model_dump(mode='json')]
    report.sources[path] = admitted[0][1]
    original = report.model_dump(mode='json')
    token = loop._STOP_INVESTIGATION.set({'report': report})
    try:
        prefix = loop._reproduction_prefix(masked=True)
    finally:
        loop._STOP_INVESTIGATION.reset(token)
    assert len(prefix) <= 16000 and report.model_dump(mode='json') == original
    data = json.loads(prefix.split('\n', 2)[2])
    return prefix, data, source


def test_lead_masked_directory_is_omitted_whole_and_counted(tmp_path):
    # LEAD NOTE 2026-12-04 (ruling R3-1): a result whose path masking would change is omitted whole and counted,
    # so no source can detach from its path and the value never reaches the critic. Replaces the original's
    # "keeps source binding" expectation for the masked case; the plain control below keeps it.
    prefix, data, _ = exercise(tmp_path, "password = 'abcd'")
    assert 'abcd' not in prefix
    assert data['results'] == [] and data['results_dropped'] == 1
    assert data['results_dropped_reasons'] == {'probe identifier would change under masking': 1}
    assert not data.get('sources')


def test_lead_control_plain_directory_keeps_source_binding(tmp_path):
    _, data, source = exercise(tmp_path, 'ordinary')
    shown_path = data['results'][0]['probe']['path']
    assert data['sources'][shown_path] == source
