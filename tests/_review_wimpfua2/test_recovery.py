"""Real process-death migration cuts and Windows filesystem controls (45s/node)."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from g6.cli import setup
from test_installer import args, doctor_check, install, seed


def spelling_receipt():
    from g6._allowance.statusline import preview
    target, original = seed()
    made = preview(original, python=sys.executable, profile='claude', shell='sh', invocation_shell='sh')
    target.write_bytes(made['settings_line'].encode())
    settings = os.path.normcase(str(target.resolve()))
    old = Path(os.environ['G6_HOME']) / 'setup/statusline' / (hashlib.sha256(settings.encode()).hexdigest() + '.json')
    old.parent.mkdir(parents=True, exist_ok=True)
    saved = {'settings': settings, 'original': original['statusLine'],
             'installed': json.loads(made['settings_line'])['statusLine']}
    old.write_bytes(json.dumps(saved).encode())
    old.with_suffix('.backup.json').write_bytes(json.dumps(original).encode())
    old.with_suffix('.generation').write_bytes(b'"old-epoch"')
    return target, original, old


CHILD = r'''
import json, os
from pathlib import Path
from g6.cli import setup
target = setup._claude_settings()
record, _ = setup._statusline_record(target)
backup, journal = setup._statusline_files(target)
source = Path(os.environ['REVIEW_OLD'])
cut, edge = os.environ['REVIEW_CUT'].split(':')
replace, unlink = os.replace, Path.unlink
def die(selected, when):
    if selected and when == edge:
        os._exit(77)
def replaced(src, dst):
    path = Path(dst)
    selected = (cut == 'record' and path == record) or (cut == 'generation' and path == record.with_suffix('.generation'))
    if path == journal:
        selected |= json.loads(Path(src).read_bytes())['state'] == cut
    die(selected, 'before')
    result = replace(src, dst)
    die(selected, 'after')
    return result
def unlinked(path, *a, **kw):
    selected = ((cut == 'source_delete' and path == source)
        or (cut == 'backup_delete' and path == source.with_suffix('.backup.json'))
        or (cut == 'epoch_delete' and path == source.with_suffix('.generation')))
    die(selected, 'before')
    result = unlink(path, *a, **kw)
    die(selected, 'after')
    return result
os.replace, Path.unlink = replaced, unlinked
setup.recover_statusline(print)
'''


@pytest.mark.parametrize('cut', ['migrate_receipt', 'generation', 'record', 'migrate_legacy',
                                  'source_delete', 'backup_delete', 'epoch_delete', 'installed'])
@pytest.mark.parametrize('edge', ['before', 'after'])
@pytest.mark.parametrize('edit', ['none', 'other', 'status'])
@pytest.mark.parametrize('recovery', ['setup', 'doctor'])
def test_spelling_migration_real_crash(monkeypatch, cut, edge, edit, recovery):
    if not hasattr(setup, '_statusline_migrate_spelling'):
        pytest.skip('base predates identity migration')
    target, original, old = spelling_receipt()
    child = subprocess.run([sys.executable, '-c', CHILD], env={**os.environ,
        'REVIEW_OLD': str(old), 'REVIEW_CUT': f'{cut}:{edge}'}, capture_output=True, text=True, timeout=15)
    assert child.returncode == 77, child.stdout + child.stderr
    current = json.loads(target.read_bytes())
    if edit == 'other':
        current['userSaved'] = {'allow': ['Read'], 'color': '\u2603'}
    elif edit == 'status':
        current['statusLine']['command'] = 'echo user after crash'
    target.write_bytes(json.dumps(current).encode())
    before = target.read_bytes()
    said = []
    if recovery == 'setup':
        monkeypatch.setattr(setup, 'STEPS', ())
        code = setup.main(args(), ask=lambda _: 'no', say=said.append)
        ok = code == 0
        diagnostic = ' '.join(said)
    else:
        check = doctor_check(monkeypatch)
        ok = check.status == 'ok'
        diagnostic = check.detail
    assert ok == (edit != 'status'), diagnostic
    assert target.read_bytes() == before, 'recovery must not replay stale settings'
    if edit == 'status':
        assert 'G6_E_STATUSLINE_CHANGED' in diagnostic
        # LEAD NOTE 2026-12-10 (wimp-fu A, ruled (A)/(B) text): a pre-write refusal says "nothing was changed" and names the operator path relative to $CLAUDE_CONFIG_DIR, never absolute.
        assert 'nothing was changed' in diagnostic
        assert 'Edit statusLine in $CLAUDE_CONFIG_DIR/settings.json by hand.' in diagnostic
    else:
        assert not any(p.exists() for p in (old, old.with_suffix('.backup.json'), old.with_suffix('.generation')))
        assert setup.remove_statusline(said.append) == 0, said
        assert json.loads(target.read_bytes()) == {**current, 'statusLine': original['statusLine']}
    assert not list(target.parent.glob('.g6-settings-*'))


@pytest.mark.parametrize('kind', ['junction', 'symlink'])
def test_directory_link_control(monkeypatch, tmp_path, kind):
    target, original = seed()
    alias = tmp_path / 'alias'
    if kind == 'junction':
        if os.name != 'nt':
            pytest.skip('Windows junction')
        child = subprocess.run(['cmd', '/d', '/c', 'mklink', '/J', str(alias), str(target.parent)],
                               capture_output=True, text=True, timeout=10)
        if child.returncode:
            pytest.skip('sandbox stopped junction: ' + child.stdout + child.stderr)
    else:
        try:
            alias.symlink_to(target.parent, target_is_directory=True)
        except OSError as exc:
            pytest.skip('sandbox stopped symlink: ' + str(exc))
    assert os.path.samefile(alias, target.parent)
    install()
    monkeypatch.setenv('CLAUDE_CONFIG_DIR', str(alias))
    assert setup.remove_statusline(lambda _: None) == 0
    assert json.loads(target.read_bytes()) == original


def test_two_live_configs_on_one_volume_control(monkeypatch, tmp_path):
    first, original = seed()
    install()
    first_bytes = first.read_bytes()
    other = tmp_path / 'second'
    other.mkdir()
    monkeypatch.setenv('CLAUDE_CONFIG_DIR', str(other))
    second, _ = seed({'theme': 'second'})
    assert first.stat().st_dev == second.stat().st_dev
    install()
    assert setup._statusline_record(first)[0] != setup._statusline_record(second)[0]
    assert setup.remove_statusline(lambda _: None) == 0
    assert first.read_bytes() == first_bytes
    monkeypatch.setenv('CLAUDE_CONFIG_DIR', str(first.parent))
    assert setup.remove_statusline(lambda _: None) == 0
    assert json.loads(first.read_bytes()) == original


def test_other_directory_spelling_migration_racing_scan_is_harmless(monkeypatch, tmp_path):
    if not hasattr(setup, '_statusline_migrate_spelling'):
        pytest.skip('base predates identity migration')
    first, _, old = spelling_receipt()
    other = tmp_path / 'second'
    other.mkdir()
    monkeypatch.setenv('CLAUDE_CONFIG_DIR', str(other))
    second, _ = seed()
    ordinary = Path.read_bytes
    entered = []
    def racing_read(path):
        if path == old and not entered:
            entered.append(True)
            # This other-directory transaction can finish between scandir and
            # the current process opening its discovered receipt.
            with monkeypatch.context() as patch:
                patch.setenv('CLAUDE_CONFIG_DIR', str(first.parent))
                said = []
                assert setup.recover_statusline(said.append), said
            assert not old.exists()
        return ordinary(path)
    with monkeypatch.context() as patch:
        patch.setattr(Path, 'read_bytes', racing_read)
        said = []
        setup.statusline(args(['--statusline']), lambda _: 'no', said.append)
    assert entered, 'the controlled concurrent migration did not run'
    assert 'now wraps' in ' '.join(said), f'unrelated concurrent receipt migration poisoned installation: {said}'


def test_directory_replacement_under_lock_cannot_corrupt_new_install(monkeypatch, tmp_path):
    target, original = seed()
    ordinary = getattr(setup, '_statusline_begin', None)
    entered = []
    newer = {**original, 'statusLine': {'type': 'command', 'command': 'echo newer user command'}}
    child_code = r'''
import argparse, json, os
from pathlib import Path
from g6.cli import setup
assert setup.recover_statusline(print)
target = setup._claude_settings()
target.write_bytes(os.environ['REVIEW_NEW_SETTINGS'].encode())
parser = argparse.ArgumentParser()
setup.add_arguments(parser)
setup.statusline(parser.parse_args(['--statusline']), lambda _: 'no', print)
'''
    if ordinary is not None:
        # LEAD NOTE 2026-12-10 (wimp A r3c): item 4 aborts at begin; the replacement installs after the abort.
        moved = tmp_path / 'old-directory'
        def tree(folder):
            return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob('*') if p.is_file()}
        snapshots = []

        def replaced_before_begin(path, **fields):
            if not entered:
                entered.append(True)
                path.parent.rename(moved)
                path.parent.mkdir()
                (moved / 'settings.json').rename(path)
                snapshots.append((tree(moved), tree(path.parent)))
            return ordinary(path, **fields)
        said_old = []
        with monkeypatch.context() as patch:
            patch.setattr(setup, '_statusline_begin', replaced_before_begin)
            setup.statusline(args(['--statusline']), lambda _: 'no', said_old.append)
        assert entered and snapshots
        assert 'G6_E_STATUSLINE_DIRECTORY_CHANGED' in ' '.join(said_old), said_old
        # LEAD NOTE 2026-12-10 (wimp A fu2 r1, F4): the refusal names its cause; "G6 stopped writing" replaces "unknown".
        assert 'G6 stopped writing' in ' '.join(said_old), said_old
        assert tree(moved) == snapshots[0][0]
        assert tree(target.parent) == snapshots[0][1]
        child = subprocess.run([sys.executable, '-c', child_code], env={**os.environ,
            'REVIEW_NEW_SETTINGS': json.dumps(newer)}, capture_output=True, text=True, timeout=15)
        assert child.returncode == 0 and 'now wraps' in child.stdout, child.stdout + child.stderr
        said = []
        assert setup.remove_statusline(said.append) == 0, said
        assert json.loads(target.read_bytes()) == newer
        return

    def replaced_directory(path, **fields):
        if not entered:
            entered.append(True)
            # The old identity's lock is already held. Preserve the same settings
            # file, while replacing only its containing directory identity.
            moved = tmp_path / 'old-directory'
            path.parent.rename(moved)
            path.parent.mkdir()
            (moved / 'settings.json').rename(path)
            entry = ordinary(path, **fields)
            child = subprocess.run([sys.executable, '-c', child_code], env={**os.environ,
                'REVIEW_NEW_SETTINGS': json.dumps(newer)}, capture_output=True, text=True, timeout=15)
            assert child.returncode == 0 and 'now wraps' in child.stdout, child.stdout + child.stderr
            return entry
        return ordinary(path, **fields)
    with monkeypatch.context() as patch:
        if ordinary is not None:
            patch.setattr(setup, '_statusline_begin', replaced_directory)
        else:
            # Base has no begin/lock primitive. Apply the same replacement and
            # competing install at its first durable transaction write (backup).
            ordinary_bytes = setup._write_bytes
            backup = setup._statusline_files(target)[0]
            def base_backup(path, data, **kwargs):
                if path == backup and not entered:
                    entered.append(True)
                    moved = tmp_path / 'old-directory'
                    target.parent.rename(moved)
                    target.parent.mkdir()
                    (moved / 'settings.json').rename(target)
                    ordinary_bytes(path, data, **kwargs)
                    child = subprocess.run([sys.executable, '-c', child_code], env={**os.environ,
                        'REVIEW_NEW_SETTINGS': json.dumps(newer)}, capture_output=True, text=True, timeout=15)
                    assert child.returncode == 0 and 'now wraps' in child.stdout, child.stdout + child.stderr
                    return
                return ordinary_bytes(path, data, **kwargs)
            patch.setattr(setup, '_write_bytes', base_backup)
        setup.statusline(args(['--statusline']), lambda _: 'no', lambda _: None)
    assert entered
    said = []
    code = setup.remove_statusline(said.append)
    assert code == 0, f'old-identity lock holder corrupted the newer installation journal: {said}'
    assert json.loads(target.read_bytes()) == newer


@pytest.mark.parametrize('operation', ['install', 'remove'])
def test_same_directory_migration_excludes_competing_setup(monkeypatch, operation):
    if not hasattr(setup, '_statusline_migrate_spelling'):
        pytest.skip('base predates identity migration')
    target, original, old = spelling_receipt()
    ordinary = setup._write_json
    journal = setup._statusline_files(target)[1]
    entered = []
    child_code = r'''
import argparse, os
from g6.cli import setup
p = argparse.ArgumentParser()
setup.add_arguments(p)
if os.environ['REVIEW_OPERATION'] == 'remove':
    setup.remove_statusline(print)
else:
    setup.statusline(p.parse_args(['--statusline']), lambda _: 'no', print)
'''
    def compete(path, value):
        ordinary(path, value)
        if path == journal and not entered:
            entered.append(True)
            before = {p: p.read_bytes() for p in journal.parent.iterdir() if p.suffix != '.lock'}
            settings = target.read_bytes()
            child = subprocess.run([sys.executable, '-c', child_code], env={**os.environ,
                'REVIEW_OPERATION': operation}, capture_output=True, text=True, timeout=15)
            assert child.returncode == 0, child.stdout + child.stderr
            assert 'lock is busy' in child.stdout, child.stdout
            assert target.read_bytes() == settings
            assert {p: p.read_bytes() for p in journal.parent.iterdir() if p.suffix != '.lock'} == before
    with monkeypatch.context() as patch:
        patch.setattr(setup, '_write_json', compete)
        said = []
        assert setup.recover_statusline(said.append), said
    assert entered and not old.exists()
    assert setup.remove_statusline(lambda _: None) == 0
    assert json.loads(target.read_bytes()) == original


@pytest.mark.parametrize('at', list(range(1, 41)))
@pytest.mark.parametrize('operation', ['install', 'remove'])
def test_transient_identity_read_failure_does_not_corrupt(monkeypatch, at, operation):
    if not hasattr(setup, '_statusline_migrate_spelling'):
        pytest.skip('base predates directory identity')
    from g6.cli import _statusline_lock as locks
    target, original = seed()
    if operation == 'remove':
        install()
    ordinary = locks._directory_identity
    calls = []
    def fail_once(path):
        calls.append(path)
        if len(calls) == at:
            raise OSError('review identity fault')
        return ordinary(path)
    with monkeypatch.context() as patch:
        patch.setattr(locks, '_directory_identity', fail_once)
        said = []
        if operation == 'install':
            setup.statusline(args(['--statusline']), lambda _: 'no', said.append)
        else:
            setup.remove_statusline(said.append)
    said = []
    assert setup.recover_statusline(said.append), said
    assert setup.remove_statusline(said.append) == 0, said
    assert json.loads(target.read_bytes()) == original
    assert not list(target.parent.glob('.g6-settings-*'))


@pytest.mark.parametrize('code', ['G6_E_STATUSLINE_CHANGED', 'G6_E_STATUSLINE_IDENTITY', 'G6_E_STATUSLINE_UNMANAGED'])
def test_refusal_inventory_control(code):
    from g6.core import refusals
    row = refusals.resolve(code)
    assert row.declared and row.fix_by == 'person'
    assert refusals.LAYERS[code][1] == 'cli'
    assert row.words


@pytest.mark.parametrize('value', ['NaN', 'Infinity', '-Infinity'])
def test_nonstandard_number_edit_refuses_control(value):
    target, original = seed()
    original['statusLine']['padding'] = 0
    target.write_bytes(json.dumps(original).encode())
    install()
    current = json.loads(target.read_bytes())
    current['statusLine']['padding'] = '__NUMBER__'
    changed = json.dumps(current).replace('"__NUMBER__"', value).encode()
    target.write_bytes(changed)
    said = []
    assert setup.remove_statusline(said.append) == 2
    assert 'G6_E_STATUSLINE_CHANGED' in ' '.join(said)
    assert target.read_bytes() == changed


def test_duplicate_key_effective_value_control():
    target, original = seed()
    original['statusLine']['padding'] = 0
    target.write_bytes(json.dumps(original).encode())
    install()
    payload = target.read_bytes().replace(b'"padding": 0', b'"padding": 0, "padding": false')
    assert payload != target.read_bytes()
    target.write_bytes(payload)
    said = []
    assert setup.remove_statusline(said.append) == 2
    assert 'G6_E_STATUSLINE_CHANGED' in ' '.join(said)
    assert target.read_bytes() == payload
