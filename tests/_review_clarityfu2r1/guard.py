"""Enforce this review's filesystem, network and process restrictions."""
import os
from pathlib import Path
import subprocess
import sys
import pytest

ROOT = Path(__file__).resolve().parents[2]
ALLOWED = (ROOT / '.review', ROOT / 'tests/_review_clarityfu2r1')

def audit(event, args):
    if event in ('socket.connect', 'socket.getaddrinfo'):
        raise RuntimeError('review forbids network')
    if event == 'open' and isinstance(args[0], (str, bytes)):
        value = os.fsdecode(args[0])
        if value.lower() in ('nul', r'\\.\nul'):
            return
        path = Path(value).resolve()
        low = path.as_posix().lower()
        if '/.codex/' in low or '/.g6/' in low or path.name == '.env':
            raise RuntimeError('review forbids private configuration: ' + str(path))
        if args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC):
            if not any(path.is_relative_to(p) for p in ALLOWED):
                raise RuntimeError('review forbids write: ' + str(path))
    if event in ('os.mkdir', 'os.remove', 'os.rmdir', 'os.rename'):
        for value in args[:2] if event == 'os.rename' else args[:1]:
            path = Path(value).resolve()
            if not any(path.is_relative_to(p) for p in ALLOWED):
                raise RuntimeError('review forbids mutation: ' + str(path))
    if event == 'subprocess.Popen':
        executable, argv, *_ = args
        tokens = list(argv) if isinstance(argv, (list, tuple)) else str(argv).split()
        name = Path(str(executable)).name.lower()
        if name in ('claude', 'claude.exe', 'codex', 'codex.exe'):
            raise RuntimeError('review forbids model hosts')
        if name in ('git', 'git.exe') and (len(tokens) < 2 or tokens[1] not in (
                'show', 'diff', 'status', 'log', 'ls-files', 'ls-tree', 'rev-parse', 'cat-file', 'check-ignore')):
            raise RuntimeError('review forbids git writes: ' + subprocess.list2cmdline(tokens))

sys.addaudithook(audit)

def pytest_sessionstart(session):
    os.environ['G6_HOME'] = str(ROOT / '.review/home')

@pytest.fixture(autouse=True)
def exact_environment(no_real_host_program, monkeypatch):
    monkeypatch.setenv('G6_HOME', str(ROOT / '.review/home'))
    for name in ('G6_CLAUDE', 'G6_CODEX'):
        monkeypatch.setenv(name, r'C:\nonexistent\g6-no-host.exe')
    monkeypatch.setenv('G6_DISABLE_LLM', '1')
