"""Review 3 of follow-up 2: workflow deletion replies after repair 2 (legacy id processed first)."""
import hashlib
import json
import os
from pathlib import Path

import pytest

from g6.core.storage import contained
from g6.harness.workflow import lifecycle, policy, record as rec
from tests.workflow.kit import T0, TASK, started

pytestmark = pytest.mark.skipif(os.name != 'nt', reason='Windows repository id upgrade, held files')


def base_id(repo):
    """repository_source's hash at 60e0fada, independent of the repair."""
    given = Path(repo)
    root = given.anchor if given.is_absolute() else Path.cwd()
    return hashlib.sha256(os.path.normcase(str(contained(root, repo, refuse_links=True))).encode('utf-8')).hexdigest()


def _both(files):
    repo = files / 'Repo'
    repo.mkdir()
    project = rec.project_id(repo)
    current = rec.ProjectRecord(project)
    current_run = started(current, 'new-session')
    old = rec.ProjectRecord(base_id(repo))
    old_run = started(old)
    return project, current, current_run, old, old_run


# -- controls --------------------------------------------------------------------------------------------------
def test_control_both_records_deleted_when_nothing_is_held(files):
    project, current, current_run, old, old_run = _both(files)
    reply = lifecycle.delete(project, scope='project', by='Reviewer', now=T0)
    assert reply['status'] == 'deleted', reply
    assert not old.root.exists()
    assert not os.path.lexists(current.run_chain(TASK, current_run).path)


def test_control_held_current_file_with_no_legacy_record_is_incomplete_and_kept(files):
    repo = files / 'Repo'
    repo.mkdir()
    project = rec.project_id(repo)
    current = rec.ProjectRecord(project)
    run = started(current, 'new-session')
    with open(current.run_chain(TASK, run).path, 'r+b'):
        reply = lifecycle.delete(project, scope='project', by='Reviewer', now=T0)
    assert reply['status'] == 'incomplete' and reply['removed'] == 0, reply
    assert os.path.lexists(current.run_chain(TASK, run).path)


def test_control_a_held_current_file_with_a_legacy_record_is_never_reported_deleted(files):
    """Kills surviving mutant L4 (the early return limited to the legacy id): a current failure after a legacy success
    would then reply 'deleted' with the legacy result. No committed test holds a CURRENT file with a legacy record."""
    project, current, current_run, old, old_run = _both(files)
    with open(current.run_chain(TASK, current_run).path, 'r+b'):
        reply = lifecycle.delete(project, scope='project', by='Reviewer', now=T0)
    assert reply['status'] != 'deleted', reply
    assert os.path.lexists(current.run_chain(TASK, current_run).path)


def test_control_the_reply_receipt_is_the_receipt_kept(files):
    """Kills surviving mutant L3 (results.append for insert(0)): the reply would carry the legacy receipt, which the
    rmtree of the legacy folder has already removed."""
    project, current, current_run, old, old_run = _both(files)
    reply = lifecycle.delete(project, scope='project', ident=project, by='Reviewer', now=T0)
    assert reply['status'] == 'deleted', reply
    assert reply['receipt'] == lifecycle.receipts(project)[-1]


# -- findings ---------------------------------------------------------------------------------------------------
def test_current_failure_after_the_legacy_record_is_gone_is_not_reported_as_nothing_deleted(files):
    """R3-1 (b): repair 2 removes the legacy record whole (rmtree, its receipt included) BEFORE the current one; when
    a current file is held open the reply is {'status': 'incomplete', 'removed': 0, 'why': '... nothing is reported
    as deleted'} and g6_workflow_delete's summary is "Nothing was deleted.", although the pre-upgrade record is gone
    and no receipt anywhere says so."""
    project, current, current_run, old, old_run = _both(files)
    with open(current.run_chain(TASK, current_run).path, 'r+b'):   # no delete sharing: the current removal fails
        reply = lifecycle.delete(project, scope='project', by='Reviewer', now=T0)
    assert reply['status'] == 'incomplete', reply
    assert old.root.exists() or reply['removed'] > 0, (
        f'the pre-upgrade record ({old.root.name[:8]}...) was removed whole, receipt included, but the reply is {reply}')


def test_legacy_rmtree_failure_after_its_content_was_removed_is_not_reported_as_nothing_deleted(files):
    """R3-1 (a): with a held lock in the legacy folder, the legacy _delete_one removes the pre-upgrade runs and writes
    a deletion_requested receipt under the legacy id; only the rmtree of the folder then fails. The reply says
    'removed': 0 and the MCP summary "Nothing was deleted.", although the pre-upgrade run files are gone."""
    project, current, current_run, old, old_run = _both(files)
    lock = old.root / ('held' + policy.LOCK)
    lock.write_text('', encoding='utf-8')
    with open(lock, 'r+b'):
        reply = lifecycle.delete(project, scope='project', by='Reviewer', now=T0)
    assert reply['status'] == 'incomplete', reply
    assert os.path.lexists(current.run_chain(TASK, current_run).path)       # LC3-2 holds for the current record
    legacy_receipts = [r['reason'] for r in lifecycle.receipts(base_id(files / 'Repo'))] if old.root.exists() else []
    assert os.path.lexists(old.run_chain(TASK, old_run).path) or reply['removed'] > 0, (
        f'the pre-upgrade run was removed (legacy receipts {legacy_receipts}) but the reply is {reply}')


def test_mcp_summary_says_nothing_was_deleted_after_the_legacy_record_is_gone(files, accepted_cloud_dialog):
    """R3-1 through the surface of record: g6_workflow_delete says "Nothing was deleted." while the pre-upgrade
    record is gone (mcp/workflow.py:432-434 keys the summary on status alone)."""
    pytest.importorskip('fastmcp')
    from g6.mcp import build_server
    from tests.workflow.kit import call, make_repo

    repo = make_repo(files / 'Repo')
    project = rec.project_id(repo)
    accepted_cloud_dialog(rec.workflow_source(project), 'openai:codex', text='workflow record')
    current = rec.ProjectRecord(project)
    current_run = started(current, 'new-session')
    old = rec.ProjectRecord(base_id(repo))
    started(old)

    async def handler(message, response_type, params, context):
        return {'confirm': 'delete', 'name': 'Reviewer'}
    with open(current.run_chain(TASK, current_run).path, 'r+b'):
        reply = call(build_server(), 'g6_workflow_delete', {'repo': str(repo), 'scope': 'project'}, handler=handler)
    said = json.dumps(reply)
    assert reply['result']['status'] == 'incomplete', reply
    assert old.root.exists() or 'Nothing was deleted' not in said, (
        'the pre-upgrade record is gone, yet the reply says "Nothing was deleted."')
