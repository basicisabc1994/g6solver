"""Review 6 (1)-(3): a `ready` journal without staging after a failure, an external delete or a crash cut."""
import json
import os
import subprocess
import sys

import pytest

from r6_common import ORIGINAL, allowance, evidence, journal_state, run, seed, state

PRIOR = b'{"profiles":{"other":"keep"}}\n'
OTHER = b'{"profiles":{"claude":"claude","other":"someone-else"}}\n'
FOREIGN = b'{"statusLine":{"type":"command","command":"echo original"},"foreign":2.0}'

CHILD = r'''
import argparse, errno, os, sys
from pathlib import Path
from g6.cli import setup
mode = sys.argv[1]
target = setup._claude_settings()
step, replace = setup._statusline_step, os.replace
failed = [False]
def fault_step(t, entry, state):
    if mode == 'stage-filled' and state == 'ready':
        os._exit(77)
    if mode == 'ready-landed' and state == 'receipt':
        os._exit(77)
    if mode == 'fail-then-crash' and state == 'rollback_settings':
        os._exit(77)
    step(t, entry, state)
def fault_replace(source, destination):
    if failed[0] and mode == 'fail-then-all':
        raise PermissionError(errno.EACCES, 'injected: the file is locked')
    if Path(destination) == target:
        if mode == 'ready-unlanded':
            os._exit(77)
        if mode.startswith('fail'):
            failed[0] = True
            raise PermissionError(errno.EACCES, 'injected: sharing violation')
    return replace(source, destination)
setup._statusline_step = fault_step
os.replace = fault_replace
parser = argparse.ArgumentParser()
setup.add_arguments(parser)
setup.statusline(parser.parse_args(['--statusline']), lambda _: 'no', print)
raise SystemExit(78)
'''


def interrupted(mode, code):
    target = seed()
    allowance().parent.mkdir(parents=True, exist_ok=True)
    allowance().write_bytes(PRIOR)
    result = subprocess.run([sys.executable, '-X', 'utf8', '-B', '-c', CHILD, mode], capture_output=True,
                            timeout=60, env=dict(os.environ))
    assert result.returncode == code, (result.stdout + result.stderr)[-2000:]
    return target, result.stdout.decode('utf-8', 'replace')


def staging_files():
    folder = state() / 'tmp' / 'statusline'
    return sorted(p.name for p in folder.glob('.g6-settings-*')) if folder.exists() else []


def journal_staging_exists():
    folder = state() / 'setup' / 'statusline'
    found = list(folder.glob('*.journal.json'))
    entry = json.loads(found[0].read_bytes())
    return (state() / 'tmp' / 'statusline' / entry['staging']).exists()


def assert_rolled_back(target, door):
    ok, said = run(door)
    assert ok, said
    if door == 'install':
        # A new install is the person's renewed decision; it saves the profile again.
        ok, said = run('remove')
        assert ok, said
    assert target.read_bytes() == ORIGINAL
    if door != 'install':
        assert allowance().read_bytes() == PRIOR, (
            'a never-landed install kept its allowance save: %r' % allowance().read_bytes())
    assert not evidence()
    assert not staging_files()


DOORS = ['recover', 'doctor', 'remove', 'install']


@pytest.mark.parametrize('door', DOORS)
def test_replace_failure_alone_is_rolled_back_by_install(door):
    """(1) An ordinary os.replace failure on settings.json: the install's own error path rolls back."""
    target, said = interrupted('fail', 78)
    assert 'nothing was installed' in said, said
    assert target.read_bytes() == ORIGINAL
    assert allowance().read_bytes() == PRIOR, 'install error path kept its allowance save'
    assert not evidence() and not staging_files()
    assert_rolled_back(target, door)


@pytest.mark.parametrize('door', DOORS)
def test_replace_failure_with_failed_rollback_intent_is_rolled_back_later(door):
    """(1) Replacement fails after `ready`, and the rollback intent cannot be saved (the lock persists)."""
    target, said = interrupted('fail-then-all', 78)
    assert 'rollback failed' in said, said
    assert target.read_bytes() == ORIGINAL, 'settings changed although replacement failed'
    assert journal_state() == 'ready' and not journal_staging_exists()
    assert_rolled_back(target, door)


@pytest.mark.parametrize('door', DOORS)
def test_replace_failure_then_crash_before_rollback_intent_is_rolled_back_later(door):
    """(1)/(3) Replacement fails after `ready`; the process dies before the rollback intent is saved."""
    target, _ = interrupted('fail-then-crash', 77)
    assert target.read_bytes() == ORIGINAL
    assert journal_state() == 'ready' and not journal_staging_exists()
    assert_rolled_back(target, door)


@pytest.mark.parametrize('door', DOORS)
def test_staging_deleted_externally_after_ready_is_rolled_back(door):
    """(2) A crash after `ready` keeps staging; something else deletes it; settings never changed."""
    target, _ = interrupted('ready-unlanded', 77)
    assert journal_state() == 'ready' and journal_staging_exists()
    for name in staging_files():
        (state() / 'tmp' / 'statusline' / name).unlink()
    assert target.read_bytes() == ORIGINAL
    assert_rolled_back(target, door)


@pytest.mark.parametrize('door', DOORS)
@pytest.mark.parametrize('variant', ['plain', 'hand-restore', 'settings-save', 'allowance-save'])
def test_crash_after_staging_filled_before_ready(door, variant):
    """(3) Cut: staging filled and synced under `stage`, before `ready` is written."""
    target, _ = interrupted('stage-filled', 77)
    assert journal_state() == 'stage' and journal_staging_exists()
    assert target.read_bytes() == ORIGINAL
    if variant == 'hand-restore':
        target.write_bytes(ORIGINAL)
    if variant == 'settings-save':
        target.write_bytes(FOREIGN)
    if variant == 'allowance-save':
        allowance().write_bytes(OTHER)
    ok, said = run(door)
    if variant == 'allowance-save':
        # Rollback may refuse, but must never undo the other writer's save.
        assert allowance().read_bytes() == OTHER, 'another writer\'s allowance save was undone'
        return
    assert ok, said
    if door == 'install':
        ok, said = run('remove')
        assert ok, said
    assert target.read_bytes() == (FOREIGN if variant == 'settings-save' else ORIGINAL)
    if door != 'install':
        assert allowance().read_bytes() == PRIOR
    assert not evidence() and not staging_files()


@pytest.mark.parametrize('door', DOORS)
@pytest.mark.parametrize('variant', ['plain', 'hand-restore', 'settings-save', 'restore-and-allowance-save'])
def test_crash_after_replace_before_receipt_intent(door, variant):
    """(3) Cut: settings replaced, `receipt` intent not written. Completed install."""
    target, _ = interrupted('ready-landed', 77)
    assert journal_state() == 'ready' and not journal_staging_exists()
    landed = target.read_bytes()
    assert b'g6._allowance.statusline' in landed
    after = allowance().read_bytes()
    if variant in ('hand-restore', 'restore-and-allowance-save'):
        target.write_bytes(ORIGINAL)
    if variant == 'settings-save':
        target.write_bytes(landed.replace(b'"foreign":1.0', b'"foreign":2.0'))
        assert target.read_bytes() != landed
    if variant == 'restore-and-allowance-save':
        allowance().write_bytes(OTHER)
        after = OTHER
    for attempt in range(2):
        ok, said = run(door)
        assert ok, (attempt, said)
    if variant in ('plain', 'settings-save') and door != 'remove':
        assert b'g6._allowance.statusline' in target.read_bytes()
        assert allowance().read_bytes() == after
        ok, said = run('remove')
        assert ok, said
    elif door == 'install':
        ok, said = run('remove')
        assert ok, said
    expected = FOREIGN if variant == 'settings-save' else ORIGINAL
    assert target.read_bytes() == expected
    assert allowance().read_bytes() == after
    assert not evidence() and not staging_files()
