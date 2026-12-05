import os
import shutil
import socket
import stat
import subprocess
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest

REVIEW = Path(__file__).resolve().parents[2] / '.review'


@pytest.fixture(autouse=True)
def offline_only(monkeypatch):
    for key in ('G6_CLAUDE', 'G6_CODEX'):
        monkeypatch.setenv(key, r'C:\nonexistent\g6-no-host.exe')
    monkeypatch.setenv('G6_HOME', str(REVIEW / 'home'))

    def refuse(*args, **kwargs):
        pytest.fail('No network is allowed in this review')
    monkeypatch.setattr(socket.socket, 'connect', refuse)
    monkeypatch.setattr(socket, 'create_connection', refuse)


@pytest.fixture
def real_files():
    root = REVIEW / 'files_r1' / uuid4().hex
    root.mkdir(parents=True)
    yield root
    for path in [root, *root.rglob('*')]:
        if getattr(os.lstat(path), 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            os.rmdir(path)
    shutil.rmtree(root, ignore_errors=True)


@pytest.fixture
def case_sensitive(real_files):
    folder = real_files / 'P'
    folder.mkdir()
    done = subprocess.run(['fsutil.exe', 'file', 'setCaseSensitiveInfo', str(folder), 'enable'],
                          capture_output=True, text=True)
    if done.returncode:
        pytest.skip(f'case-sensitive flag unavailable: {done.stdout.strip()} {done.stderr.strip()}')
    return folder


@pytest.fixture
def transport(monkeypatch):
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
