"""New review-4 checks through real in-process MCP dispatch; no host models."""
import builtins
from contextlib import contextmanager
import json
import os

import pytest

from support import setup, call, blocked, persistence, other_instance, nested

pytestmark = pytest.mark.timeout(60, method='thread')


def key(path):
    return os.path.normcase(os.path.realpath(path))


def disk_equal(server, path, reply):
    disk = json.loads(path.read_text(encoding='utf-8'))
    live = server._library.to_state(server._domains)
    diagnostic = {'reply': reply, 'disk_generation': disk['generation'],
        'live_token': server._library._saved_generations.get(key(path)),
        'live_records': {name: len(domain['records']) for name, domain in live['domains'].items()},
        'disk_records': {name: len(domain['records']) for name, domain in disk['domains'].items()}}
    assert live['library'] == disk['library'], diagnostic
    assert live['domains'] == disk['domains'], diagnostic
    assert server._library._saved_generations[key(path)] == disk['generation'], reply


@pytest.mark.parametrize('damage', ['newer', 'corrupt', 'unreadable'])
@pytest.mark.parametrize('operation', ['tighten_abstraction', 'describe_domain'])
def test_final_saved_current_fault_reconciles_authority(monkeypatch, setup, tmp_path, damage, operation):
    """Fault after the final durable lock release, outside _commit's recovery."""
    from g6.abstraction import library
    server, original, _ = setup
    path = persistence(monkeypatch, server, tmp_path)
    locking = library._state_lock
    opening = builtins.open
    fired = []
    unreadable = []

    def open_file(file, *args, **kwargs):
        if unreadable and isinstance(file, (str, bytes, os.PathLike)) and key(file) == key(path):
            raise OSError('saved authority unreadable after final unlock')
        return opening(file, *args, **kwargs)

    @contextmanager
    def release_fault(source):
        # Library.save also takes this lock; only fault saved_current's final lock.
        import inspect
        in_reply = any(frame.function == 'saved_current' for frame in inspect.stack())
        with locking(source):
            yield
        if in_reply and not fired:
            fired.append(True)
            if damage == 'newer':
                # A second server completes a real MCP trace append after unlock.
                winner = other_instance(server)
                winner._library, winner._domains = library.Library.load(str(path))
                saved = nested(monkeypatch, winner, 'record_evaluation', {
                    'domain': 'toy', 'config_json': '{"x": 0.3}', 'objective': 0.})
                assert saved.get('n_records') == 41, saved
            elif damage == 'corrupt':
                path.write_text('{"version":', encoding='utf-8')
            else:
                unreadable.append(True)
            raise RuntimeError('finite fault after final durable lock release')

    with monkeypatch.context() as patch:
        patch.setattr(library, '_state_lock', release_fault)
        patch.setattr(builtins, 'open', open_file)
        arguments = ({'entry_id': original['entry_id'], 'budget': 20}
                     if operation == 'tighten_abstraction' else {'name': 'toy'})
        reply = call(patch, server, operation, arguments)
        assert fired, reply
        if damage == 'newer':
            disk_equal(server, path, reply)
        else:
            assert getattr(server._library, '_disk_error', None) is not None, reply
            assert original['entry_id'] in server._library.entries
            assert server._library.promotable() == []
        blocked(reply, operation)


@pytest.mark.parametrize('rollback', ['older', 'legacy'])
def test_explicit_load_preserves_other_paths_rollback_tokens(monkeypatch, setup, tmp_path, rollback):
    """A legitimate MCP load must not make this facade forget a confirmed path."""
    server, original, _ = setup
    path = persistence(monkeypatch, server, tmp_path)
    old = path.read_bytes()
    fresh = call(monkeypatch, server, 'revalidate', {'entry_id': original['entry_id'], 'budget': 20})
    child = fresh['new_entry']['entry_id']
    confirmed_generation = json.loads(path.read_text())['generation']
    second = tmp_path / 'second.json'
    saved = call(monkeypatch, server, 'save_state', {'path': str(second)})
    assert saved.get('saved') == str(second), saved
    loaded = call(monkeypatch, server, 'load_state', {'path': str(second)})
    assert loaded.get('loaded') == str(second), loaded
    assert child in server._library.entries
    # Restore the original path to an actually older durable generation.
    if rollback == 'legacy':
        legacy = json.loads(old)
        legacy.pop('generation')
        old = json.dumps(legacy).encode('utf-8')
    path.write_bytes(old)
    result = call(monkeypatch, server, 'leaderboard', {})
    assert child in server._library.entries, {'reply': result, 'lost_child': child,
        'live_ids': list(server._library.entries), 'confirmed': confirmed_generation,
        'tokens': server._library._saved_generations}
    assert result.get('completion_state') == 'blocked-escalated', result
    blocked(result, 'leaderboard')
    assert server._library._saved_generations[key(path)] == confirmed_generation


def probe_loaded_source_without_autosave_follows_newer_disk(monkeypatch, setup, tmp_path):
    """Not collected: explicit import with autosave off may intentionally fork."""
    server, original, _ = setup
    path = persistence(monkeypatch, server, tmp_path)
    monkeypatch.delenv(server.STATE_ENV)
    loaded = call(monkeypatch, server, 'load_state', {'path': str(path)})
    assert loaded.get('loaded') == str(path), loaded
    other = other_instance(server)
    for _ in range(2):
        restored = call(monkeypatch, other, 'load_state', {'path': str(path)})
        if restored.get('loaded') == str(path):
            break
    assert restored.get('loaded') == str(path), restored
    appended = call(monkeypatch, other, 'record_evaluation', {'domain': 'toy', 'config_json': '{"x": 0.3}', 'objective': 0.})
    assert appended.get('n_records') == 41, appended
    saved = call(monkeypatch, other, 'save_state', {'path': str(path)})
    assert saved.get('saved') == str(path), saved
    reply = call(monkeypatch, server, 'describe_domain', {'name': 'toy'})
    assert reply.get('n_records') == 41, reply
    disk_equal(server, path, reply)


@pytest.mark.parametrize('autosave', [True, False])
def test_successful_explicit_restore_remains_loaded_for_next_mcp_read(monkeypatch, setup, tmp_path, autosave):
    server, original, _ = setup
    active = persistence(monkeypatch, server, tmp_path)
    backup = tmp_path / 'backup.json'
    saved = call(monkeypatch, server, 'save_state', {'path': str(backup)})
    assert saved.get('saved') == str(backup), saved
    appended = call(monkeypatch, server, 'record_evaluation', {
        'domain': 'toy', 'config_json': '{"x": 0.3}', 'objective': 0.})
    assert appended.get('n_records') == 41, appended
    assert len(json.loads(backup.read_text())['domains']['toy']['records']) == 40
    assert len(json.loads(active.read_text())['domains']['toy']['records']) == 41
    if not autosave:
        monkeypatch.delenv(server.STATE_ENV)
    loaded = call(monkeypatch, server, 'load_state', {'path': str(backup)})
    assert loaded.get('loaded') == str(backup), loaded
    assert len(server._library.domains['toy'].records) == 40, loaded
    # A successful restore must be usable by another MCP tool.
    reply = call(monkeypatch, server, 'describe_domain', {'name': 'toy'})
    assert reply.get('n_records') == 40, {'loaded': loaded, 'next_read': reply}
    assert reply.get('warning_card', {}).get('code') == 'G6_E_ABSTRACTION_NOT_TIGHTENED', reply


@pytest.mark.parametrize('startup', [False, True])
def test_healthy_backup_can_restore_quarantined_server_through_mcp(monkeypatch, setup, tmp_path, startup):
    from g6.abstraction import Library
    server, original, _ = setup
    active = persistence(monkeypatch, server, tmp_path)
    backup = tmp_path / 'healthy-backup.json'
    saved = call(monkeypatch, server, 'save_state', {'path': str(backup)})
    assert saved.get('saved') == str(backup), saved
    # Prove this is an ordinary valid saved backup, not a corrupt-state load.
    restored, domains = Library.load(str(backup))
    assert original['entry_id'] in restored.entries
    assert len(domains['toy'].records) == 40
    active.write_text('{"version":', encoding='utf-8')
    if startup:
        monkeypatch.setattr(server, '_library', Library(k_permutations=4))
        monkeypatch.setattr(server, '_domains', server._LiveDomains())
        transport = []
        monkeypatch.setattr(server.mcp, 'run', lambda: transport.append(True))
        server.main()
        assert transport
    before = call(monkeypatch, server, 'leaderboard', {})
    # Baseline returns a bare error here; do not let that known envelope bug
    # mask the independent inability to load an undamaged backup.
    assert before.get('completion_state') == 'blocked-escalated' or 'error' in before, before
    attempts = [call(monkeypatch, server, 'load_state', {'path': str(backup)}) for _ in range(3)]
    assert any(reply.get('loaded') == str(backup) for reply in attempts), attempts
    for operation, arguments in [('leaderboard', {}), ('describe_domain', {'name': 'toy'})]:
        reply = call(monkeypatch, server, operation, arguments)
        assert reply.get('completion_state') == 'qualified-draft', reply
        assert reply.get('warning_card', {}).get('code') == 'G6_E_ABSTRACTION_NOT_TIGHTENED', reply
        assert 'error' not in reply, reply
