"""Review 3: F1 at every install crash cut and F7 (rollback inventory) at the recovery doors."""
import base64
import errno
import json
import os
from pathlib import Path

import pytest

from g6.cli import setup
from r3_common import ORIGINAL, allowance, child, run, seed, state, strict, tree

PRIOR_ALLOWANCE = b'{ "profiles": {"other": "keep"}, "n": -0 }\n'

INSTALL_CRASH = r'''
import json, os
from pathlib import Path
from g6.cli import setup
from r3_common import install
target = setup._claude_settings()
record, _ = setup._statusline_record(target)
backup, journal = setup._statusline_files(target)
paths = {'journal': journal, 'generation': record.with_suffix('.generation'), 'backup': backup,
         'allowance': Path(os.environ['G6_HOME']) / 'allowances' / 'settings.json', 'settings': target,
         'record': record}
name, _, wanted = os.environ['R3_CUT'].partition(':')
early = name.endswith('-before')
name = name.replace('-before', '')
ordinary = os.replace
def replace(source, destination):
    hit = Path(destination) == paths[name]
    if hit and name == 'journal':
        hit = json.loads(Path(source).read_bytes())['state'] == wanted
    if hit and early:
        os._exit(77)
    result = ordinary(source, destination)
    if hit:
        os._exit(77)
    return result
os.replace = replace
install()
raise SystemExit(78)
'''

BEFORE_SETTINGS = ['journal:prepared', 'generation', 'backup', 'journal:allowances', 'allowance', 'journal:stage',
                   'journal:ready', 'settings-before']
AFTER_SETTINGS = ['settings', 'journal:receipt', 'record']


def prepare(prior):
    target = seed()
    if prior:
        record, _ = setup._statusline_record(target)
        record.parent.mkdir(parents=True, exist_ok=True)
        record.with_suffix('.generation').write_bytes(b'"prior generation"\n')
        allowance().parent.mkdir(parents=True, exist_ok=True)
        allowance().write_bytes(PRIOR_ALLOWANCE)
    return target, (tree(state()), target.read_bytes())


@pytest.mark.parametrize('door', ['recover', 'doctor', 'remove'])
@pytest.mark.parametrize('cut', BEFORE_SETTINGS + AFTER_SETTINGS)
@pytest.mark.parametrize('prior', [True, False], ids=['prior', 'fresh'])
def test_every_install_crash_cut_recovers_to_one_whole_state(prior, cut, door):
    target, before = prepare(prior)
    result = child(INSTALL_CRASH, env={'R3_CUT': cut})
    assert result.returncode == 77, (cut, result.returncode, result.stderr.decode(errors='replace')[-2000:])
    crashed = target.read_bytes()
    _, journal = setup._statusline_files(target)
    entry = json.loads(journal.read_bytes())
    ok, diagnostic = run(door)
    assert ok, diagnostic
    leftovers = [p.name for p in (state() / 'tmp' / 'statusline').glob('.g6-settings-*')]
    assert not leftovers, leftovers
    if cut in BEFORE_SETTINGS:
        assert crashed == before[1]
        assert (tree(state()), target.read_bytes()) == before, 'not the byte-exact pre-install state'
        return
    assert crashed != before[1]
    record, _ = setup._statusline_record(target)
    if door == 'remove':
        assert strict(target.read_bytes()) == strict(ORIGINAL)
        assert not journal.exists() and not record.exists()
        return
    # Roll forward: exactly the files and contents of an uninterrupted install.
    assert target.read_bytes() == crashed
    receipt = strict(record.read_bytes())
    assert receipt['installed'] == strict(crashed)['statusLine']
    assert receipt['original'] == strict(ORIGINAL)['statusLine']
    final = json.loads(journal.read_bytes())
    assert final['state'] == 'installed'
    assert allowance().read_bytes() == base64.b64decode(entry['allowances_after'])
    assert record.with_suffix('.generation').read_bytes() == setup._json_bytes(entry['generation'])
    backup, _ = setup._statusline_files(target)
    assert backup.read_bytes() == before[1]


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

INTERRUPTED_ROLLBACK = r'''
import errno, os
from pathlib import Path
from g6.cli import setup
from r3_common import install
target = setup._claude_settings()
ordinary = os.replace
def replace(source, destination):
    if Path(destination) == target:
        raise OSError(errno.EXDEV, 'injected cross-volume replacement refusal')
    return ordinary(source, destination)
def restore(*args):
    os._exit(77)
os.replace = replace
setup._statusline_restore_files = restore
install()
raise SystemExit(78)
'''


@pytest.mark.parametrize('door', ['recover', 'doctor', 'remove', 'install'])
@pytest.mark.parametrize('scenario', ['dead-install', 'interrupted-rollback'])
def test_incomplete_recovery_rollback_discloses_inventory(monkeypatch, scenario, door):
    """Claim E / F7 at the recovery doors: an incomplete rollback names what it left behind."""
    target, before = prepare(True)
    result = child(DEAD_INSTALL if scenario == 'dead-install' else INTERRUPTED_ROLLBACK)
    assert result.returncode == 77, result.stderr.decode(errors='replace')[-2000:]
    assert target.read_bytes() == before[1]
    assert allowance().read_bytes() != PRIOR_ALLOWANCE, 'the dead install must have written the allowance'
    ordinary_replace, ordinary_unlink = os.replace, os.unlink
    abandoned = []

    def replace(source, destination):
        if Path(destination) == allowance():
            abandoned.append(Path(source))
            raise OSError(errno.EXDEV, 'injected cross-volume allowance restore refusal')
        return ordinary_replace(source, destination)

    def unlink(path, *args, **kwargs):
        if Path(path) in abandoned:
            raise PermissionError(errno.EACCES, 'injected staging cleanup failure')
        return ordinary_unlink(path, *args, **kwargs)
    with monkeypatch.context() as fault:
        fault.setattr(os, 'replace', replace)
        fault.setattr(os, 'unlink', unlink)
        ok, diagnostic = run(door)
    assert abandoned and all(path.is_file() for path in abandoned), 'recovery never attempted the allowance restore'
    assert not ok, diagnostic
    assert 'G6_E_STATUSLINE_IO' in diagnostic, diagnostic
    assert '$G6_HOME/allowances/settings.json' in diagnostic, 'inventory omits the unrestored allowance: ' + diagnostic
    for path in abandoned:
        assert path.name in diagnostic, 'inventory omits the leftover staging file: ' + diagnostic


def test_recovery_failure_names_only_an_existing_backup(monkeypatch):
    """The recovery failure text points the operator at 'Backup: ...'; that file must exist."""
    target, before = prepare(True)
    result = child(DEAD_INSTALL)
    assert result.returncode == 77, result.stderr.decode(errors='replace')[-2000:]
    ordinary_replace = os.replace

    def replace(source, destination):
        if Path(destination) == allowance():
            raise OSError(errno.EXDEV, 'injected cross-volume allowance restore refusal')
        return ordinary_replace(source, destination)
    with monkeypatch.context() as fault:
        fault.setattr(os, 'replace', replace)
        ok, diagnostic = run('recover')
    assert not ok and 'Backup: $G6_HOME/' in diagnostic, diagnostic
    named = diagnostic.split('Backup: $G6_HOME/', 1)[1].split()[0].rstrip('.')
    assert (state() / named).is_file(), 'the failure text names a backup that recovery already deleted: ' + named
