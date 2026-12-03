import os
import socket
from pathlib import Path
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
    # Ordinary directories under the review area, with no pytest owner/ACL changes.
    root = Path(__file__).resolve().parents[2] / '.review' / 'files3' / uuid4().hex
    root.mkdir(parents=True)
    return root
