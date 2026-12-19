"""Review fu2/r1: revision-loaded, offline status-line boundary checks.

Every node gets a hard 45-second process deadline from review_fixtures.
Run with: python tests/_review_wimpfu2r1/run_review.py REV [node]
"""
import argparse
from contextlib import ExitStack
import errno
import json
import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

import pytest

from g6.cli import setup
from g6.cli import _statusline_lock as locks


def seed():
    target = setup._claude_settings()
    target.write_bytes(b'{"statusLine":{"type":"command","command":"echo original"},"number":1.0}')
    return target


def install():
    parser = argparse.ArgumentParser()
    setup.add_arguments(parser)
    messages = []
    setup.statusline(parser.parse_args(['--statusline']), lambda _: 'no', messages.append)
    return ' '.join(messages)


def tree(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob('*')
            if p.is_file() and p.suffix != '.lock'}


def health():
    """Real doctor status-line path; omit unrelated host/provider probes."""
    from g6.cli import doctor
    from g6.core import keys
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
        diagnostic = install()
        return 'now wraps' in diagnostic or 'already installed' in diagnostic, diagnostic
    if operation == 'remove':
        ok = setup.remove_statusline(messages.append) == 0
    elif operation == 'doctor':
        check = health()
        return check.status == 'ok', check.detail + ' ' + check.fix
    else:
        ok = setup.recover_statusline(messages.append)
    return ok, ' '.join(messages)


CRASH_REMOVE = r'''
import os
from pathlib import Path
from g6.cli import setup
target = setup._claude_settings()
ordinary = os.replace
def replace(source, destination):
    if Path(destination) == target:
        os._exit(77)
    return ordinary(source, destination)
os.replace = replace
setup.remove_statusline(lambda _: None)
raise SystemExit(78)
'''


def crashed_remove(target):
    assert 'now wraps' in install()
    result = subprocess.run([sys.executable, '-c', CRASH_REMOVE], capture_output=True,
                            text=True, timeout=15)
    assert result.returncode == 77, result.stdout + result.stderr
    home = Path(os.environ['G6_HOME'])
    journal = setup._statusline_files(target)[1]
    entry = json.loads(journal.read_bytes())
    stage = (home / 'tmp/statusline' if hasattr(setup, '_statusline_temp') else target.parent) / entry['staging']
    assert stage.is_file(), 'real process death did not leave its staging'
    # Only a non-owned key changes after the crash. The owned entry is identical.
    import re
    target.write_bytes(re.sub(rb'"number"\s*:\s*1\.0', b'"number": 1e9999999', target.read_bytes()))
    assert b'1e9999999' in target.read_bytes()
    assert b'1e9999999' in target.read_bytes()
    return home, stage


@pytest.mark.parametrize('operation', ['recover', 'remove', 'doctor', 'install'])
def test_unowned_opaque_number_does_not_block_crash_recovery(operation):
    target = seed()
    home, stage = crashed_remove(target)
    ok, diagnostic = run(operation)
    assert ok, 'unchanged owned entry could not be recovered: ' + diagnostic
    assert b'1e9999999' in target.read_bytes(), 'recovery changed an unowned exact number'
    assert not stage.exists(), 'successful recovery did not retire its own staging'


@pytest.mark.parametrize('operation', ['recover', 'remove', 'doctor', 'install'])
def test_refusing_numeric_recovery_keeps_crash_evidence(operation):
    target = seed()
    home, stage = crashed_remove(target)
    before = tree(home), tree(target.parent)
    ok, diagnostic = run(operation)
    if not ok:
        after = tree(home), tree(target.parent)
        deleted = sorted(set(before[0]) - set(after[0]))
        assert after == before, 'refusing recovery deleted crash evidence ' + repr(deleted) + ': ' + diagnostic
        assert stage.exists()


def test_identity_read_failure_after_build_start_is_directory_changed(monkeypatch):
    from g6._allowance import statusline
    target = seed()
    ordinary_preview = statusline.preview
    ordinary_identity = locks._directory_identity
    built = []
    def preview(*a, **kw):
        made = ordinary_preview(*a, **kw)
        built.append(True)
        return made
    def identity(path):
        if built:
            raise OSError('injected directory handle query failure')
        return ordinary_identity(path)
    monkeypatch.setattr(statusline, 'preview', preview)
    monkeypatch.setattr(locks, '_directory_identity', identity)
    before = tree(target.parent), tree(Path(os.environ['G6_HOME']))
    diagnostic = install()
    assert built
    assert (tree(target.parent), tree(Path(os.environ['G6_HOME']))) == before
    assert 'G6_E_STATUSLINE_DIRECTORY_CHANGED' in diagnostic, diagnostic
    assert 'G6 stopped writing' in diagnostic, diagnostic


def test_cross_volume_refusal_preserves_all_prior_bytes(monkeypatch):
    """Deterministic EXDEV at the documented cross-volume replace boundary."""
    target = seed()
    ordinary = os.replace
    hits = []
    def replace(source, destination):
        if Path(destination) == target:
            hits.append(True)
            raise OSError(errno.EXDEV, 'injected cross-volume atomic-replace refusal')
        return ordinary(source, destination)
    monkeypatch.setattr(os, 'replace', replace)
    home = Path(os.environ['G6_HOME'])
    before = tree(home), tree(target.parent)
    diagnostic = install()
    assert hits and 'G6_E_STATUSLINE_IO' in diagnostic, diagnostic
    after = tree(home), tree(target.parent)
    added = sorted(set(after[0]) - set(before[0]))
    assert after == before, 'refusing cross-volume install added durable files: ' + repr(added)


def test_tmp_junction_out_of_home_has_statusline_code(monkeypatch, tmp_path):
    if not hasattr(setup, '_statusline_temp'):
        pytest.skip('revision predates private staging; this staging path is unused')
    target = seed()
    home = Path(os.environ['G6_HOME'])
    external = tmp_path / 'external-stage'
    external.mkdir()
    (home / 'tmp').mkdir()
    alias = home / 'tmp/statusline'
    if os.name == 'nt':
        result = subprocess.run(['cmd', '/d', '/c', 'mklink', '/J', str(alias), str(external)],
                                capture_output=True, text=True, timeout=8)
        if result.returncode:
            pytest.skip('sandbox stopped junction creation')
    else:
        alias.symlink_to(external, target_is_directory=True)
    assert os.path.samefile(alias, external)
    diagnostic = install()
    assert b'echo original' in target.read_bytes()
    assert not list(external.iterdir())
    assert 'G6_E_STATUSLINE_' in diagnostic, diagnostic


@pytest.mark.parametrize('where', ['stage', 'records'])
def test_staging_resolution_os_error_has_statusline_io_code(monkeypatch, where):
    if where == 'stage' and not hasattr(setup, '_statusline_temp'):
        pytest.skip('revision predates private staging; this staging path is unused')
    target = seed()
    home = Path(os.environ['G6_HOME'])
    ordinary = Path.resolve
    hits = []
    def resolve(path, *a, **kw):
        if ((where == 'stage' and path == home / 'tmp/statusline')
                or (where == 'records' and path.parent == home / 'setup/statusline')):
            hits.append(True)
            raise PermissionError(errno.EACCES, 'injected staging-path query denial')
        return ordinary(path, *a, **kw)
    monkeypatch.setattr(Path, 'resolve', resolve)
    before = tree(home), tree(target.parent)
    diagnostic = install()
    assert hits, 'staging resolution was not reached'
    assert (tree(home), tree(target.parent)) == before
    assert 'G6_E_STATUSLINE_IO' in diagnostic, diagnostic


@pytest.mark.parametrize('location', ['owned', 'unowned'])
@pytest.mark.parametrize('token', ['1e9999999', '1e-9999999', '1e' + '0' * 4500 + '12', '9' * 4500],
                         ids=['huge', 'tiny', 'leading-zero-exponent', 'many-digits'])
def test_unchanged_number_and_reordered_keys_remove_without_crash(location, token):
    target = seed()
    if location == 'owned':
        value = setup._json_loads(target.read_bytes())
        value['statusLine']['opaque'] = setup._json_loads(token)
        target.write_bytes(setup._json_bytes(value))
    else:
        target.write_bytes(target.read_bytes().replace(b'1.0', token.encode()))
    assert 'now wraps' in install()
    value = setup._json_loads(target.read_bytes())
    value['statusLine'] = dict(reversed(list(value['statusLine'].items())))
    target.write_bytes(setup._json_bytes(value))
    messages = []
    assert setup.remove_statusline(messages.append) == 0, ' '.join(messages)
    assert token.encode() in target.read_bytes()


@pytest.mark.parametrize('nesting', ['scalar', 'array', 'object'])
def test_unowned_opaque_number_round_trip_during_recovery(nesting):
    target = seed()
    home, stage = crashed_remove(target)
    if nesting != 'scalar':
        value = setup._json_loads(target.read_bytes())
        value['number'] = [value['number']] if nesting == 'array' else {'n': value['number']}
        target.write_bytes(setup._json_bytes(value))
    ok, diagnostic = run('recover')
    assert ok, diagnostic
    assert b'1e9999999' in target.read_bytes()


@pytest.mark.skipif(os.name != 'nt', reason='Windows real directory rename boundary')
@pytest.mark.parametrize('operation,boundary', [('install', 'settings'), ('remove', 'remove-settings-file'),
                                             ('rollback', 'rollback-settings-file')])
@pytest.mark.parametrize('edge', ['write', 'flush', 'sync'])
def test_real_rename_with_staging_open_is_fenced(monkeypatch, tmp_path, operation, boundary, edge):
    """Exercise the real rename, with none of the archived Windows skips."""
    if not hasattr(setup, '_statusline_temp'):
        pytest.skip('revision still pins Claude config with an open staging handle; retired outcome')
    from regression_core_test_wire_improve_fu_repair3c import exercise_mutation
    exercise_mutation(monkeypatch, tmp_path, operation, boundary, 1, edge, mode='swap')


def test_g6_home_junction_inside_claude_refuses_staging(monkeypatch, tmp_path):
    if not hasattr(setup, '_statusline_temp'):
        pytest.skip('revision predates private staging; this staging path is unused')
    target = seed()
    inside = target.parent / 'g6-state'
    inside.mkdir()
    alias = tmp_path / 'g6-alias'
    if os.name == 'nt':
        result = subprocess.run(['cmd', '/d', '/c', 'mklink', '/J', str(alias), str(inside)],
                                capture_output=True, text=True, timeout=8)
        if result.returncode:
            pytest.skip('sandbox stopped junction creation')
    else:
        alias.symlink_to(inside, target_is_directory=True)
    monkeypatch.setenv('G6_HOME', str(alias))
    original = target.read_bytes()
    diagnostic = install()
    assert 'G6_E_STATUSLINE_UNMANAGED' in diagnostic, diagnostic
    assert target.read_bytes() == original
    assert not list(target.parent.rglob('.g6-settings-*'))


@pytest.mark.parametrize('operation', ['install', 'remove', 'recover', 'doctor'])
def test_unmanaged_owned_number_refusal_includes_changed_and_operator_step(operation):
    target = seed()
    value = setup._json_loads(target.read_bytes())
    value['statusLine']['opaque'] = setup._json_loads('1.0')
    target.write_bytes(setup._json_bytes(value))
    assert 'now wraps' in install()
    target.write_bytes(target.read_bytes().replace(b'"opaque": 1.0', b'"opaque": 1e9999999'))
    before = tree(target.parent), tree(Path(os.environ['G6_HOME']))
    ok, diagnostic = run(operation)
    assert not ok
    assert (tree(target.parent), tree(Path(os.environ['G6_HOME']))) == before
    # Unknown ownership still needs claim B's changed code and a usable step.
    assert 'G6_E_STATUSLINE_CHANGED' in diagnostic, diagnostic
    assert 'Edit statusLine in $CLAUDE_CONFIG_DIR/settings.json by hand' in diagnostic, diagnostic


CRASH_BACKUP = r'''
import os
from pathlib import Path
from g6.cli import setup
from test_review import install
target = setup._claude_settings()
backup = setup._statusline_files(target)[0]
ordinary = os.replace
def replace(source, destination):
    if Path(destination) == backup:
        os._exit(77)
    return ordinary(source, destination)
os.replace = replace
install()
raise SystemExit(78)
'''


def test_unbound_backup_staging_retained_after_successful_recovery():
    """Observation/limit, not a cleanup defect assertion: preserve unbound data."""
    target = seed()
    original = target.read_bytes()
    result = subprocess.run([sys.executable, '-c', CRASH_BACKUP], capture_output=True,
                            text=True, timeout=15)
    assert result.returncode == 77, result.stdout + result.stderr
    home = Path(os.environ['G6_HOME'])
    stage = home / 'tmp/statusline' if hasattr(setup, '_statusline_temp') else home / 'setup/statusline'
    leftovers = {p: p.read_bytes() for p in stage.glob('.g6-settings-*')}
    assert original in leftovers.values(), 'crash did not leave an unbound backup temp'
    messages = []
    assert setup.recover_statusline(messages.append), ' '.join(messages)
    assert target.read_bytes() == original
    assert not setup._statusline_files(target)[1].exists()
    assert all(path.read_bytes() == data for path, data in leftovers.items())
