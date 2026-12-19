"""Review-3 isolation plugin: hard per-test timeout, private homes, no network, no host programs."""
import os
from pathlib import Path
import socket
import sys
import threading
import types

import pytest

tests = types.ModuleType('tests')
tests.__path__ = [str(Path(os.environ['REVIEW_SNAPSHOT']) / 'tests')]
sys.modules.setdefault('tests', tests)

HARD_TIMEOUT = 60


@pytest.fixture(autouse=True)
def review_isolation(tmp_path, monkeypatch, request):
    def timed_out():
        os.write(2, ('HARD TEST TIMEOUT: ' + request.node.nodeid + '\n').encode())
        os._exit(124)
    timer = threading.Timer(HARD_TIMEOUT, timed_out)
    timer.daemon = True
    timer.start()
    request.addfinalizer(timer.cancel)
    monkeypatch.setattr(Path, 'home', lambda: tmp_path / 'home')
    for name in ('HOME', 'USERPROFILE', 'APPDATA', 'LOCALAPPDATA'):
        monkeypatch.setenv(name, str(tmp_path / 'home'))
    for name, folder in [('G6_HOME', 'state'), ('CLAUDE_CONFIG_DIR', 'claude'), ('CODEX_HOME', 'codex')]:
        monkeypatch.setenv(name, str(tmp_path / folder))
    for name in ('G6_CLAUDE', 'G6_CODEX'):
        monkeypatch.setenv(name, r'C:\nonexistent\g6-no-host.exe')
    monkeypatch.setenv('G6_DISABLE_LLM', '1')
    monkeypatch.setenv('G6_MCP_SENSITIVE', 'metaharness')
    monkeypatch.delenv('G6_METAHARNESS', raising=False)
    from g6.core import host_models
    ordinary = host_models.find_program
    monkeypatch.setattr(host_models, 'find_program',
                        lambda name: None if name in ('codex', 'claude') else ordinary(name))
    # Windows asyncio builds its self-pipe with socketpair; permit only that pair.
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
    assert Path(g6.__file__).resolve().is_relative_to(Path(os.environ['REVIEW_SNAPSHOT']).resolve())


# The repository's real accepting-dialog grant fixture, for snapshot-root files.
from tests.conftest import declared_mcp_grants  # noqa: E402,F401
