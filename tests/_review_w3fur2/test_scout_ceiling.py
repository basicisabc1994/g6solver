"""Optional Stop scouts still convert an anchored allowance to a stale relative send budget."""
from contextlib import contextmanager, nullcontext
from types import SimpleNamespace

from g6.harness import completion_loop as loop


def exercise(tmp_path, monkeypatch, copy_seconds):
    now, sends, copy_ends = [100.0], [], []
    monkeypatch.setattr(loop, '_clock', lambda: now[0])
    monkeypatch.setattr(loop.time, 'monotonic', lambda: now[0])

    @contextmanager
    def copy(*args, **kwargs):
        copy_ends.append(kwargs['deadline'])
        now[0] += copy_seconds
        assert now[0] <= kwargs['deadline'], 'fixture copy must respect its own allowance'
        yield tmp_path

    monkeypatch.setattr(loop.repo_tests, 'repository_copy', copy)
    monkeypatch.setattr(loop.repo_tests, '_base_revision', lambda *a, **k: nullcontext())
    monkeypatch.setattr(loop, 'located', lambda text, where: text)
    monkeypatch.setattr(loop, 'run_set', lambda *a, **k: loop.ProbeRun(None, {}, {}, 'offline'))
    monkeypatch.setattr(loop, '_gate', lambda *a: [])
    monkeypatch.setattr(loop, '_checks', lambda *a: ([], [], []))

    def host(prompt, cwd, where, seconds):
        sends.append((now[0], seconds))

    loop._scout(SimpleNamespace(repo=tmp_path, base_commit='base'), 'rule', '{text}',
                tmp_path/'set', host, deadline=2000.0)
    assert copy_ends == [1420.0]
    assert all(start + seconds <= 2000 for start, seconds in sends), sends


def test_scout_copy_time_cannot_restart_the_send_allowance(tmp_path, monkeypatch):
    exercise(tmp_path, monkeypatch, 1300.0)


def test_control_immediate_scout_copy_stays_within_ceiling(tmp_path, monkeypatch):
    exercise(tmp_path, monkeypatch, 0.0)
