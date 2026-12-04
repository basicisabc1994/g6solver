"""The critic's new timeout installer must retain its inability disclosures."""
import json
from types import SimpleNamespace

from g6.core import keys
from g6.harness import completion_loop as loop, investigator as inv


def exercise(tmp_path, monkeypatch, readonly):
    monkeypatch.setattr(keys, 'read', lambda: {})
    monkeypatch.setattr(loop, '_clock', lambda: 100.0)
    monkeypatch.setattr(inv.time, 'monotonic', lambda: 100.0)
    monkeypatch.setattr(loop, '_shown', lambda *a: SimpleNamespace(masked='diff'))
    monkeypatch.setattr(loop, '_pack', lambda *a: 'pack')
    monkeypatch.setattr(loop, '_masked_pack', lambda *a: ('pack', False))
    monkeypatch.setattr(loop.consent, 'guard', lambda caller: caller)
    monkeypatch.setattr(loop.cloud, 'repository_source', lambda *a: 'repository')
    monkeypatch.setattr(loop, 'critic_report', lambda *a, **k:
        dict(verdict='none', rule='', why='', test='', error=''))
    calls = []
    leaf = SimpleNamespace(timeout=600)

    class ReadOnly:
        inner = leaf

        @property
        def timeout(self):
            return 600

        def complete(self, *args):
            calls.append(leaf.timeout)
            return 'offline'

    class Writable:
        inner = leaf
        timeout = 600
        complete = ReadOnly.complete

    result = loop.run_critic(SimpleNamespace(repo=tmp_path, sources=()), 'rule',
        ReadOnly() if readonly else Writable(), 'system', tmp_path,
        patch=SimpleNamespace(text='diff'), deadline=130)
    assert calls == [30], 'bounded final sender should still run'
    assert leaf.timeout == 600
    return json.dumps(result)


def test_critic_retains_unsettable_wrapper_disclosure(tmp_path, monkeypatch):
    assert 'not enforceable at caller level 0' in exercise(tmp_path, monkeypatch, True)


def test_control_writable_critic_has_no_inability_disclosure(tmp_path, monkeypatch):
    assert 'not enforceable' not in exercise(tmp_path, monkeypatch, False)
