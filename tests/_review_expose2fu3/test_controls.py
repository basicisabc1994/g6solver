"""Independent controls, especially stronger pruning assertions than fb75081b."""
import json

import pytest

from support import setup, call, blocked, persistence


def warning(reply):
    assert reply.get('completion_state') == 'qualified-draft', reply
    assert reply.get('warning_card', {}).get('code') == 'G6_E_ABSTRACTION_NOT_TIGHTENED', reply
    assert reply.get('request_id') and reply.get('run_id'), reply
    assert not reply.get('evidence', {}).get('oracle_strength'), reply


def test_healed_pruning_disables_a_candidate_that_would_otherwise_prune(monkeypatch, setup, tmp_path):
    server, original, _ = setup
    assert original['status'] == 'checked'
    path = persistence(monkeypatch, server, tmp_path)
    arguments = {'entry_id': original['entry_id'], 'candidates_json': '[{"x": 0.3}]', 'incumbent': 100.0}
    fresh = call(monkeypatch, server, 'advise_pruning', arguments)
    assert fresh['candidates'][0]['prune'] is True, fresh
    loaded = call(monkeypatch, server, 'load_state', {'path': str(path)})
    assert loaded.get('loaded') == str(path), loaded
    for _ in range(2):
        result = call(monkeypatch, server, 'advise_pruning', arguments)
        warning(result)
        assert result['candidates'][0]['prune'] is False, result
        assert any('not re-established' in note for note in result['notes'])
    assert server._library.promotable() == []


def test_trace_append_preserves_loaded_caveat_and_tighten_rechecks(monkeypatch, setup, tmp_path):
    server, original, _ = setup
    path = persistence(monkeypatch, server, tmp_path)
    loaded = call(monkeypatch, server, 'load_state', {'path': str(path)})
    assert loaded.get('loaded') == str(path), loaded
    recorded = call(monkeypatch, server, 'record_evaluation', {
        'domain': 'toy', 'config_json': '{"x": 0.3}', 'objective': 0.0})
    warning(recorded)
    assert recorded['n_records'] == 41
    assert original['entry_id'] in server._library.loaded_unverified
    result = call(monkeypatch, server, 'tighten_abstraction', {'entry_id': original['entry_id'], 'budget': 20})
    new = result.get('new_entry')
    assert new and new['entry_id'] != original['entry_id'], result
    assert new['entry_id'] not in server._library.loaded_unverified
    assert result['completion_state'] != 'verified'
    assert original['entry_id'] in server._library.loaded_unverified
    assert server._library.promotable() == []


@pytest.mark.parametrize('damage', ['library-list', 'root-list', 'generation-bool', 'generation-null'])
def test_structural_startup_damage_stays_at_path_and_cannot_heal_itself(monkeypatch, setup, tmp_path, damage):
    from g6.abstraction import Library
    server, _, _ = setup
    path = persistence(monkeypatch, server, tmp_path)
    data = json.loads(path.read_text())
    if damage == 'library-list':
        data['library'] = []
    elif damage == 'root-list':
        data = []
    else:
        data['generation'] = True if damage == 'generation-bool' else None
    path.write_text(json.dumps(data), encoding='utf-8')
    damaged = path.read_bytes()
    monkeypatch.setattr(server, '_library', Library(k_permutations=4))
    monkeypatch.setattr(server, '_domains', server._LiveDomains())
    reached = []
    monkeypatch.setattr(server.mcp, 'run', lambda: reached.append(True))
    server.main()
    assert reached
    for _ in range(2):
        blocked(call(monkeypatch, server, 'leaderboard', {}), 'leaderboard')
        assert server._library._disk_error is not None
        assert path.read_bytes() == damaged
