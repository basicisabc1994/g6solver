"""Review 3: identity fence during the repair's new recovery rollback; lock and staging after refusals."""
import json
import os
from pathlib import Path
import shutil

import pytest

from g6.cli import setup
from g6.cli import _statusline_lock as locks
from r3_common import ORIGINAL, allowance, child, run, seed, state, tree

PRIOR_ALLOWANCE = b'{ "profiles": {"other": "keep"}, "n": -0 }\n'

DEAD_INSTALL = r'''
import os
from pathlib import Path
from r3_common import install
allowance = Path(os.environ['G6_HOME']) / 'allowances' / 'settings.json'
ordinary = os.replace
def replace(source, destination):
    result = ordinary(source, destination)
    if Path(destination) == allowance:
        os._exit(77)
    return result
os.replace = replace
install()
raise SystemExit(78)
'''


def dead_install():
    target = seed()
    record, _ = setup._statusline_record(target)
    record.parent.mkdir(parents=True, exist_ok=True)
    record.with_suffix('.generation').write_bytes(b'"prior generation"\n')
    allowance().parent.mkdir(parents=True, exist_ok=True)
    allowance().write_bytes(PRIOR_ALLOWANCE)
    before = tree(state()), target.read_bytes()
    result = child(DEAD_INSTALL)
    assert result.returncode == 77, result.stderr.decode(errors='replace')[-2000:]
    return target, before


def locks_left():
    return [p.name for p in state().rglob('*.lock')]


@pytest.mark.parametrize('flip', ['replaced', 'unreadable', 'renamed'])
@pytest.mark.parametrize('cut', ['intent', 'backup', 'allowance'])
@pytest.mark.parametrize('door', ['recover', 'doctor', 'remove'])
def test_identity_change_during_recovery_rollback_stops_writes_and_resumes(monkeypatch, door, cut, flip):
    target, before = dead_install()
    record, _ = setup._statusline_record(target)
    backup, journal = setup._statusline_files(target)
    identity = locks.directory_identity(target)
    config = target.parent
    moved = config.with_name(config.name + '-moved')
    flipped = []
    ordinary_identity = locks._directory_identity
    ordinary_replace, ordinary_unlink = os.replace, Path.unlink

    def read_identity(directory):
        if flipped and flip != 'renamed':
            if flip == 'unreadable':
                raise OSError('injected identity query failure')
            return identity[0], identity[1] + 1
        return ordinary_identity(directory)

    def trip():
        if flip == 'renamed':
            os.rename(config, moved)
            config.mkdir()
            (config / 'settings.json').write_bytes(ORIGINAL.replace(b'1.0', b'2.0'))
        flipped.append(tree(state()))

    def replace(source, destination):
        data = Path(source).read_bytes()
        result = ordinary_replace(source, destination)
        if not flipped:
            if cut == 'intent' and Path(destination) == journal and json.loads(data).get('operation') == 'rollback':
                trip()
            elif cut == 'allowance' and Path(destination) == allowance():
                trip()
        return result

    def unlink(path, *args, **kwargs):
        result = ordinary_unlink(path, *args, **kwargs)
        if not flipped and cut == 'backup' and path == backup:
            trip()
        return result
    with monkeypatch.context() as fault:
        fault.setattr(locks, '_directory_identity', read_identity)
        fault.setattr(os, 'replace', replace)
        fault.setattr(Path, 'unlink', unlink)
        ok, diagnostic = run(door)
    assert flipped, 'the cut was not reached'
    assert not ok, diagnostic
    assert 'G6_E_STATUSLINE_DIRECTORY_CHANGED' in diagnostic, diagnostic
    assert 'G6 stopped writing' in diagnostic, diagnostic
    assert tree(state()) == flipped[0], 'G6 wrote after the identity changed'
    assert not locks_left(), locks_left()
    if flip == 'renamed':
        assert (config / 'settings.json').read_bytes() == ORIGINAL.replace(b'1.0', b'2.0')
        shutil.rmtree(config)
        os.rename(moved, config)
    ok, diagnostic = run('recover')
    assert ok, diagnostic
    assert (tree(state()), target.read_bytes()) == before, 'the resumed rollback did not reach pre-install'


HOLD_LOCK = r'''
import os, sys, time
from pathlib import Path
from g6.cli import setup
from g6.cli._statusline_lock import settings_lock
target = setup._claude_settings()
flag = Path(os.environ['R3_FLAG'])
with settings_lock(target):
    flag.write_text('held')
    deadline = time.time() + 20
    while flag.exists() and time.time() < deadline:
        time.sleep(0.05)
'''


@pytest.mark.parametrize('door', ['recover', 'doctor', 'remove', 'install'])
def test_concurrent_holder_gives_busy_and_no_change_during_dead_install_recovery(tmp_path, door):
    import subprocess
    import sys
    import time
    target, before = dead_install()
    crashed = tree(state()), target.read_bytes()
    flag = tmp_path / 'flag'
    holder = subprocess.Popen([sys.executable, '-X', 'utf8', '-B', '-c', HOLD_LOCK],
                              env={**os.environ, 'R3_FLAG': str(flag)})
    try:
        deadline = time.time() + 20
        while not flag.exists() and time.time() < deadline:
            time.sleep(0.05)
        assert flag.exists(), 'holder never took the lock'
        ok, diagnostic = run(door)
        assert not ok, diagnostic
        assert 'G6_E_STATUSLINE_BUSY' in diagnostic, diagnostic
        assert (tree(state()), target.read_bytes()) == crashed
    finally:
        flag.unlink(missing_ok=True)
        holder.wait(timeout=30)
    ok, diagnostic = run('recover')
    assert ok, diagnostic
    assert (tree(state()), target.read_bytes()) == before
