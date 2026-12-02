import os
import shutil
import socket
import stat
import subprocess
from pathlib import Path
from uuid import uuid4

import pytest

REVIEW = Path(__file__).resolve().parents[2] / '.review'


@pytest.fixture(autouse=True)
def offline_only(monkeypatch):
    for key in ('G6_CLAUDE', 'G6_CODEX'):
        monkeypatch.setenv(key, r'C:\nonexistent\g6-no-host.exe')

    def refuse(*args, **kwargs):
        pytest.fail('No network is allowed in this review')
    monkeypatch.setattr(socket.socket, 'connect', refuse)
    monkeypatch.setattr(socket, 'create_connection', refuse)


@pytest.fixture
def files(monkeypatch):
    root = REVIEW / 'files_r2' / uuid4().hex
    root.mkdir(parents=True)
    monkeypatch.setenv('G6_HOME', str(root / 'home'))
    monkeypatch.setenv('G6_WORKFLOW_RECORD', 'on')
    yield root
    for path in [root, *root.rglob('*')]:
        if getattr(os.lstat(path), 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            os.rmdir(path)
    shutil.rmtree(root, ignore_errors=True)


@pytest.fixture
def case_sensitive(files):
    folder = files / 'P'
    folder.mkdir()
    done = subprocess.run(['fsutil.exe', 'file', 'setCaseSensitiveInfo', str(folder), 'enable'],
                          capture_output=True, text=True)
    if done.returncode:
        pytest.skip(f'sandbox-limited: {done.stdout.strip()} {done.stderr.strip()}')
    return folder
