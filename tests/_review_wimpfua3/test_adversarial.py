"""Follow-up 3: offline revision-loaded adversarial status-line probes."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from g6.cli import setup


def args():
    parser = argparse.ArgumentParser()
    setup.add_arguments(parser)
    return parser.parse_args(['--statusline'])


def seed():
    target = setup._claude_settings()
    original = b'{"statusLine":{"type":"command","command":"echo original"},"theme":"dark"}'
    target.write_bytes(original)
    return target, original


def install():
    messages = []
    setup.statusline(args(), lambda _: 'no', messages.append)
    assert 'now wraps' in ' '.join(messages), messages


def health():
    """Run the real doctor recovery path, stubbing unrelated probes only."""
    from g6.cli import doctor
    from g6.core import keys
    from unittest.mock import patch
    from contextlib import ExitStack
    with ExitStack() as stack:
        for name in ('_python', '_package', '_home', '_sqlite', '_keys', '_model',
                     '_isolation', '_names', '_codex_hook', '_patch_review'):
            stack.enter_context(patch.object(doctor, name, lambda *a, **kw: doctor.Check('fixture', 'ok', 'fixture')))
        for name in ('_extras', '_components'):
            stack.enter_context(patch.object(doctor, name, lambda: []))
        stack.enter_context(patch.object(doctor, '_confined_git', lambda: None))
        stack.enter_context(patch.object(keys, 'read', lambda: {}))
        return next(c for c in doctor.run_checks(env={}) if c.name == 'status line')


def run(operation):
    messages = []
    if operation == 'install':
        setup.statusline(args(), lambda _: 'no', messages.append)
    elif operation == 'remove':
        setup.remove_statusline(messages.append)
    elif operation == 'recover':
        setup.recover_statusline(messages.append)
    else:
        check = health()
        messages.extend([check.detail, check.fix])
    return ' '.join(messages)


def tree(root):
    return {p.relative_to(root).as_posix(): p.read_bytes()
            for p in root.rglob('*') if p.is_file() and p.suffix != '.lock'}


def durable_state(root):
    result = {}
    for path in [root, *root.rglob('*')]:
        if path.suffix == '.lock':
            continue  # the first process deliberately holds the Windows lock open
        info = path.stat()
        result[path.relative_to(root).as_posix()] = (
            info.st_dev, info.st_ino, info.st_mtime_ns, info.st_mode,
            path.read_bytes() if path.is_file() else None)
    return result


HOLDER = r'''
import os, sys, time
from pathlib import Path
from g6.cli import setup
from test_adversarial import run
real = setup._write_json
entered = False
def write(path, value):
    global entered
    real(path, value)
    if not entered and path.name.endswith('.journal.json'):
        entered = True
        print('HELD', flush=True)
        # Parent communicates release on stdin; outer process has a hard deadline.
        sys.stdin.readline()
setup._write_json = write
run(os.environ['REVIEW_OPERATION'])
assert entered, 'holder never acquired lock at a journal write'
'''


def legacy_seed(target, original):
    from g6._allowance.statusline import preview
    made = preview(json.loads(original), python=sys.executable, profile='claude', shell='sh', invocation_shell='sh')
    target.write_bytes(made['settings_line'].encode())
    spelling = os.path.normcase(str(target.resolve()))
    old = Path(os.environ['G6_HOME']) / 'setup/statusline' / (hashlib.sha256(spelling.encode()).hexdigest() + '.json')
    old.parent.mkdir(parents=True, exist_ok=True)
    old.write_text(json.dumps({'settings': spelling, 'original': json.loads(original)['statusLine'],
                              'installed': json.loads(made['settings_line'])['statusLine']}), encoding='utf-8')
    old.with_suffix('.backup.json').write_bytes(original)
    return old


@pytest.mark.parametrize('holder', ['install', 'remove', 'recover', 'doctor'])
@pytest.mark.parametrize('contender', ['install', 'remove', 'recover', 'doctor'])
@pytest.mark.parametrize('assertion', ['preservation', 'diagnostic'])
def test_real_process_contention(holder, contender, assertion):
    target, original = seed()
    if holder == 'remove':
        install()
    elif holder in ('recover', 'doctor'):
        legacy_seed(target, original)
    # restated (lead ruling, repair 2): child imports need the review module under pytest importlib mode
    child_env = {**os.environ, 'PYTHONPATH': os.pathsep.join(
        [str(Path(__file__).resolve().parent), os.environ.get('PYTHONPATH', '')])}
    child = subprocess.Popen([sys.executable, '-c', HOLDER], env={**child_env, 'REVIEW_OPERATION': holder},
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        assert child.stdout.readline().strip() == 'HELD'
        before_settings = durable_state(target.parent)
        before_evidence = durable_state(Path(os.environ['G6_HOME']))
        result = subprocess.run([sys.executable, '-c',
            'from test_adversarial import run; import os; print(run(os.environ["REVIEW_OPERATION"]))'],
            env={**child_env, 'REVIEW_OPERATION': contender}, capture_output=True, text=True, timeout=12)
        assert result.returncode == 0, result.stderr
        assert durable_state(target.parent) == before_settings, 'contender changed settings or staging'
        assert durable_state(Path(os.environ['G6_HOME'])) == before_evidence, 'contender changed receipts/journal/backups'
        if assertion == 'diagnostic':
            assert 'lock is busy' in result.stdout.lower(), result.stdout
            assert 'G6_E_STATUSLINE_IO' not in result.stdout, result.stdout
            assert 'unknown' not in result.stdout.lower(), result.stdout
    finally:
        child.communicate('\n', timeout=12)
        if child.poll() is None:
            child.kill()


@pytest.mark.parametrize('operation', ['install', 'remove'])
def test_nothing_staged_in_claude_config(monkeypatch, operation):
    target, _ = seed()
    if operation == 'remove':
        install()
    ordinary = os.replace
    staged = []
    def replace(source, destination):
        if Path(destination) == target:
            staged.append(Path(source).parent == target.parent and Path(source).exists())
        return ordinary(source, destination)
    monkeypatch.setattr(os, 'replace', replace)
    run(operation)
    assert staged and not any(staged), 'settings replacement stages full user JSON inside Claude config directory'


@pytest.mark.parametrize('operation', ['install', 'remove', 'recover', 'doctor'])
def test_prewrite_directory_replacement_text(monkeypatch, tmp_path, operation):
    if not hasattr(setup, '_statusline_mutate'):
        pytest.skip('base predates directory guards')
    target, original = seed()
    if operation == 'remove':
        install()
    elif operation in ('recover', 'doctor'):
        legacy_seed(target, original)
    ordinary = setup._statusline_begin
    snapshots = []
    held = tmp_path / 'retired'
    def begin(path, **fields):
        path.parent.rename(held)
        path.parent.mkdir()
        path.write_bytes(original)
        snapshots.append((tree(held), tree(path.parent), tree(Path(os.environ['G6_HOME']))))
        return ordinary(path, **fields)
    monkeypatch.setattr(setup, '_statusline_begin', begin)
    diagnostic = run(operation)
    assert snapshots
    assert tree(held) == snapshots[0][0]
    assert tree(target.parent) == snapshots[0][1]
    assert tree(Path(os.environ['G6_HOME'])) == snapshots[0][2]
    assert 'G6_E_STATUSLINE_DIRECTORY_CHANGED' in diagnostic, diagnostic
    assert 'nothing was changed' in diagnostic, diagnostic
    assert 'unknown' not in diagnostic.lower(), diagnostic


def test_replacement_during_build_cannot_inherit_transaction(monkeypatch, tmp_path):
    """The starting generation belongs to a directory, even when both epochs are empty."""
    from g6._allowance import statusline
    target, _ = seed()
    from g6.cli import _statusline_lock as locks
    before_identity = locks.directory_key(target)
    ordinary = statusline.preview
    snapshots = []
    moved = tmp_path / 'retired'
    def preview(*a, **kw):
        made = ordinary(*a, **kw)
        target.parent.rename(moved)
        target.parent.mkdir()
        # Keep the original settings inode, bytes and mode: only its directory changes.
        (moved / target.name).rename(target)
        assert locks.directory_key(target) != before_identity
        snapshots.append((tree(target.parent), tree(Path(os.environ['G6_HOME']))))
        return made
    monkeypatch.setattr(statusline, 'preview', preview)
    diagnostic = run('install')
    assert snapshots
    assert tree(target.parent) == snapshots[0][0], 'old builder installed into a replacement directory'
    assert tree(Path(os.environ['G6_HOME'])) == snapshots[0][1], 'old builder wrote replacement identity evidence'
    assert 'G6_E_STATUSLINE_DIRECTORY_CHANGED' in diagnostic, diagnostic


def make_junction(alias, destination):
    result = subprocess.run(['cmd', '/d', '/c', 'mklink', '/J', str(alias), str(destination)],
                            capture_output=True, text=True, timeout=8)
    if result.returncode:
        pytest.skip('sandbox stopped junction creation: ' + result.stdout + result.stderr)
    assert os.path.samefile(alias, destination)


@pytest.mark.skipif(os.name != 'nt', reason='Windows junction control')
def test_junction_alias_uses_same_receipt(monkeypatch, tmp_path):
    target, original = seed()
    alias = tmp_path / 'alias'
    make_junction(alias, target.parent)
    install()
    monkeypatch.setenv('CLAUDE_CONFIG_DIR', str(alias))
    assert setup.remove_statusline(lambda _: None) == 0
    assert json.loads(target.read_bytes()) == json.loads(original)


@pytest.mark.skipif(os.name != 'nt', reason='Windows junction control')
def test_junction_retarget_before_begin_writes_nothing(monkeypatch, tmp_path):
    if not hasattr(setup, '_statusline_mutate'):
        pytest.skip('base predates identity guards')
    target, original = seed()
    other = tmp_path / 'independent'
    other.mkdir()
    (other / 'settings.json').write_bytes(original)
    alias = tmp_path / 'alias'
    make_junction(alias, target.parent)
    monkeypatch.setenv('CLAUDE_CONFIG_DIR', str(alias))
    ordinary = setup._statusline_begin
    snapshots = []
    def begin(path, **fields):
        os.rmdir(alias)
        make_junction(alias, other)
        snapshots.append((tree(target.parent), tree(other), tree(Path(os.environ['G6_HOME']))))
        return ordinary(path, **fields)
    monkeypatch.setattr(setup, '_statusline_begin', begin)
    diagnostic = run('install')
    assert snapshots
    assert 'G6_E_STATUSLINE_DIRECTORY_CHANGED' in diagnostic, diagnostic
    assert tree(target.parent) == snapshots[0][0]
    assert tree(other) == snapshots[0][1]
    assert tree(Path(os.environ['G6_HOME'])) == snapshots[0][2]


def test_valid_json_large_exponent_round_trip():
    target, _ = seed()
    # JSON grammar has no exponent-length cap; this is a small settings file.
    token = b'1e' + b'9' * 4400
    target.write_bytes(b'{"statusLine":{"type":"command","command":"echo original","padding":' + token + b'},"theme":"dark"}')
    install()
    assert token in target.read_bytes()
    messages = []
    assert setup.remove_statusline(messages.append) == 0, messages
    assert token in target.read_bytes()


@pytest.mark.parametrize('operation', ['install', 'remove', 'recover', 'doctor'])
@pytest.mark.parametrize('refusal', ['changed', 'unmanaged'])
def test_prewrite_refusal_never_says_unknown(operation, refusal):
    target, _ = seed()
    install()
    if refusal == 'changed':
        value = json.loads(target.read_bytes())
        value['statusLine']['command'] = 'echo edited by user'
        target.write_text(json.dumps(value), encoding='utf-8')
    else:
        setup._statusline_record(target)[0].unlink()
        setup._statusline_files(target)[1].unlink()
    before = (tree(target.parent), tree(Path(os.environ['G6_HOME'])))
    diagnostic = run(operation)
    assert tree(target.parent) == before[0]
    assert tree(Path(os.environ['G6_HOME'])) == before[1]
    assert 'G6_E_STATUSLINE_CHANGED' in diagnostic, diagnostic
    assert 'nothing was changed' in diagnostic, diagnostic
    assert 'unknown' not in diagnostic.lower(), diagnostic


@pytest.mark.parametrize('operation', ['install', 'remove', 'recover', 'doctor'])
@pytest.mark.parametrize('action_name', ['mkdir', 'mkstemp', 'write', 'flush', 'fsync', 'replace'])
def test_identity_read_failure_at_mutation_type(monkeypatch, operation, action_name):
    if not hasattr(setup, '_statusline_mutate'):
        pytest.skip('base predates mutation guards')
    from g6.cli import _statusline_lock as locks
    target, original = seed()
    if operation == 'remove':
        install()
    elif operation in ('recover', 'doctor'):
        legacy_seed(target, original)
    ordinary, identity = setup._statusline_mutate, locks._directory_identity
    snapshots = []
    def mutate(action, *a, **kw):
        if action.__name__ == action_name and not snapshots:
            snapshots.append((tree(target.parent), tree(Path(os.environ['G6_HOME']))))
        return ordinary(action, *a, **kw)
    def read_identity(path):
        if snapshots:
            raise OSError('injected directory identity read failure')
        return identity(path)
    monkeypatch.setattr(setup, '_statusline_mutate', mutate)
    monkeypatch.setattr(locks, '_directory_identity', read_identity)
    diagnostic = run(operation)
    assert snapshots, 'mutation type not reached'
    assert 'G6_E_STATUSLINE_DIRECTORY_CHANGED' in diagnostic, diagnostic
    assert tree(target.parent) == snapshots[0][0]
    assert tree(Path(os.environ['G6_HOME'])) == snapshots[0][1]
