"""Review-only process limits and optional mutation loader."""
import importlib
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
REVIEW = ROOT / '.review'


def _audit(event, args):
    if event in {'socket.connect', 'socket.getaddrinfo'}:
        raise RuntimeError('review forbids network')
    if event == 'open':
        path = args[0]
        if isinstance(path, (str, bytes)):
            if os.fsdecode(path).lower() in {'nul', r'\\.\nul'}:
                return
            p = Path(os.fsdecode(path)).resolve()
            low = str(p).lower().replace('\\', '/')
            if '/.codex/' in low or '/.g6/' in low or p.name == '.env':
                raise RuntimeError('review forbids reading private configuration: ' + str(p))
            flags = args[2]
            if flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC):
                if not (p.is_relative_to(REVIEW) or p.is_relative_to(ROOT / 'tests/_review_clarity2')):
                    raise RuntimeError('review forbids file writes here: ' + str(p))
    if event in {'os.mkdir', 'os.remove', 'os.rmdir', 'os.rename'}:
        p = Path(args[0]).resolve()
        if not (p.is_relative_to(REVIEW) or p.is_relative_to(ROOT / 'tests/_review_clarity2')):
            raise RuntimeError('review forbids mutation here: ' + str(p))
    if event == 'subprocess.Popen':
        executable, argv, *_ = args
        name = Path(str(executable)).name.lower()
        if name in {'codex', 'codex.exe', 'claude', 'claude.exe'}:
            raise RuntimeError('review forbids model hosts')
        if name in {'git', 'git.exe'}:
            tokens = list(argv)[1:] if isinstance(argv, (tuple, list)) else str(argv).split()[1:]
            allowed = {'show', 'diff', 'status', 'log', 'ls-files', 'ls-tree', 'rev-parse', 'cat-file', 'check-ignore'}
            if not tokens or tokens[0] not in allowed:
                raise RuntimeError('review forbids git writes: ' + subprocess.list2cmdline(argv))


sys.addaudithook(_audit)


def pytest_sessionstart(session):
    os.environ['G6_HOME'] = str(REVIEW / 'home')


@pytest.fixture(autouse=True)
def exact_host_environment(no_real_host_program, monkeypatch):
    for name in ('G6_CLAUDE', 'G6_CODEX'):
        monkeypatch.setenv(name, r'C:\nonexistent\g6-no-host.exe')


def pytest_collection_modifyitems(config, items):
    if os.environ.get('REVIEW_NO_TEMP') == '1':
        selected, excluded = [], []
        for item in items:
            (excluded if {'tmp_path', 'tmp_path_factory', 'tmpdir', 'trial', 'repo', 'parent_round'} & set(item.fixturenames)
             else selected).append(item)
        items[:] = selected
        config.hook.pytest_deselected(items=excluded)
    (Path(os.environ['TMP']) / 'selection.json').write_text(json.dumps([i.nodeid for i in items], indent=2), encoding='utf-8')


def pytest_configure(config):
    mutation = os.environ.get('REVIEW_CLARITY_MUTANT')
    if mutation:
        metadata = json.loads(Path(mutation).read_text(encoding='utf-8'))
        module = importlib.import_module(metadata['module'])
        before = {name: value for name, value in vars(module).copy().items()
                  if callable(value) and getattr(value, '__module__', '') == module.__name__}
        source = Path(metadata['path'])
        exec(compile(source.read_text(encoding='utf-8'), str(source), 'exec'), vars(module))
        replacements = {id(value): vars(module)[name] for name, value in before.items() if name in vars(module)}
        for name, loaded in tuple(sys.modules.items()):
            if name.startswith('g6.') and loaded is not None:
                for alias, value in tuple(vars(loaded).items()):
                    if id(value) in replacements:
                        setattr(loaded, alias, replacements[id(value)])
