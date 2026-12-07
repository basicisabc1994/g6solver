"""Review 2 of follow-up 2: knowledge-registration deletion under the pre-upgrade repository id."""
import os
from dataclasses import replace

import pytest

from g6._context_engine import _engine as engine
from g6._context_engine._registry import ProjectStore
from tests._review_lcfu2r2.test_cleanup_r2 import base_id
from tests.knowledge.corpus.rig import make

pytestmark = pytest.mark.skipif(os.name != 'nt', reason='Windows repository id upgrade')


def _rig(files, monkeypatch, damaged):
    rig = make(files, monkeypatch, name='Repo')
    source = rig.add(backends=())['source']
    if damaged:
        old = ProjectStore(replace(rig.binding, project=base_id(rig.project)))
        old.folder.mkdir(parents=True)
        old.path.write_bytes(b'not a database ' * 64)   # a pre-upgrade registry G6 cannot read
    return rig, source


def test_control_current_source_deleted_with_no_pre_upgrade_registry(files, monkeypatch):
    rig, source = _rig(files, monkeypatch, damaged=False)
    reply = engine.delete(rig.local('delete'), source, complete=True, attribution='Reviewer')
    assert reply['state'] == 'deleted' and reply['audit_copies'] == 'removed'


def test_an_unreadable_pre_upgrade_registry_does_not_block_deleting_a_current_source(files, monkeypatch):
    """Finding R2-1: _engine.delete opens the pre-upgrade registry (registration lookup, _engine.py:794) before it
    deletes anything; when that file cannot be read, the deletion of a source registered under the CURRENT id is
    refused as a whole (G6_E_* state refusal), so the current source stays active. At 684bdd6c it was deleted."""
    rig, source = _rig(files, monkeypatch, damaged=True)
    # LEAD NOTE 2026-12-02 (ruling LC3-1): the current registration is deleted although the earlier registry cannot be
    # read; because that earlier registry could not be checked, the reply never says "deleted": it refuses with the
    # existing state code and names the earlier registry. The current deletion stands.
    with pytest.raises(engine.Refused) as refused:
        engine.delete(rig.local('delete'), source, complete=True, attribution='Reviewer')
    assert refused.value.code == engine.STATE and 'earlier registry' in str(refused.value)
    assert ProjectStore(rig.binding).registration(source).state == 'deleted'
