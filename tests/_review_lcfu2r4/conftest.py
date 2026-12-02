import os
import shutil
import socket
import stat
from pathlib import Path
from uuid import uuid4

import pytest

REVIEW = Path(__file__).resolve().parents[2] / '.review'


@pytest.fixture(autouse=True)
def offline_only(monkeypatch):
    for key in ('G6_CLAUDE', 'G6_CODEX'):
        monkeypatch.setenv(key, r'C:\nonexistent\g6-no-host.exe')

    connect = socket.socket.connect

    def loopback_only(self, address, *args, **kwargs):
        # asyncio's self-pipe on Windows is a loopback socket pair; nothing else may connect
        if not (isinstance(address, tuple) and address[0] in ('127.0.0.1', '::1')):
            pytest.fail('No network is allowed in this review')
        return connect(self, address, *args, **kwargs)

    def refuse(*args, **kwargs):
        pytest.fail('No network is allowed in this review')
    monkeypatch.setattr(socket.socket, 'connect', loopback_only)
    monkeypatch.setattr(socket, 'create_connection', refuse)


@pytest.fixture
def files(monkeypatch):
    root = REVIEW / 'files_r4' / uuid4().hex
    root.mkdir(parents=True)
    monkeypatch.setenv('G6_HOME', str(root / 'home'))
    monkeypatch.setenv('G6_WORKFLOW_RECORD', 'on')
    yield root
    for path in [root, *root.rglob('*')]:
        if getattr(os.lstat(path), 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            os.rmdir(path)
    for path in root.rglob('*'):
        try:
            os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
        except OSError:
            pass
    shutil.rmtree(root, ignore_errors=True)
