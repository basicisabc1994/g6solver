"""Pytest plugin for review 5 probes: isolation, network guard and a hard per-test deadline."""
import os
from pathlib import Path
import socket
import sys
import threading
import types

import pytest

HARD_SECONDS = 150

if os.environ.get('REVIEW_SNAPSHOT'):
    _tests = types.ModuleType('tests')
    _tests.__path__ = [str(Path(os.environ['REVIEW_SNAPSHOT']) / 'tests')]
    sys.modules.setdefault('tests', _tests)


@pytest.fixture
def isolated_claude_config_dir():
    pass  # r5_isolation supplies an isolated directory


@pytest.fixture
def isolated_codex_home():
    pass


@pytest.fixture
def no_real_host_program():
    pass  # r5_isolation blocks both real host lookups


@pytest.fixture(autouse=True)
def hard_timeout(request):
    def expired():
        sys.stderr.write('HARD TIMEOUT (%ss): %s\n' % (HARD_SECONDS, request.node.nodeid))
        sys.stderr.flush()
        os._exit(98)
    timer = threading.Timer(HARD_SECONDS, expired)
    timer.daemon = True
    timer.start()
    yield
    timer.cancel()


@pytest.fixture(autouse=True)
def r5_isolation(tmp_path, monkeypatch, request):
    snapshot = os.environ.get('REVIEW_SNAPSHOT')
    if snapshot and Path(request.path).resolve().is_relative_to(Path(snapshot).resolve() / 'tests'):
        return  # archived lane tests keep their own conftest isolation (the runner's env is already fresh)
    monkeypatch.setattr(Path, 'home', lambda: tmp_path / 'home')
    for name, folder in [('HOME', 'home'), ('USERPROFILE', 'home'), ('G6_HOME', 'state'),
                         ('CLAUDE_CONFIG_DIR', 'claude'), ('CODEX_HOME', 'codex')]:
        monkeypatch.setenv(name, str(tmp_path / folder))
        (tmp_path / folder).mkdir(parents=True, exist_ok=True)
    for name in ('G6_CLAUDE', 'G6_CODEX'):
        monkeypatch.setenv(name, r'C:\nonexistent\g6-no-host.exe')
    monkeypatch.setenv('G6_DISABLE_LLM', '1')
    from g6.core import host_models
    ordinary = host_models.find_program
    monkeypatch.setattr(host_models, 'find_program',
                        lambda name: None if name in ('codex', 'claude') else ordinary(name))
    pairing = threading.local()
    connect, socketpair = socket.socket.connect, socket.socketpair

    def guarded_connect(sock, address):
        if getattr(pairing, 'active', False):
            return connect(sock, address)
        raise AssertionError('review attempted network access')

    def local_pair(*args, **kwargs):
        pairing.active = True
        try:
            return socketpair(*args, **kwargs)
        finally:
            pairing.active = False

    def no_network(*args, **kwargs):
        raise AssertionError('review attempted network access')
    monkeypatch.setattr(socket, 'socketpair', local_pair)
    monkeypatch.setattr(socket.socket, 'connect', guarded_connect)
    monkeypatch.setattr(socket, 'create_connection', no_network)
    import g6
    if os.environ.get('REVIEW_SNAPSHOT'):
        assert Path(g6.__file__).resolve().is_relative_to(Path(os.environ['REVIEW_SNAPSHOT']).resolve())
