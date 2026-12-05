"""F2: time spent installing a relative timeout must not extend the absolute end."""
from types import SimpleNamespace

from g6.core import keys
from g6.harness import investigator as inv


def exercise(tmp_path, monkeypatch, delay):
    now, calls = [100.0], []
    monkeypatch.setattr(inv.time, 'monotonic', lambda: now[0])
    monkeypatch.setattr(keys, 'read', lambda: {})

    class Caller:
        value = 600

        @property
        def timeout(self):
            return self.value

        @timeout.setter
        def timeout(self, value):
            self.value = value
            if value != 600:
                now[0] += delay

        def complete(self, *args):
            calls.append(self.timeout)
            now[0] += self.timeout
            return '{"probes": []}'

    caller = Caller()
    request = SimpleNamespace(prompt=lambda: 'offline prompt', repo=tmp_path, issue='rule',
        instruction='plan', seconds=30.0, deadline=130.0, workspace=tmp_path)
    inv.CompletionSession(caller, 'codex').run(request)
    assert caller.timeout == 600
    return now[0], calls


def test_timeout_installation_does_not_restart_remaining_allowance(tmp_path, monkeypatch):
    finished, calls = exercise(tmp_path, monkeypatch, 5.0)
    assert finished <= 130.0, ('installed relative timeout extends enclosing end', finished, calls)


def test_control_immediate_timeout_installation_stays_inside_end(tmp_path, monkeypatch):
    assert exercise(tmp_path, monkeypatch, 0.0) == (130.0, [30.0])
