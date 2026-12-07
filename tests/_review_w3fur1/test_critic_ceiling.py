"""Ceiling neighbour: an expired loop must not start another critic call."""
from types import SimpleNamespace

from g6.core import keys
from g6.harness import completion_loop as loop


def exercise(tmp_path, monkeypatch, now):
    sent = []
    monkeypatch.setattr(keys, 'read', lambda: {})
    monkeypatch.setattr(loop, '_clock', lambda: now)
    monkeypatch.setattr(loop.repo_tests, 'diff_read', lambda *a: SimpleNamespace(text='diff'))

    def critic(*a, **kw):
        sent.append(now)
        return dict(verdict='none', rule='', why='', test='', error='', reviewer='offline')

    monkeypatch.setattr(loop, 'run_critic', critic)
    loop.review_round(SimpleNamespace(repo=tmp_path), 'rule', object(),
        SimpleNamespace(critic='instructions', sources=()), tmp_path / 'session', [], deadline=130.0)
    return sent


def test_expired_loop_ceiling_prevents_critic_send(tmp_path, monkeypatch):
    assert exercise(tmp_path, monkeypatch, 131.0) == [], 'critic called after the anchored loop end'


def test_control_critic_can_start_inside_loop_allowance(tmp_path, monkeypatch):
    assert exercise(tmp_path, monkeypatch, 100.0) == [100.0]
