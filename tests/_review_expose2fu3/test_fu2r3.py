"""Adversarial checks of disk authority and complete MCP failure envelopes."""
import builtins
import json
import os

import pytest

from support import setup, call, blocked, persistence


def args(name, original, tmp_path):
    return {
        'evaluate_abstraction': {'spec_json': json.dumps(original['spec']), 'domain': 'toy', 'budget': 20},
        'propose_abstraction': {'spec_json': json.dumps(original['spec']), 'domain': 'toy'},
        'leaderboard': {}, 'describe_domain': {'name': 'toy'},
        'tighten_abstraction': {'entry_id': original['entry_id'], 'budget': 20},
        'record_evaluation': {'domain': 'toy', 'config_json': '{"x":0.3}', 'objective': 0.0},
    }[name]


@pytest.mark.parametrize('operation', ['evaluate_abstraction', 'propose_abstraction', 'leaderboard', 'tighten_abstraction'])
@pytest.mark.parametrize('damage', ['unreadable', 'root-list', 'library-list'])
def test_all_corrupt_state_failures_have_full_envelope(monkeypatch, setup, tmp_path, operation, damage):
    server, original, _ = setup
    path = persistence(monkeypatch, server, tmp_path)
    if damage == 'unreadable':
        opening = builtins.open
        key = os.path.normcase(os.path.realpath(path))
        def unreadable(file, *a, **kw):
            if isinstance(file, (str, bytes, os.PathLike)) and os.path.normcase(os.path.realpath(file)) == key:
                raise OSError('saved evidence cannot be read')
            return opening(file, *a, **kw)
        monkeypatch.setattr(builtins, 'open', unreadable)
    elif damage == 'root-list':
        path.write_text('[]', encoding='utf-8')
    else:
        state = json.loads(path.read_text())
        state['library'] = []
        path.write_text(json.dumps(state), encoding='utf-8')
    reply = call(monkeypatch, server, operation, args(operation, original, tmp_path))
    assert reply.get('completion_state') == 'blocked-escalated', reply
    blocked(reply, operation)


@pytest.mark.parametrize('operation', ['leaderboard', 'describe_domain', 'record_evaluation', 'tighten_abstraction'])
def test_same_generation_replacement_is_never_served_as_old_current(monkeypatch, setup, tmp_path, operation):
    """A real atomic replacement, without any direct Python publication mutation."""
    server, original, _ = setup
    path = persistence(monkeypatch, server, tmp_path)
    durable = json.loads(path.read_text())
    durable['library']['entries'][0]['notes'] = 'replacement disk authority'
    durable['domains']['toy']['records'][0]['objective'] = -123.0
    replacement = tmp_path / 'replacement.json'
    replacement.write_text(json.dumps(durable), encoding='utf-8')
    os.replace(replacement, path)
    reply = call(monkeypatch, server, operation, args(operation, original, tmp_path))
    if reply.get('completion_state') == 'blocked-escalated':
        blocked(reply, operation)
        return
    if operation in {'record_evaluation', 'tighten_abstraction'}:
        after = json.loads(path.read_text())
        assert after['library']['entries'][0]['notes'] == 'replacement disk authority', reply
    # Adopting readable replacement evidence is allowed only with the warning.
    assert server._library.get(original['entry_id']).notes == 'replacement disk authority', reply
    assert reply.get('warning_card', {}).get('code') == 'G6_E_ABSTRACTION_NOT_TIGHTENED', reply
    assert reply.get('completion_state') == 'qualified-draft', reply


@pytest.mark.parametrize('operation', ['load_state', 'leaderboard', 'describe_domain'])
def test_readable_domain_only_reload_still_warns(monkeypatch, setup, tmp_path, operation):
    from g6.abstraction import Library
    server, _, _ = setup
    path = persistence(monkeypatch, server, tmp_path)
    data = json.loads(path.read_text())
    data['library'].update(entries=[], counter=0, evals_per_domain={})
    path.write_text(json.dumps(data), encoding='utf-8')
    monkeypatch.setattr(server, '_library', Library(k_permutations=4))
    monkeypatch.setattr(server, '_domains', server._LiveDomains())
    monkeypatch.setattr(server.mcp, 'run', lambda: None)
    server.main()
    argument = {'load_state': {'path': str(path)}, 'leaderboard': {}, 'describe_domain': {'name': 'toy'}}[operation]
    reply = call(monkeypatch, server, operation, argument)
    assert 'error' not in reply, reply
    assert reply.get('warning_card', {}).get('code') == 'G6_E_ABSTRACTION_NOT_TIGHTENED', reply
    assert reply.get('completion_state') == 'qualified-draft', reply


def test_load_replacement_after_decode_follows_disk(monkeypatch, setup, tmp_path):
    from g6.abstraction import Library
    server, original, _ = setup
    path = persistence(monkeypatch, server, tmp_path)
    loading = Library.load.__func__
    fired = []
    def replaced(cls, source):
        result = loading(cls, source)
        data = json.loads(path.read_text())
        data['generation'] += 1
        data['library']['entries'][0]['notes'] = 'newer disk authority'
        swap = tmp_path / 'swap.json'
        swap.write_text(json.dumps(data), encoding='utf-8')
        os.replace(swap, path)
        fired.append(True)
        return result
    monkeypatch.setattr(Library, 'load', classmethod(replaced))
    reply = call(monkeypatch, server, 'load_state', {'path': str(path)})
    assert fired
    assert server._library.get(original['entry_id']).notes == 'newer disk authority', reply
    assert server._library._saved_generations[os.path.normcase(os.path.realpath(path))] == json.loads(path.read_text())['generation']


@pytest.mark.parametrize('field', ['warning', 'oracle'])
def test_cached_evaluation_of_loaded_entry_cannot_reaffirm_saved_verdict(monkeypatch, setup, tmp_path, field):
    """MCP load -> identical MCP evaluate must retain the reload caveat or rerun."""
    server, original, _ = setup
    path = persistence(monkeypatch, server, tmp_path)
    loaded = call(monkeypatch, server, 'load_state', {'path': str(path)})
    assert loaded.get('loaded') == str(path), loaded
    assert original['entry_id'] in server._library.loaded_unverified
    reply = call(monkeypatch, server, 'evaluate_abstraction', args('evaluate_abstraction', original, tmp_path))
    assert reply.get('completion_state') == 'qualified-draft', reply
    if reply.get('entry_id') == original['entry_id']:
        assert reply['entry_id'] in server._library.loaded_unverified
        if field == 'warning':
            assert reply.get('warning_card', {}).get('code') == 'G6_E_ABSTRACTION_NOT_TIGHTENED', reply
        else:
            assert not reply.get('evidence', {}).get('oracle_strength'), reply
    else:
        assert reply.get('entry_id') not in server._library.loaded_unverified, reply


@pytest.mark.parametrize('damage', ['wrong-trace-type', 'wrong-status', 'counter-rollback'])
def test_damaged_startup_entry_is_quarantined_not_served_readable(monkeypatch, setup, tmp_path, damage):
    from g6.abstraction import Library
    server, original, _ = setup
    path = persistence(monkeypatch, server, tmp_path)
    data = json.loads(path.read_text())
    if damage == 'wrong-trace-type':
        data['library']['entries'][0]['trace_len'] = {'damaged': True}
    elif damage == 'wrong-status':
        data['library']['entries'][0]['status'] = {'damaged': True}
    else:
        data['library']['counter'] = 0
    path.write_text(json.dumps(data), encoding='utf-8')
    damaged = path.read_bytes()
    monkeypatch.setattr(server, '_library', Library(k_permutations=4))
    monkeypatch.setattr(server, '_domains', server._LiveDomains())
    reached = []
    monkeypatch.setattr(server.mcp, 'run', lambda: reached.append(True))
    server.main()
    assert reached, 'damaged entry must not remove the MCP recovery surface'
    reply = call(monkeypatch, server, 'leaderboard', {})
    assert reply.get('completion_state') == 'blocked-escalated', reply
    blocked(reply, 'leaderboard')
    assert path.read_bytes() == damaged


def test_counter_corruption_cannot_erase_parent_on_revalidate(monkeypatch, setup, tmp_path):
    from g6.abstraction import Library
    server, original, _ = setup
    path = persistence(monkeypatch, server, tmp_path)
    data = json.loads(path.read_text())
    data['library']['counter'] = 0
    path.write_text(json.dumps(data), encoding='utf-8')
    damaged = path.read_bytes()
    monkeypatch.setattr(server, '_library', Library(k_permutations=4))
    monkeypatch.setattr(server, '_domains', server._LiveDomains())
    monkeypatch.setattr(server.mcp, 'run', lambda: None)
    server.main()
    reply = call(monkeypatch, server, 'revalidate', {'entry_id': original['entry_id'], 'budget': 20})
    if path.read_bytes() == damaged:
        blocked(reply, 'revalidate')
        return
    durable = json.loads(path.read_text())
    entries = {e['entry_id']: e for e in durable['library']['entries']}
    assert len(entries) == 2, {'reply': reply, 'durable': durable['library']}
    assert entries[original['entry_id']]['parent'] is None
    assert entries[original['entry_id']]['superseded_by'] != original['entry_id']
