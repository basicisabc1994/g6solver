"""Ordinary worktree directories avoid pytest's mode-0700 Windows sandbox ACL issue."""
import os
from pathlib import Path
import socket
import sys
import types
import threading
import uuid
import pytest

@pytest.fixture
def isolated_claude_config_dir():
    pass  # review_isolation supplies the worktree-only directory

@pytest.fixture
def isolated_codex_home():
    pass

@pytest.fixture
def no_real_host_program():
    pass  # review_isolation blocks both real host lookups

@pytest.fixture(autouse=True)
def hard_timeout(request):
    # Independent of pytest-timeout availability; a blocked test cannot hang the run.
    def expired():
        sys.stderr.write('HARD TIMEOUT (45s): ' + request.node.nodeid + '\n')
        sys.stderr.flush()
        os._exit(98)
    timer = threading.Timer(45, expired)
    timer.daemon = True
    timer.start()
    yield
    timer.cancel()

tests = types.ModuleType('tests')
tests.__path__ = [str(Path(os.environ['REVIEW_SNAPSHOT']) / 'tests')]
sys.modules['tests'] = tests

@pytest.fixture(scope='session')
def tmp_path_factory():
    class Factory:
        def __init__(self):
            self.root = Path(os.environ['REVIEW_SCRATCH']) / ('cases-' + uuid.uuid4().hex[:8])
            self.root.mkdir()
        def getbasetemp(self):
            return self.root
        def mktemp(self, basename, numbered=True):
            path = self.root / (basename[:24] + '-' + uuid.uuid4().hex[:8])
            path.mkdir()
            return path
    return Factory()

@pytest.fixture
def tmp_path(tmp_path_factory, request):
    return tmp_path_factory.mktemp(request.node.name)

@pytest.fixture(autouse=True)
def review_isolation(tmp_path, monkeypatch, request):
    monkeypatch.setattr(Path, 'home', lambda: tmp_path)
    for name in ('HOME', 'USERPROFILE'):
        monkeypatch.setenv(name, str(tmp_path / name.lower()))
    for name, folder in [('G6_HOME', 'state'), ('CLAUDE_CONFIG_DIR', 'claude'), ('CODEX_HOME', 'codex')]:
        if request.path.name == 'test_wire_improve_repair2.py' and name != 'G6_HOME':
            continue  # exercise the archived autouse fixtures; Path.home above still protects the real settings
        monkeypatch.setenv(name, str(tmp_path / folder))
    for name in ('HOME', 'USERPROFILE', 'G6_HOME', 'CLAUDE_CONFIG_DIR', 'CODEX_HOME'):
        Path(os.environ[name]).mkdir(parents=True, exist_ok=True)
    for name in ('G6_CLAUDE', 'G6_CODEX'):
        monkeypatch.setenv(name, str(tmp_path / 'missing' / name))
    monkeypatch.setenv('G6_DISABLE_LLM', '1')
    monkeypatch.setenv('G6_MCP_SENSITIVE', 'metaharness')
    from g6.core import host_models
    ordinary = host_models.find_program
    monkeypatch.setattr(host_models, 'find_program',
                        lambda name: None if name in ('codex', 'claude') else ordinary(name))
    # Windows asyncio builds its self-pipe with socketpair's loopback fallback.
    # Permit only that internal pair; all ordinary socket connects remain denied.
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
    assert Path(g6.__file__).resolve().is_relative_to(Path(os.environ['REVIEW_SNAPSHOT']))
