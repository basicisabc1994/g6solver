"""Review 3: LC3-1's guard catches Refused, PathRefused and OSError, but ProjectStore._reading opens the file with
sqlite3.connect OUTSIDE its own try (``conn = self._connect()`` before ``try:``), so a pre-upgrade registry.db that
exists but cannot be opened raises sqlite3.OperationalError past the guard: the current deletion never runs."""
import getpass
import os
import subprocess
from dataclasses import replace

import pytest

from g6._context_engine import _engine as engine
from g6._context_engine._registry import ProjectStore
from tests._review_lcfu2r3.test_cleanup_r3 import base_id
from tests.knowledge.corpus.rig import make

pytestmark = pytest.mark.skipif(os.name != 'nt', reason='Windows repository id upgrade')


def _delete(rig, source):
    try:
        engine.delete(rig.local('delete'), source, complete=True, attribution='Reviewer')
        return 'deleted'
    except engine.Refused as exc:
        return f'Refused({exc.code})'
    except Exception as exc:  # noqa: BLE001 - the observed failure
        return type(exc).__name__ + ': ' + str(exc)


def test_control_a_damaged_earlier_registry_does_not_block_the_current_deletion(files, monkeypatch):
    rig = make(files, monkeypatch, name='Repo')
    source = rig.add(backends=())['source']
    old = ProjectStore(replace(rig.binding, project=base_id(rig.project)))
    old.folder.mkdir(parents=True)
    old.path.write_bytes(b'not a database ' * 64)
    assert _delete(rig, source) == 'Refused(G6_E_KNOWLEDGE_STATE)'
    assert ProjectStore(rig.binding).registration(source).state == 'deleted'


def test_an_earlier_registry_that_cannot_be_opened_blocks_the_current_deletion(files, monkeypatch):
    rig = make(files, monkeypatch, name='Repo')
    source = rig.add(backends=())['source']
    old = ProjectStore(replace(rig.binding, project=base_id(rig.project)))
    old.path.mkdir(parents=True)          # registry.db exists but sqlite3.connect cannot open it
    observed = _delete(rig, source)
    state = ProjectStore(rig.binding).registration(source).state
    assert state == 'deleted', f'the current source stays {state!r}; the deletion raised {observed}'


def test_an_earlier_registry_denied_to_this_account_blocks_the_current_deletion(files, monkeypatch):
    """The same with a real access denial: read-data denied (inherited) on the pre-upgrade store folder this test
    created; reading attributes stays allowed, so exists() is True and sqlite3.connect fails."""
    rig = make(files, monkeypatch, name='Repo')
    source = rig.add(backends=())['source']
    old = ProjectStore(replace(rig.binding, project=base_id(rig.project)))
    old.folder.mkdir(parents=True)
    old.path.write_bytes(b'')
    user = getpass.getuser()
    done = subprocess.run(['icacls', str(old.folder), '/deny', f'{user}:(OI)(RD)'], capture_output=True, text=True)
    if done.returncode:
        pytest.skip(f'sandbox-limited: {done.stdout.strip()} {done.stderr.strip()}')
    subprocess.run(['icacls', str(old.path), '/deny', f'{user}:(RD)'], capture_output=True, text=True)
    try:
        observed = _delete(rig, source)
    finally:
        subprocess.run(['icacls', str(old.path), '/remove:d', user], capture_output=True, text=True)
        subprocess.run(['icacls', str(old.folder), '/remove:d', user], capture_output=True, text=True)
    state = ProjectStore(rig.binding).registration(source).state
    assert state == 'deleted', f'the current source stays {state!r}; the deletion raised {observed}'
