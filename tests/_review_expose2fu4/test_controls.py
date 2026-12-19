"""Independent review-4 controls; prior suites are regression evidence only."""
import json
import os
from pathlib import Path
import subprocess

import pytest

from support import setup, call, persistence, other_instance, blocked

pytestmark = pytest.mark.timeout(60, method='thread')


def warn(reply):
    assert reply.get('completion_state') == 'qualified-draft', reply
    assert reply.get('warning_card', {}).get('code') == 'G6_E_ABSTRACTION_NOT_TIGHTENED', reply
    assert reply.get('request_id') and reply.get('run_id'), reply
    assert not reply.get('evidence', {}).get('oracle_strength'), reply


def test_reload_pruning_guard_has_a_real_positive_control(monkeypatch, setup, tmp_path):
    server, original, _ = setup
    path = persistence(monkeypatch, server, tmp_path)
    args = {'entry_id': original['entry_id'], 'candidates_json': '[{"x": 0.3}]', 'incumbent': 100.0}
    trusted = call(monkeypatch, server, 'advise_pruning', args)
    assert trusted['candidates'][0]['prune'] is True, trusted
    loaded = call(monkeypatch, server, 'load_state', {'path': str(path)})
    assert loaded.get('loaded') == str(path), loaded
    reply = call(monkeypatch, server, 'advise_pruning', args)
    warn(reply)
    assert reply['candidates'][0]['prune'] is False, reply
    assert any('not re-established' in note for note in reply['notes']), reply
    assert server._library.promotable() == []
    appended = call(monkeypatch, server, 'record_evaluation', {
        'domain': 'toy', 'config_json': '{"x": 0.3}', 'objective': 0.})
    warn(appended)
    assert original['entry_id'] in server._library.loaded_unverified
    result = call(monkeypatch, server, 'tighten_abstraction', {'entry_id': original['entry_id'], 'budget': 20})
    assert result.get('new_entry'), result
    assert result['new_entry']['entry_id'] not in server._library.loaded_unverified
    assert result['completion_state'] != 'verified', result


@pytest.mark.parametrize('operation', ['leaderboard', 'describe_domain', 'find_counterexamples',
    'advise_pruning', 'refine_abstraction', 'tighten_abstraction', 'record_evaluation',
    'revalidate', 'lift_abstraction', 'load_dataset', 'save_state', 'load_state', 'diagnose', 'self_debug'])
def test_other_corrupt_state_doors_return_full_envelopes(monkeypatch, setup, tmp_path, operation):
    server, original, _ = setup
    path = persistence(monkeypatch, server, tmp_path)
    dataset = tmp_path / 'rows.json'
    dataset.write_text('[{"x": 0.1, "score": 1}, {"x": 0.3, "score": 2}]')
    path.write_text('{"version":', encoding='utf-8')
    args = {
        'leaderboard': {}, 'describe_domain': {'name': 'toy'},
        'find_counterexamples': {'entry_id': original['entry_id']},
        'advise_pruning': {'entry_id': original['entry_id'], 'candidates_json': '[{"x": 0.3}]'},
        'refine_abstraction': {'entry_id': original['entry_id']},
        'tighten_abstraction': {'entry_id': original['entry_id']},
        'revalidate': {'entry_id': original['entry_id']},
        'lift_abstraction': {'entry_id': original['entry_id']},
        'record_evaluation': {'domain': 'toy', 'config_json': '{"x": 0.3}', 'objective': 0.},
        'load_dataset': {'path': str(dataset), 'objective': 'score'},
        'save_state': {'path': str(tmp_path / 'backup.json')},
        'load_state': {'path': str(path)}, 'diagnose': {}, 'self_debug': {},
    }[operation]
    reply = call(monkeypatch, server, operation, args)
    blocked(reply, operation)
    assert 'evidence' in reply and reply['warning_card']['code'].startswith('G6_E_'), reply


def test_normalized_folder_aliases_use_one_authority(monkeypatch, setup, tmp_path):
    from g6.abstraction import Library
    server, original, _ = setup
    path = persistence(monkeypatch, server, tmp_path)
    subdir = tmp_path / 'subdir'
    subdir.mkdir()
    alias = str(subdir / '..' / path.name)
    loaded = call(monkeypatch, server, 'load_state', {'path': alias})
    assert loaded.get('loaded') == alias, loaded
    winner = other_instance(server)
    winner._library, winner._domains = Library.load(str(path))
    reply = call(monkeypatch, winner, 'record_evaluation', {'domain': 'toy', 'config_json': '{"x": 0.3}', 'objective': 0.})
    assert reply.get('n_records') == 41, reply
    reply = call(monkeypatch, server, 'describe_domain', {'name': 'toy'})
    warn(reply)
    assert reply['n_records'] == 41, reply


def test_junction_folder_alias_keeps_one_durable_lineage(monkeypatch, setup, tmp_path):
    from g6.abstraction import Library
    if os.name != 'nt':
        pytest.skip('Windows junction control')
    server, original, _ = setup
    folder = tmp_path / 'real'
    folder.mkdir()
    alias = tmp_path / 'junction'
    quote = lambda value: "'" + str(value).replace("'", "''") + "'"
    result = subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-Command',
        'New-Item -ItemType Junction -Path ' + quote(alias) + ' -Target ' + quote(folder)
        + ' -ErrorAction Stop | Out-Null'], capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, {'junction_setup': result.stdout + result.stderr}
    path = persistence(monkeypatch, server, folder)
    # Both aliases are explicitly inside this test's state directory.
    monkeypatch.setenv(server.DIR_ENV, str(tmp_path))
    via_alias = alias / path.name
    loaded = call(monkeypatch, server, 'load_state', {'path': str(via_alias)})
    assert loaded.get('loaded') == str(via_alias), loaded
    writer = other_instance(server)
    writer._library, writer._domains = Library.load(str(path))
    reply = call(monkeypatch, writer, 'record_evaluation', {
        'domain': 'toy', 'config_json': '{"x": 0.3}', 'objective': 0.})
    assert reply.get('n_records') == 41, reply
    reply = call(monkeypatch, server, 'describe_domain', {'name': 'toy'})
    warn(reply)
    assert reply['n_records'] == 41, reply
    # LEAD NOTE 2026-12-10 (expose-inert-fu4, EX3R3-1: evidence is keyed by the named spelling, so the real
    # path and the junction are two keys). The intent "one durable lineage" stays: exactly one key per named
    # spelling, all carrying the same generation and digest, so one distinct lineage.
    library = server._library
    keys = {library._state_key(str(path)), library._state_key(str(via_alias))}
    assert len(keys) == 2 and set(library._saved_generations) == keys, library._saved_generations
    assert len({library._saved_generations[key] for key in keys}) == 1, library._saved_generations
    assert len({library._saved_digests.get(key) for key in keys}) == 1, library._saved_digests
