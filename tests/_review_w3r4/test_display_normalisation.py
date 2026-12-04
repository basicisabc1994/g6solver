"""R3-1 neighbour: admitted double-space paths must be omitted before lossy report display.

No probe is executed and no host is used. Both cases use the actual completion writer and admission.
"""
import json
import time

import pytest
from g6.core import keys
from g6.harness import completion_loop as loop, investigator as inv, patch_report


@pytest.fixture(autouse=True)
def synthetic_settings(monkeypatch):
    monkeypatch.setattr(keys, 'read', lambda: {})


def exercise(tmp_path, directory):
    path = f'tests/{directory}/test_rule.py'
    record = dict(id='rule', kind='symptom', path=path, quotes=['add returns the sum'],
                  target='calc:add', rationale='Check rule')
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
    text = '\n'.join(patch_report._investigated(report.model_dump(mode='json')))
    assert report.model_dump(mode='json') == original
    return json.loads(prefix.split('\n', 2)[2]), text, path, source


def test_display_normalised_path_is_omitted_whole_and_counted(tmp_path):
    data, text, path, _ = exercise(tmp_path, 'two  spaces')
    assert data['results'] == [] and data.get('results_dropped') == 1, (
        'R3-1 requires whole omission when display normalisation changes a join identifier', data['results'])
    assert not data['sources'] and data.get('results_dropped_reasons')
    assert 'Reproduce:' not in text and '1 results omitted:' in text
    assert path not in text and 'tests/two spaces/test_rule.py' not in text


def test_control_plain_path_keeps_exact_source_and_command(tmp_path):
    data, text, path, source = exercise(tmp_path, 'ordinary')
    assert data['results'][0]['probe']['path'] == path
    assert data['sources'][path] == source
    assert 'python -m pytest ' + path in text
    assert 'results omitted' not in text
