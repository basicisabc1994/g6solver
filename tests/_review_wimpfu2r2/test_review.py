"""Independent r2 probes. Every node has a hard 45-second process deadline."""
import argparse
from contextlib import contextmanager, ExitStack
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


def seed(extra=b'"foreign":1.0'):
    target = setup._claude_settings()
    target.write_bytes(b'{"statusLine":{"type":"command","command":"echo original"},' + extra + b'}')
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
        text = install()
        return 'now wraps' in text or 'already installed' in text, text
    if operation == 'remove':
        ok = setup.remove_statusline(messages.append) == 0
    elif operation == 'doctor':
        check = health()
        return check.status == 'ok', check.detail + ' ' + check.fix
    else:
        ok = setup.recover_statusline(messages.append)
    return ok, ' '.join(messages)


def crash_remove():
    code = '''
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
    result = subprocess.run([sys.executable, '-c', code], capture_output=True, timeout=15)
    assert result.returncode == 77, result.stderr.decode(errors='replace')


def strict(data):
    def reject(value):
        raise ValueError('non-strict JSON constant: ' + value)
    return json.loads(data, parse_int=str, parse_float=str, parse_constant=reject)


@pytest.mark.parametrize('operation', ['install', 'remove', 'recover', 'doctor'])
@pytest.mark.parametrize('extra', [br'"foreign":"\ud800"', br'"\udfff":{"nested":1E+400}'], ids=['value', 'key'])
def test_foreign_escaped_surrogate_does_not_block_owned_operation(operation, extra):
    target = seed()
    if operation != 'install':
        assert 'now wraps' in install()
        if operation in ('recover', 'doctor'):
            crash_remove()
        current = target.read_bytes()
        target.write_bytes(current.replace(b'"foreign": 1.0', extra))
    else:
        target = seed(extra)
    expected = strict(target.read_bytes())
    ok, diagnostic = run(operation)
    assert ok, 'foreign escaped surrogate blocked owned operation: ' + diagnostic
    after = strict(target.read_bytes())
    assert {k: v for k, v in after.items() if k != 'statusLine'} == {k: v for k, v in expected.items() if k != 'statusLine'}


@pytest.mark.parametrize('operation', ['install', 'remove', 'recover', 'doctor'])
def test_duplicate_foreign_numbers_keep_every_token(operation):
    extra = b'"foreign":1E+400,"foreign":-0'
    target = seed(extra if operation == 'install' else b'"foreign":1.0')
    if operation != 'install':
        assert 'now wraps' in install()
        if operation in ('recover', 'doctor'):
            crash_remove()
        import re
        target.write_bytes(re.sub(rb'"foreign"\s*:\s*1\.0', lambda _: extra, target.read_bytes()))
        assert extra in target.read_bytes()
    before = strict(target.read_bytes())
    ok, diagnostic = run(operation)
    assert ok, diagnostic
    data = target.read_bytes()
    assert b'1E+400' in data, 'an unowned number token in a duplicate key disappeared'
    assert b'-0' in data
    after = strict(data)
    assert {k: v for k, v in after.items() if k != 'statusLine'} == {k: v for k, v in before.items() if k != 'statusLine'}


def test_identity_failure_after_lock_entry_has_directory_changed(monkeypatch):
    target = seed()
    ordinary = locks.settings_lock
    @contextmanager
    def lock(path, **kwargs):
        with ordinary(path, **kwargs):
            with monkeypatch.context() as fault:
                def unreadable(directory):
                    raise OSError('injected directory handle query failure')
                fault.setattr(locks, '_directory_identity', unreadable)
                yield
    monkeypatch.setattr(locks, 'settings_lock', lock)
    before = tree(target.parent), tree(Path(os.environ['G6_HOME']))
    diagnostic = install()
    assert (tree(target.parent), tree(Path(os.environ['G6_HOME']))) == before
    assert 'G6_E_STATUSLINE_DIRECTORY_CHANGED' in diagnostic, diagnostic
    assert 'G6 stopped writing' in diagnostic, diagnostic


@pytest.mark.parametrize('operation', ['install', 'remove', 'recover', 'doctor'])
@pytest.mark.parametrize('token', [b'-0', b'1E+400', b'1e-9999999', b'1.2345678901234567890123456789', b'[1e9999999,{"v":-0}]'])
def test_foreign_number_tokens_and_structure_survive(operation, token):
    target = seed(b'"foreign":' + token if operation == 'install' else b'"foreign":1.0')
    if operation != 'install':
        assert 'now wraps' in install()
        if operation in ('recover', 'doctor'):
            crash_remove()
        import re
        target.write_bytes(re.sub(rb'"foreign"\s*:\s*1\.0', lambda _: b'"foreign":' + token, target.read_bytes()))
        assert token in target.read_bytes()
    before = strict(target.read_bytes())
    ok, diagnostic = run(operation)
    assert ok, diagnostic
    data = target.read_bytes()
    if token.startswith(b'['):
        assert b'1e9999999' in data and b'-0' in data
    else:
        assert token in data
    after = strict(data)
    assert {k: v for k, v in before.items() if k != 'statusLine'} == {k: v for k, v in after.items() if k != 'statusLine'}


@pytest.mark.parametrize('operation', ['remove', 'recover', 'doctor', 'install'])
@pytest.mark.parametrize('extra', [br'"foreign":"NaN Infinity -Infinity"', br'"foreign":"\u0061\/\\\"\n"'])
def test_foreign_strings_bom_and_order(operation, extra):
    target = seed()
    assert 'now wraps' in install()
    if operation in ('recover', 'doctor'):
        crash_remove()
    owned = setup._json_loads(target.read_bytes())['statusLine']
    target.write_bytes(b'\xef\xbb\xbf{' + extra + b',"statusLine":' + setup._json_bytes(owned).strip() + b'}')
    before = strict(target.read_bytes())
    ok, diagnostic = run(operation)
    assert ok, diagnostic
    after = strict(target.read_bytes())
    assert after['foreign'] == before['foreign']


@pytest.mark.parametrize('operation', ['remove', 'recover', 'doctor', 'install'])
@pytest.mark.parametrize('bad', [b'NaN', b'Infinity', b'-Infinity', b'1 /*comment*/'])
def test_non_json_constants_and_comments_refuse_without_mutation(operation, bad):
    target = seed()
    assert 'now wraps' in install()
    if operation in ('recover', 'doctor'):
        crash_remove()
    import re
    target.write_bytes(re.sub(rb'"foreign"\s*:\s*1\.0', lambda _: b'"foreign":' + bad, target.read_bytes()))
    assert bad in target.read_bytes()
    before = tree(target.parent), tree(Path(os.environ['G6_HOME']))
    ok, diagnostic = run(operation)
    assert not ok
    assert 'G6_E_STATUSLINE_CHANGED' in diagnostic, diagnostic
    assert 'Edit statusLine in $CLAUDE_CONFIG_DIR/settings.json by hand' in diagnostic
    assert (tree(target.parent), tree(Path(os.environ['G6_HOME']))) == before


@pytest.mark.parametrize('operation', ['recover', 'doctor', 'remove'])
@pytest.mark.parametrize('prior', [False, True])
def test_crashed_install_rolls_back_ancillary_bytes(operation, prior):
    target = seed()
    state = Path(os.environ['G6_HOME'])
    record, _ = setup._statusline_record(target)
    allowance = state / 'allowances/settings.json'
    if prior:
        record.parent.mkdir(parents=True, exist_ok=True)
        record.with_suffix('.generation').write_bytes(b'"prior generation"\n')
        allowance.parent.mkdir(parents=True)
        allowance.write_bytes(b'{ "profiles": {"other":"keep"}, "foreign":-0 }\n')
    before = tree(state), target.read_bytes()
    code = '''
import os
from pathlib import Path
from g6.cli import setup
from test_review import install
allowance = Path(os.environ['G6_HOME']) / 'allowances/settings.json'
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
    result = subprocess.run([sys.executable, '-c', code], capture_output=True, timeout=15)
    assert result.returncode == 77, result.stderr.decode(errors='replace')
    assert target.read_bytes() == before[1], 'cut must precede settings replacement'
    ok, diagnostic = run(operation)
    assert ok, diagnostic
    after = tree(state), target.read_bytes()
    assert after == before, 'recovery retired the install but kept its allowance/generation writes'


def test_incomplete_rollback_inventory_includes_anonymous_staging(monkeypatch):
    target = seed()
    state = Path(os.environ['G6_HOME'])
    allowance = state / 'allowances/settings.json'
    allowance.parent.mkdir(parents=True)
    prior = b'{ "profiles": {"other":"keep"} }\n'
    allowance.write_bytes(prior)
    ordinary_replace, ordinary_unlink = os.replace, os.unlink
    abandoned = []
    def replace(source, destination):
        if Path(destination) == target:
            raise OSError(errno.EXDEV, 'injected cross-volume replacement refusal')
        if (Path(destination).name.endswith('.journal.json')
                and json.loads(Path(source).read_bytes()).get('operation') == 'rollback'):
            abandoned.append(Path(source))
            raise PermissionError(errno.EACCES, 'injected rollback intent replacement failure')
        return ordinary_replace(source, destination)
    def unlink(path, *args, **kwargs):
        if Path(path) in abandoned:
            raise PermissionError(errno.EACCES, 'injected staging cleanup failure')
        return ordinary_unlink(path, *args, **kwargs)
    monkeypatch.setattr(os, 'replace', replace)
    monkeypatch.setattr(os, 'unlink', unlink)
    diagnostic = install()
    assert abandoned and all(path.is_file() for path in abandoned)
    assert 'rollback failed' in diagnostic and 'G6_E_STATUSLINE_IO' in diagnostic, diagnostic
    for path in abandoned:
        assert path.name in diagnostic, 'incomplete rollback omitted a leftover staging file from its inventory: ' + diagnostic


@pytest.mark.parametrize('operation', ['install', 'remove', 'recover', 'doctor'])
def test_settings_path_resolution_os_error_keeps_io_code(monkeypatch, operation):
    target = seed()
    if operation != 'install':
        assert 'now wraps' in install()
    before = tree(target.parent), tree(Path(os.environ['G6_HOME']))
    ordinary = Path.resolve
    def resolve(path, *args, **kwargs):
        if path == target:
            raise PermissionError(errno.EACCES, 'injected settings path resolution failure')
        return ordinary(path, *args, **kwargs)
    monkeypatch.setattr(Path, 'resolve', resolve)
    ok, diagnostic = run(operation)
    assert not ok
    assert (tree(target.parent), tree(Path(os.environ['G6_HOME']))) == before
    assert 'G6_E_STATUSLINE_IO' in diagnostic, diagnostic


@pytest.mark.parametrize('operation', ['install', 'remove', 'recover', 'doctor'])
@pytest.mark.parametrize('damage', ['missing-original', 'bad-journal-state'])
def test_unknown_owned_evidence_keeps_changed_code_and_manual_step(operation, damage):
    target = seed()
    assert 'now wraps' in install()
    record, _ = setup._statusline_record(target)
    journal = setup._statusline_files(target)[1]
    if damage == 'missing-original':
        journal.unlink()
        value = json.loads(record.read_bytes())
        value.pop('original')
        record.write_text(json.dumps(value), encoding='utf-8')
    else:
        value = json.loads(journal.read_bytes())
        value['state'] = 'unknown-state'
        journal.write_text(json.dumps(value), encoding='utf-8')
    before = tree(target.parent), tree(Path(os.environ['G6_HOME']))
    ok, diagnostic = run(operation)
    assert not ok
    assert (tree(target.parent), tree(Path(os.environ['G6_HOME']))) == before
    assert 'G6_E_STATUSLINE_CHANGED' in diagnostic, diagnostic
    assert 'Edit statusLine in $CLAUDE_CONFIG_DIR/settings.json by hand' in diagnostic, diagnostic


@pytest.mark.parametrize('failure', ['unreadable', 'replaced'])
def test_lock_creation_rechecks_identity_before_writing(monkeypatch, failure):
    from g6.core import storage
    target = seed()
    identity = locks.directory_identity(target)
    ordinary_path, ordinary_identity, ordinary_open = storage.state_path, locks._directory_identity, os.open
    changed = []
    opened = []
    def state_path(*parts):
        path = ordinary_path(*parts)
        if path.suffix == '.lock':
            changed.append(True)
        return path
    def read_identity(directory):
        if changed:
            if failure == 'unreadable':
                raise OSError('injected directory identity query failure')
            return identity[0], identity[1] + 1
        return ordinary_identity(directory)
    def open_file(path, flags, *args, **kwargs):
        if changed and Path(path).suffix == '.lock' and flags & os.O_CREAT:
            opened.append(Path(path).name)
        return ordinary_open(path, flags, *args, **kwargs)
    monkeypatch.setattr(storage, 'state_path', state_path)
    monkeypatch.setattr(locks, '_directory_identity', read_identity)
    monkeypatch.setattr(os, 'open', open_file)
    diagnostic = install()
    assert changed, 'did not reach lock path resolution'
    assert 'G6_E_STATUSLINE_DIRECTORY_CHANGED' in diagnostic, diagnostic
    assert not opened, 'lock was created after its settings directory identity became unavailable or changed'


@pytest.mark.parametrize('number', [b'1e9999999', b'[1e9999999]', b'{"v":1e9999999}'])
@pytest.mark.parametrize('float_mutant', [False, True])
def test_lead_note_detects_plain_float_round_trip(monkeypatch, number, float_mutant):
    import importlib.util
    source = Path(os.environ['REVIEW_SNAPSHOT']) / 'regression_test_wire_improve_fu2_repair2.py'
    if not source.exists():
        pytest.skip('this revision predates the lead note')
    spec = importlib.util.spec_from_file_location('lead_note', source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if float_mutant:
        ordinary = setup._statusline_restore_data
        def float_round_trip(data, original, source=None):
            restored = ordinary(data, original, source)
            return json.dumps(json.loads(restored)).encode('utf-8')
        monkeypatch.setattr(setup, '_statusline_restore_data', float_round_trip)
        with pytest.raises(AssertionError):
            module.test_recovery_preserves_unowned_opaque_numbers(number)
    else:
        module.test_recovery_preserves_unowned_opaque_numbers(number)


@pytest.mark.parametrize('cut', ['allowance', 'backup', 'generation', 'journal'])
@pytest.mark.parametrize('edge', ['before', 'after'])
def test_repeated_recovery_crashes_restore_all_known_prior_bytes(cut, edge):
    if not hasattr(setup, '_statusline_restore_files'):
        pytest.skip('revision predates journalled ancillary restoration')
    target = seed()
    state = Path(os.environ['G6_HOME'])
    record, _ = setup._statusline_record(target)
    backup, journal = setup._statusline_files(target)
    record.parent.mkdir(parents=True, exist_ok=True)
    allowance = state / 'allowances/settings.json'
    allowance.parent.mkdir(parents=True)
    allowance.write_bytes(b'{ "profiles": {"other":"keep"}, "n":-0 }\n')
    record.with_suffix('.generation').write_bytes(b'"prior generation"\n')
    backup.write_bytes(b'prior backup bytes\n')
    before = tree(state), target.read_bytes()
    prepare = '''
import errno, os
from pathlib import Path
from g6.cli import setup
from test_review import install
target = setup._claude_settings()
ordinary_replace, ordinary_restore = os.replace, setup._statusline_restore_files
def replace(source, destination):
    if Path(destination) == target:
        raise OSError(errno.EXDEV, 'injected replacement failure')
    return ordinary_replace(source, destination)
def restore(*args):
    os._exit(77)
os.replace = replace
setup._statusline_restore_files = restore
install()
raise SystemExit(78)
'''
    child = subprocess.run([sys.executable, '-c', prepare], capture_output=True, timeout=15)
    assert child.returncode == 77, child.stderr.decode(errors='replace')
    named_stage = state / 'tmp/statusline' / json.loads(journal.read_bytes())['staging']
    recovery = '''
import os
from pathlib import Path
from g6.cli import setup
target = setup._claude_settings()
record, _ = setup._statusline_record(target)
backup, journal = setup._statusline_files(target)
allowance = Path(os.environ['G6_HOME']) / 'allowances/settings.json'
entry = setup._statusline_journal(target)
paths = {'allowance':allowance, 'backup':backup, 'generation':record.with_suffix('.generation'), 'journal':journal}
cut, edge = os.environ['REVIEW_RESTORE_CUT'].split(':')
ordinary_replace, ordinary_unlink = os.replace, Path.unlink
def replace(source, destination):
    selected = Path(destination) == paths[cut] and cut != 'journal'
    if selected:
        wanted = setup._statusline_data(entry['rollback_files'], {'allowance':'allowances', 'backup':'backup', 'generation':'generation'}[cut])
        selected = Path(source).read_bytes() == wanted
    if selected and edge == 'before':
        os._exit(77)
    result = ordinary_replace(source, destination)
    if selected and edge == 'after':
        os._exit(77)
    return result
def unlink(path, *args, **kwargs):
    selected = cut == 'journal' and path == journal
    if selected and edge == 'before':
        os._exit(77)
    result = ordinary_unlink(path, *args, **kwargs)
    if selected and edge == 'after':
        os._exit(77)
    return result
os.replace, Path.unlink = replace, unlink
setup.recover_statusline(lambda _: None)
raise SystemExit(78)
'''
    # Two crashes in one transaction. First interrupt before allowance restoration;
    # next interrupt the selected later boundary, then let recovery finish.
    for boundary in ('allowance:before', cut + ':' + edge):
        child = subprocess.run([sys.executable, '-c', recovery], capture_output=True, timeout=15,
                               env={**os.environ, 'REVIEW_RESTORE_CUT': boundary})
        assert child.returncode == 77, child.stderr.decode(errors='replace')
    ok, diagnostic = run('recover')
    assert ok, diagnostic
    # Anonymous pre-replace crash temps have no journal binding (a prior-review
    # observation). Check all authoritative bytes plus the named transaction stage.
    after = tree(state)
    authoritative = {name: data for name, data in after.items() if not name.startswith('tmp/statusline/.g6-settings-')}
    assert (authoritative, target.read_bytes()) == before
    assert not journal.exists()
    assert not named_stage.exists()
