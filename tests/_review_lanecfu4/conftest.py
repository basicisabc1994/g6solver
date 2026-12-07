import os
import socket
import subprocess
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest


@pytest.fixture(autouse=True)
def offline_only(monkeypatch):
    assert os.environ['G6_DISABLE_LLM'] == '1'
    for key in ('G6_CLAUDE', 'G6_CODEX'):
        monkeypatch.setenv(key, r'C:\nonexistent\g6-no-host.exe')

    def refuse(*args, **kwargs):
        pytest.fail('No network is allowed in this review')
    monkeypatch.setattr(socket.socket, 'connect', refuse)
    monkeypatch.setattr(socket, 'create_connection', refuse)


@pytest.fixture
def real_files():
    # Ordinary directories under the tree's .review folder; no ACL change.
    root = Path(__file__).resolve().parents[2] / '.review' / 'files4' / uuid4().hex
    root.mkdir(parents=True)
    return root


@pytest.fixture
def case_sensitive(real_files):
    """An empty folder with the per-folder case-sensitive flag (no admin, no ACL change), or a skip."""
    folder = real_files / 'P'
    folder.mkdir()
    done = subprocess.run(['fsutil.exe', 'file', 'setCaseSensitiveInfo', str(folder), 'enable'],
                          capture_output=True, text=True)
    if done.returncode:
        pytest.skip(f'case-sensitive flag unavailable: {done.stdout.strip()} {done.stderr.strip()}')
    return folder


@pytest.fixture
def transport(monkeypatch):
    """A cloud recipient that records what reaches it; grants are model_inputs and the named roots only."""
    from g6.core import cloud_consent as cloud, consent_callers
    from g6.core.llm import FakeLLM

    def make(granted_roots, provider='endpoint:' + 'a' * 64):
        caller = FakeLLM(default='{"value":["0"]}')
        destination = consent_callers.destination
        monkeypatch.setattr(consent_callers, 'destination', lambda c:
                            SimpleNamespace(local=False, provider=provider) if c is caller else destination(c))
        grants = {'model_inputs', *(cloud.repository_source(r) for r in granted_roots)}
        monkeypatch.setattr(cloud, 'is_granted',
                            lambda source, recipient: source in grants and recipient == provider)
        sent = []

        def complete(system, user, **kwargs):
            sent.append(user)
            return '{"value":["0"]}'
        monkeypatch.setattr(consent_callers, 'guard', lambda c: SimpleNamespace(complete=complete))
        return caller, sent
    return make


@pytest.fixture
def junction():
    """Create real junctions; every one still standing is removed with os.rmdir on the link."""
    import _winapi
    made = []

    def make(link, target):
        try:
            _winapi.CreateJunction(str(target), str(link))
        except OSError as error:
            pytest.skip(f'sandbox-limited: {error}')
        made.append(Path(link))
    yield make
    for link in made:
        if link.is_junction():
            os.rmdir(link)
