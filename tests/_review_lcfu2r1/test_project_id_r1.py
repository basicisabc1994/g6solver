"""Review 1 of semantic seam follow-up 2: RV4-2 also re-keys persisted per-project state, not only grants.

The workflow record (on by default since 0.3.0) keeps each project's events under G6_HOME/workflow/<project id>, and
the project id is the hash in repository_source. 60e0fada hashed os.path.normcase(resolved); 684bdd6c hashes the
exact case. A record written before the change is no longer reached by G6's own delete (or expire) for that
repository: the person's deletion request reports 'deleted' while the earlier events stay on disk. The
repository_source Limit names only grants.
"""
import hashlib
import os
from pathlib import Path

import pytest

from g6.core import cloud_consent as cloud
from g6.harness.workflow import lifecycle, policy
from g6.harness.workflow.record import project_id


def _legacy_id(repo):
    resolved = Path(cloud.repository_source.__globals__['contained'](Path(repo).anchor, repo, refuse_links=True))
    return hashlib.sha256(os.path.normcase(str(resolved)).encode('utf-8')).hexdigest()


@pytest.mark.skipif(os.name != 'nt', reason='Windows case folding')
@pytest.mark.parametrize('written', ['before-upgrade', 'current-control'])
def test_deleting_a_project_record_reaches_the_record_kept_before_the_upgrade(real_files, monkeypatch, written):
    home = real_files / 'home'
    monkeypatch.setenv('G6_HOME', str(home))
    repo = real_files / 'Repo'
    repo.mkdir()
    folder = _legacy_id(repo) if written == 'before-upgrade' else project_id(repo)
    kept = home / 'workflow' / folder / 'tasks' / ('a' * 64)
    kept.mkdir(parents=True)
    (kept / 'annotations.jsonl').write_text('{"kept": "before the upgrade"}\n', encoding='utf-8')
    reply = lifecycle.delete(project_id(repo), scope='project', by='review')
    left = [p.name for p in kept.parent.parent.rglob('*') if p.is_file() and p.name != policy.RECEIPTS
            and not p.name.endswith(policy.LOCK)]
    assert not left, (f'delete for the {written} record replied {reply["status"]!r} but the record kept under the earlier project '
                      f'id holds {left}; ids equal: {project_id(repo) == _legacy_id(repo)}')
