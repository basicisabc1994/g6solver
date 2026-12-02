"""Review 2 of follow-up 2: workflow cleanup under the pre-upgrade (case-folded) repository id."""
import hashlib
import os
from datetime import timedelta
from pathlib import Path

import pytest

from g6.core.storage import contained
from g6.harness.workflow import lifecycle, policy, record as rec
from tests.workflow.kit import T0, TASK, started

pytestmark = pytest.mark.skipif(os.name != 'nt', reason='Windows repository id upgrade')


def base_id(repo):
    """repository_source's hash at 60e0fada, copied here so it does not depend on the repair."""
    given = Path(repo)
    root = given.anchor if given.is_absolute() else Path.cwd()
    return hashlib.sha256(os.path.normcase(str(contained(root, repo, refuse_links=True))).encode('utf-8')).hexdigest()


def _repo(files, name='Repo'):
    repo = files / name
    repo.mkdir()
    return repo


# -- controls: what the repair claims, and holds ------------------------------------------------------------------
def test_control_legacy_lock_held_open_reports_incomplete(files):
    repo = _repo(files)
    project = rec.project_id(repo)
    old = rec.ProjectRecord(base_id(repo))
    started(old)
    lock = old.root / ('held' + policy.LOCK)
    lock.write_text('', encoding='utf-8')
    with open(lock, 'r+b'):          # a real handle without delete sharing: rmtree of the legacy folder fails
        reply = lifecycle.delete(project, scope='project', by='Reviewer', now=T0)
    assert reply['status'] == 'incomplete', reply
    assert old.root.exists()


def test_control_expiry_with_only_legacy_events(files):
    repo = _repo(files)
    project = rec.project_id(repo)
    old = rec.ProjectRecord(base_id(repo))
    run = started(old)
    reply = lifecycle.expire(project, now=T0 + timedelta(days=3660))
    assert reply['status'] == 'expired' and reply['removed'] >= 1, reply
    assert not os.path.lexists(old.run_chain(TASK, run).path)
    assert not rec.ProjectRecord(project).root.exists()


def test_control_task_present_only_under_the_legacy_id(files):
    repo = _repo(files)
    project = rec.project_id(repo)
    old = rec.ProjectRecord(base_id(repo))
    run = started(old)
    reply = lifecycle.delete(project, scope='task', ident=TASK, by='Reviewer', now=T0)
    assert reply['status'] == 'deleted', reply
    assert not os.path.lexists(old.run_chain(TASK, run).path)


def test_control_project_deleted_twice(files):
    repo = _repo(files)
    project = rec.project_id(repo)
    old = rec.ProjectRecord(base_id(repo))
    started(old)
    started(rec.ProjectRecord(project), 'new-session')
    assert lifecycle.delete(project, scope='project', by='Reviewer', now=T0)['status'] == 'deleted'
    assert not old.root.exists()
    again = lifecycle.delete(project, scope='project', by='Reviewer', now=T0)
    assert again['status'] == 'deleted' and again['removed'] == 0, again
    assert not old.root.exists()


def test_control_project_deletion_named_as_the_mcp_tool_names_it(files):
    """g6_workflow_delete passes ident=project for scope project (mcp/workflow.py:412); the lane tests pass no ident.
    Kills mutant W3 (the legacy deletion handed the current id as its ident), which every committed test misses."""
    repo = _repo(files)
    project = rec.project_id(repo)
    old = rec.ProjectRecord(base_id(repo))
    run = started(old)
    reply = lifecycle.delete(project, scope='project', ident=project, by='Reviewer', now=T0)
    assert reply['status'] == 'deleted', reply
    assert not os.path.lexists(old.run_chain(TASK, run).path)
    assert not old.root.exists()


def test_control_drive_letter_spelling_gives_the_same_ids(files):
    repo = _repo(files)
    words = str(repo)
    lower, upper = rec.project_id(words[:1].lower() + words[1:]), rec.project_id(words[:1].upper() + words[1:])
    assert lower == upper and lower.legacy == upper.legacy == base_id(repo) != lower


def test_control_lower_case_path_still_has_a_distinct_legacy_id(files):
    repo = _repo(files, 'repo')
    project = rec.project_id(repo)
    assert rec.cleanup_ids(project) == (project, base_id(repo))


# -- findings ---------------------------------------------------------------------------------------------------
def test_an_incomplete_reply_does_not_hide_a_current_record_already_deleted(files):
    """Finding R2-2: delete removes the current record (and writes its deletion receipt) before it tries the legacy
    folder; when the legacy folder cannot be removed the reply says 'incomplete', 'removed': 0, and the MCP tool
    tells the person "Nothing was deleted.", although the current record is gone."""
    repo = _repo(files)
    project = rec.project_id(repo)
    current = rec.ProjectRecord(project)
    current_run = started(current, 'new-session')
    old = rec.ProjectRecord(base_id(repo))
    started(old)
    lock = old.root / ('held' + policy.LOCK)
    lock.write_text('', encoding='utf-8')
    with open(lock, 'r+b'):
        reply = lifecycle.delete(project, scope='project', by='Reviewer', now=T0)
    assert reply['status'] == 'incomplete', reply
    current_gone = not os.path.lexists(current.run_chain(TASK, current_run).path)
    receipts = [r['reason'] for r in lifecycle.receipts(project)]
    assert not current_gone or reply['removed'] > 0, (
        f'the current record was deleted (receipts {receipts}) but the reply says {reply}')


def test_case_variant_folders_share_one_legacy_record_and_the_limit_says_so(case_sensitive):
    """Finding R2-3: on a case-sensitive folder, P\\Repo and P\\repo are two repositories with two current ids but one
    pre-upgrade id; deleting Repo's record removes what repo's sessions wrote before the upgrade. The project_id
    Limit does not name this."""
    repo, other = _repo(case_sensitive, 'Repo'), _repo(case_sensitive, 'repo')
    assert rec.project_id(repo) != rec.project_id(other)
    assert base_id(repo) == base_id(other)
    old = rec.ProjectRecord(base_id(other))
    run_of_other = started(old, 'written-by-the-other-folder')
    assert lifecycle.delete(rec.project_id(repo), scope='project', by='Reviewer', now=T0)['status'] == 'deleted'
    assert not os.path.lexists(old.run_chain(TASK, run_of_other).path)   # the other repository's old record is gone
    limit = ' '.join((rec.project_id.__doc__ or '').split()).lower()
    assert 'case' in limit and ('share' in limit or 'both' in limit), limit
