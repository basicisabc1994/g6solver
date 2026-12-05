"""Review-only collection limits and a process guard; no production changes."""
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
REVIEW = ROOT / '.review'


def pytest_collection_modifyitems(config, items):
    selected, excluded = [], []
    for item in items:
        # Do not retry sandbox-stopped temp fixtures or initialize any git repo.
        if {'tmp_path', 'tmp_path_factory', 'tmpdir', 'trial', 'repo', 'parent_round'} & set(item.fixturenames):
            excluded.append(item)
        else:
            selected.append(item)
    items[:] = selected
    config.hook.pytest_deselected(items=excluded)
    folder = Path(os.environ['TMP'])
    (folder / 'selection.json').write_text(json.dumps({
        'selected': [one.nodeid for one in selected],
        'excluded': [one.nodeid for one in excluded],
    }, indent=2), encoding='utf-8')


def pytest_configure(config):
    mutation = os.environ.get('REVIEW_CLARITY_MUTANT')
    if mutation:
        import importlib
        metadata = json.loads(Path(mutation).read_text(encoding='utf-8'))
        module = importlib.import_module(metadata['module'])
        before = {name: value for name, value in vars(module).copy().items()
                  if callable(value) and getattr(value, '__module__', '') == module.__name__}
        source = Path(metadata['path'])
        exec(compile(source.read_text(encoding='utf-8'), str(source), 'exec'), vars(module))
        replacements = {id(value): vars(module)[name] for name, value in before.items()
                        if name in vars(module)}
        for name, loaded in tuple(sys.modules.items()):
            if name.startswith('g6.') and loaded is not None:
                for alias, value in tuple(vars(loaded).items()):
                    if id(value) in replacements:
                        setattr(loaded, alias, replacements[id(value)])


def _audit(event, args):
    if event == 'socket.connect':
        raise RuntimeError('review forbids network connections')
    if event == 'os.mkdir':
        path = Path(args[0]).resolve()
        if not (path.is_relative_to(REVIEW) or path.is_relative_to(ROOT / 'tests' / '_review_clarity1')):
            raise RuntimeError('review forbids writing outside review folders: ' + str(path))
    if event != 'subprocess.Popen':
        return
    executable, argv, *_ = args
    words = subprocess.list2cmdline(argv) if isinstance(argv, (tuple, list)) else str(argv)
    name = Path(str(executable)).name.lower()
    if name in {'codex', 'codex.exe', 'claude', 'claude.exe'}:
        raise RuntimeError('review forbids model host programs')
    if name in {'git', 'git.exe'}:
        allowed = {'show', 'diff', 'status', 'log', 'ls-files', 'ls-tree', 'rev-parse', 'cat-file', 'check-ignore'}
        tokens = list(argv)[1:] if isinstance(argv, (tuple, list)) else words.split()[1:]
        command = next((word for word in tokens if word in allowed | {'init', 'add', 'commit', 'checkout', 'reset', 'clean', 'update-index', 'worktree', 'config'}), None)
        if command not in allowed:
            raise RuntimeError('review forbids git writes: ' + words)


sys.addaudithook(_audit)
