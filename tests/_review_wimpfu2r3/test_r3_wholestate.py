"""Review 3: whole-state outcomes after a COMPLETED install and during the repair's recovery rollback."""
import json
import os
from pathlib import Path

import pytest

from g6.cli import setup
from r3_common import ORIGINAL, allowance, child, install, run, seed, state, tree

PRIOR_ALLOWANCE = b'{ "profiles": {"other": "keep"}, "n": -0 }\n'
USER_ALLOWANCE = b'{ "profiles": {"other": "keep", "claude": "claude"}, "n": -0, "saved_by": "another writer" }\n'


def completed_install():
    target = seed()
    allowance().parent.mkdir(parents=True, exist_ok=True)
    allowance().write_bytes(PRIOR_ALLOWANCE)
    text = install()
    assert 'now wraps' in text, text
    _, journal = setup._statusline_files(target)
    record, _ = setup._statusline_record(target)
    assert record.exists()
    return target, record, journal


@pytest.mark.parametrize('door', ['recover', 'doctor', 'remove', 'install'])
def test_completed_install_restored_by_hand_is_not_rolled_back_into_a_stuck_mix(door):
    """A committed install (journal state 'installed') is not a dead install.

    The person follows G6's own operator step and puts the original statusLine back by
    hand; meanwhile another writer saved the shared allowance file. Recovery must retire
    the records (as before repair 3) and never undo the other writer's save or strand a
    journal after deleting the receipt and backup."""
    target, record, journal = completed_install()
    if journal.exists():
        assert json.loads(journal.read_bytes())['state'] == 'installed'
    allowance().write_bytes(USER_ALLOWANCE)
    target.write_bytes(ORIGINAL)
    ok, diagnostic = run(door)
    assert ok, 'recovery after a completed install restored by hand refused: ' + diagnostic
    assert allowance().read_bytes() == USER_ALLOWANCE, "another writer's allowance save was undone"
    if door != 'install':
        assert not journal.exists(), 'journal left behind'
        assert not record.exists()


def test_completed_install_restored_by_hand_stuck_state_is_a_mix():
    """Documents the head outcome of the node above: receipt and backup retired, journal left, every retry refuses."""
    target, record, journal = completed_install()
    backup, _ = setup._statusline_files(target)
    allowance().write_bytes(USER_ALLOWANCE)
    target.write_bytes(ORIGINAL)
    first = run('doctor')
    second = run('recover')
    mixed = (not first[0] and not second[0] and journal.exists() and not record.exists() and not backup.exists())
    assert not mixed, ('stuck mix: receipt and backup deleted, journal kept, each retry refuses: '
                       + first[1] + ' || ' + second[1])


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

RECOVERY_CRASH = r'''
import json, os
from pathlib import Path
from g6.cli import setup
target = setup._claude_settings()
record, _ = setup._statusline_record(target)
backup, journal = setup._statusline_files(target)
paths = {'allowance': Path(os.environ['G6_HOME']) / 'allowances' / 'settings.json', 'record': record,
         'backup': backup, 'generation': record.with_suffix('.generation'), 'journal': journal}
cut = os.environ['R3_CUT']
ordinary_replace, ordinary_unlink = os.replace, Path.unlink
def replace(source, destination):
    data = Path(source).read_bytes()
    result = ordinary_replace(source, destination)
    if cut == 'intent' and Path(destination) == journal and json.loads(data).get('operation') == 'rollback':
        os._exit(77)
    if cut in ('allowance', 'generation') and Path(destination) == paths[cut]:
        os._exit(77)
    return result
def unlink(path, *args, **kwargs):
    if cut in ('journal', 'record') and path == paths[cut]:
        os._exit(77)
    result = ordinary_unlink(path, *args, **kwargs)
    if cut == 'backup' and path == paths[cut]:
        os._exit(77)
    return result
os.replace, Path.unlink = replace, unlink
setup.recover_statusline(lambda _: None)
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
    assert target.read_bytes() == before[1]
    return target, before


@pytest.mark.parametrize('door', ['recover', 'doctor', 'remove'])
@pytest.mark.parametrize('cuts', [('intent',), ('record',), ('backup',), ('allowance',), ('generation',),
                                  ('journal',), ('intent', 'allowance'), ('allowance', 'journal')],
                         ids=lambda cuts: '+'.join(cuts))
def test_crash_during_recovery_rollback_still_ends_pre_install(door, cuts):
    target, before = dead_install()
    for cut in cuts:
        result = child(RECOVERY_CRASH, env={'R3_CUT': cut})
        assert result.returncode == 77, (cut, result.returncode, result.stderr.decode(errors='replace')[-2000:])
    ok, diagnostic = run(door)
    assert ok, diagnostic
    after = tree(state()), target.read_bytes()
    assert after == before, 'not byte-exact pre-install after an interrupted recovery rollback'


@pytest.mark.parametrize('door', ['recover', 'doctor'])
def test_control_completed_install_restored_by_hand_without_other_writer(door):
    """Control (no finding asserted): with no intervening allowance save, recovery succeeds."""
    target, record, journal = completed_install()
    target.write_bytes(ORIGINAL)
    ok, diagnostic = run(door)
    assert ok, diagnostic
    assert not journal.exists()
