"""Review 4 of follow-up 2: workflow deletion replies after repair 3 (LC4-3)."""
import json
import os

import pytest

from g6.harness.workflow import lifecycle, policy, record as rec
from tests._review_lcfu2r3.test_cleanup_r3 import base_id
from tests.workflow.kit import T0, TASK, started

pytestmark = pytest.mark.skipif(os.name != 'nt', reason='Windows repository id upgrade, held files')


def _both(files, *, export_in_legacy=True):
    repo = files / 'Repo'
    repo.mkdir(exist_ok=True)
    project = rec.project_id(repo)
    current = rec.ProjectRecord(project)
    current_run = started(current, 'new-session')
    old = rec.ProjectRecord(base_id(repo))
    old_run = started(old)
    if export_in_legacy:   # the readable export a person asked for before the upgrade, beside the record
        (old.root / policy.INSPECTION).write_text('{"written_at": "2026-10-01T00:00:00Z"}', encoding='utf-8')
    return repo, project, current, current_run, old, old_run


def _mcp_delete(repo, accepted_cloud_dialog):
    from g6.mcp import build_server
    from tests.workflow.kit import call

    accepted_cloud_dialog(rec.workflow_source(rec.project_id(repo)), 'openai:codex', text='workflow record')

    async def handler(message, response_type, params, context):
        return {'confirm': 'delete', 'name': 'Reviewer'}
    return call(build_server(), 'g6_workflow_delete', {'repo': str(repo), 'scope': 'project'}, handler=handler)


# -- controls --------------------------------------------------------------------------------------------------
def test_control_legacy_export_and_runs_deleted_when_nothing_is_held(files):
    repo, project, current, current_run, old, old_run = _both(files)
    reply = lifecycle.delete(project, scope='project', by='Reviewer', now=T0)
    assert reply['status'] == 'deleted' and reply['removed'] >= 3, reply
    assert not old.root.exists()


def test_control_held_legacy_run_with_no_other_legacy_file_is_nothing_deleted(files):
    """With nothing before the held file in the legacy folder, 'removed': 0 is true."""
    repo, project, current, current_run, old, old_run = _both(files, export_in_legacy=False)
    with open(old.run_chain(TASK, old_run).path, 'r+b'):
        reply = lifecycle.delete(project, scope='project', by='Reviewer', now=T0)
    assert reply['status'] == 'incomplete' and reply['removed'] == 0, reply
    assert os.path.lexists(current.run_chain(TASK, current_run).path)


# -- findings ---------------------------------------------------------------------------------------------------
# LEAD NOTE 2026-12-02 (loop closed at review 4): R4-1 (should fix) and R4-2 (minor) both say less was deleted than
# was; neither says more. They ship as known limits in docs/releases/KNOWN_LIMITS.md, and these nodes stay strict
# xfail so that a later fix shows as XPASS and the marker is then removed.
# LEAD NOTE 2026-12-03 (rc-0.4.0 merge of #63 with W5): W5's removal carries the completed count out of a failing step,
# so R4-1's three nodes XPASS(strict) outside the sandbox; R4-1 is fixed, its marker removed as planned above and its
# line taken out of KNOWN_LIMITS.md. Assertions unchanged.
R4_2 = pytest.mark.xfail(strict=True, reason='known limit R4-2: a receipts-only legacy folder removed, removed 0')


def test_legacy_step_that_fails_midway_is_not_reported_as_nothing_removed(files):
    """R4-1: the legacy _delete_one removes its targets in folder order; inspection.json goes before tasks/, then the
    held run file makes rmtree raise. _delete_one's own OSError reply is {'removed': 0} although the pre-upgrade
    export is gone, and incomplete() sums only that 0: LC4-3's count misses removal inside the failing step."""
    repo, project, current, current_run, old, old_run = _both(files)
    with open(old.run_chain(TASK, old_run).path, 'r+b'):
        reply = lifecycle.delete(project, scope='project', by='Reviewer', now=T0)
    assert reply['status'] == 'incomplete', reply
    assert os.path.lexists(current.run_chain(TASK, current_run).path)      # LC3-2 holds
    gone = not os.path.lexists(old.root / policy.INSPECTION)
    assert not gone or reply['removed'] > 0, f'the pre-upgrade inspection.json was removed, but the reply is {reply}'


def test_mcp_says_nothing_was_deleted_after_the_legacy_step_removed_the_export(files, accepted_cloud_dialog):
    """R4-1 through the surface of record: g6_workflow_delete's summary is "Nothing was deleted." (keyed on
    removed == 0) while the pre-upgrade inspection.json is gone."""
    pytest.importorskip('fastmcp')
    repo, project, current, current_run, old, old_run = _both(files)
    with open(old.run_chain(TASK, old_run).path, 'r+b'):
        reply = _mcp_delete(repo, accepted_cloud_dialog)
    said = json.dumps(reply)
    assert reply['result']['status'] == 'incomplete', reply
    gone = not os.path.lexists(old.root / policy.INSPECTION)
    assert not (gone and 'Nothing was deleted' in said), (
        'the pre-upgrade inspection.json is gone, yet the reply says "Nothing was deleted."')


def test_current_only_step_that_fails_midway_is_not_reported_as_nothing_removed(files):
    """R4-1, pre-existing form (no legacy record; the same at 60e0fada): the current _delete_one removes
    inspection.json, then a held run file stops it; the reply says 'removed': 0."""
    repo = files / 'Repo'
    repo.mkdir()
    project = rec.project_id(repo)
    current = rec.ProjectRecord(project)
    run = started(current, 'new-session')
    (current.root / policy.INSPECTION).write_text('{"written_at": "2026-10-01T00:00:00Z"}', encoding='utf-8')
    with open(current.run_chain(TASK, run).path, 'r+b'):
        reply = lifecycle.delete(project, scope='project', by='Reviewer', now=T0)
    assert reply['status'] == 'incomplete', reply
    gone = not os.path.lexists(current.root / policy.INSPECTION)
    assert not gone or reply['removed'] > 0, f'inspection.json was removed, but the reply is {reply}'


@R4_2
def test_mcp_says_nothing_was_deleted_after_the_pre_upgrade_receipts_were_removed(files, accepted_cloud_dialog):
    """R4-2: a pre-upgrade project deletion left the legacy folder with its receipts only. The next project deletion
    (nothing in the current record) removes that folder whole (rmtree, receipts included); the reply is
    {'status': 'deleted', 'removed': 0} and repair 3's summary, keyed on removed, says "Nothing was deleted."."""
    pytest.importorskip('fastmcp')
    repo = files / 'Repo'
    repo.mkdir()
    old = rec.ProjectRecord(base_id(repo))
    started(old)
    first = lifecycle._delete_one(old.project, scope='project', ident=old.project, by='Person', now=T0)
    assert first['status'] == 'deleted' and lifecycle.receipts(old.project)      # a receipts-only pre-upgrade folder
    reply = _mcp_delete(repo, accepted_cloud_dialog)
    said = json.dumps(reply)
    assert reply['result']['status'] == 'deleted', reply
    assert not (not old.root.exists() and 'Nothing was deleted' in said), (
        f'the pre-upgrade receipts folder was removed, yet the reply says "Nothing was deleted.": {reply["result"]}')
