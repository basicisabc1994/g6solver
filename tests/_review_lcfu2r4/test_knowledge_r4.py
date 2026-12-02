"""Review 4 of follow-up 2: knowledge deletion after repair 3 (LC4-1, LC4-2, LC4-4). Probes and controls."""
import getpass
import json
import os
from dataclasses import replace

import pytest

from g6._context_engine import _engine as engine
from g6._context_engine._registry import ProjectStore
from tests._review_lcfu2r3.test_cleanup_r3 import base_id
from tests.knowledge.corpus import SUBJECTS
from tests.knowledge.corpus.rig import make, serve

pytestmark = pytest.mark.skipif(os.name != 'nt', reason='Windows repository id upgrade')


def _legacy_registration(rig):
    current = rig.binding
    rig.binding = replace(current, project=base_id(rig.project))
    source = rig.add(backends=())['source']
    old = ProjectStore(rig.binding)
    rig.binding = current
    return source, old


def _private(said, *paths):
    user = getpass.getuser()
    leaks = [p for p in paths if str(p) in said or str(p).replace('\\', '\\\\') in said]
    return leaks + ([user] if user and user.lower() in said.lower() else [])


def test_control_legacy_registration_is_never_read_listed_or_searched(files, monkeypatch):
    rig = make(files, monkeypatch, name='Repo')
    source, old = _legacy_registration(rig)
    assert old.registration(source).state == 'active'
    assert not rig.items(SUBJECTS[0])
    assert source not in [row['source'] for row in engine.sources(rig.local('search'))]
    assert ProjectStore(rig.binding).registration(source) is None


def test_control_mcp_complete_deletion_of_a_legacy_registration_erases_it(files, monkeypatch):
    pytest.importorskip('fastmcp')
    from g6.mcp import build_server
    from tests.core.test_mcp_knowledge import Dialog, call

    rig = make(files, monkeypatch, name='Repo')
    serve(rig, monkeypatch)
    source, old = _legacy_registration(rig)
    dialog = Dialog()
    reply = call(build_server(), 'g6_knowledge_delete', {'source': source, 'complete': True}, dialog).data
    assert reply['ok'] is True, reply
    gone = old.registration(source)
    assert gone.state == 'deleted' and not gone.root and reply['result']['audit_copies'] == 'removed'
    said = json.dumps(reply)
    assert not _private(said, rig.project, rig.home), said
    again = call(build_server(), 'g6_knowledge_delete', {'source': source, 'complete': True}, Dialog()).data
    assert again['ok'] is True, again                          # a second run still finds it, for deletion only


def test_control_mcp_refusals_carry_no_path_or_user_name(files, monkeypatch):
    pytest.importorskip('fastmcp')
    from g6.mcp import build_server
    from tests.core.test_mcp_knowledge import Dialog, call

    rig = make(files, monkeypatch, name='Repo')
    serve(rig, monkeypatch)
    source = rig.add(backends=())['source']
    old = ProjectStore(replace(rig.binding, project=base_id(rig.project)))
    old.path.mkdir(parents=True)                               # an earlier registry that cannot be opened
    current = call(build_server(), 'g6_knowledge_delete', {'source': source, 'complete': True}, Dialog()).data
    unknown = call(build_server(), 'g6_knowledge_delete', {'source': 'src-unknown'}, Dialog()).data
    for reply in (current, unknown):
        said = json.dumps(reply)
        assert reply['ok'] is False and not _private(said, rig.project, rig.home, old.path), said
    assert 'G6_E_KNOWLEDGE_STATE' in current['error'] and 'deleted and removed from search' in current['error']
    assert ProjectStore(rig.binding).registration(source).state == 'deleted' and not rig.items(SUBJECTS[0])
