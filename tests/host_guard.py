"""Restore test isolation immediately after resetting shared monkeypatch doubles."""
from g6.core import host_models
from tests.conftest import NO_HOST_PROGRAM


def restore_host_guard(monkeypatch):
    for name in ('G6_CLAUDE', 'G6_CODEX'):
        monkeypatch.setenv(name, NO_HOST_PROGRAM)
    ordinary = host_models.find_program
    monkeypatch.setattr(host_models, 'find_program',
                        lambda name: None if name in ('claude', 'codex') else ordinary(name))
