# SPDX-License-Identifier: Apache-2.0
"""Follow-up 2: grants, empty retrieval pools and surviving over-refusal mutants."""
import os
import hashlib
import copy
import pickle
import subprocess
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.context.retrieve import Retriever
from g6.context.workspace import Workspace
from g6.core import cloud_consent as cloud, consent_callers, semantic
from g6.core.llm import FakeLLM
from g6.core.storage import contained
from g6.harness.workflow import lifecycle, policy, record


@pytest.fixture
def lane_files(tmp_path):
    return tmp_path


@pytest.fixture
def transport(monkeypatch):
    def make(roots):
        caller = FakeLLM(default='{"value":["0"]}')
        provider = 'endpoint:' + 'a' * 64
        destination = consent_callers.destination
        monkeypatch.setattr(consent_callers, 'destination', lambda c:
                            SimpleNamespace(local=False, provider=provider) if c is caller else destination(c))
        grants = {'model_inputs', *(cloud.repository_source(root) for root in roots)}
        monkeypatch.setattr(cloud, 'is_granted', lambda source, recipient:
                            source in grants and recipient == provider)
        sent = []

        def complete(system, user, **kwargs):
            sent.append(user)
            return '{"value":["0"]}'

        monkeypatch.setattr(consent_callers, 'guard', lambda c: SimpleNamespace(complete=complete))
        return caller, sent
    return make


def test_two_root_file_in_second_root_sends_once(lane_files, transport):
    first, second = lane_files / 'first', lane_files / 'second'
    first.mkdir()
    second.mkdir()
    text = 'ledger second root origin 2424'
    (second / 'note.md').write_text(text, encoding='utf-8')
    caller, sent = transport((first, second))
    with semantic.request(llm=caller):
        found = Retriever((first, second)).retrieve('ledger')
    assert len(sent) == 1 and text in sent[0]
    assert found.candidates


@pytest.mark.parametrize('reader', ['retriever', 'workspace'])
def test_bom_text_is_the_same_under_a_caller(lane_files, reader):
    directory = lane_files if reader == 'retriever' else lane_files / 'memory'
    directory.mkdir(exist_ok=True)
    text = 'ledger BOM origin 4747\r\nsecond line\r'
    (directory / 'note.md').write_text(text, encoding='utf-8-sig', newline='')
    if reader == 'retriever':
        def read():
            return [(h.identity, h.snippet) for h in Retriever(lane_files).retrieve('ledger').candidates]
    else:
        def read():
            return [item.value for item in Workspace(lane_files).memory_items('ledger')]
    offline = read()
    with semantic.request(llm=FakeLLM(default='invalid reply')):
        observed = read()
    assert observed == offline
    assert offline and '\ufeff' not in str(observed)


@pytest.mark.parametrize('reader', ['no-terms', 'no-files', 'no-notes'])
def test_empty_retrieval_pool_keeps_floor_without_sending(lane_files, transport, reader):
    if reader == 'no-notes':
        (lane_files / 'memory' / 'exemplars').mkdir(parents=True)

        def read():
            return Workspace(lane_files).memory_items('ledger')
    else:
        if reader == 'no-terms':
            (lane_files / 'note.md').write_text('ledger inside', encoding='utf-8')

        def read():
            return Retriever(lane_files).retrieve('ab' if reader == 'no-terms' else 'ledger').candidates
    offline = read()
    caller, sent = transport((lane_files,))
    with semantic.request(llm=caller) as scope:
        assert read() == offline
    assert not sent and scope.calls == scope.sends == 0


@pytest.mark.skipif(os.name != 'nt', reason='Windows drive-letter normalization')
def test_repository_id_preserves_folder_case_and_folds_only_drive(lane_files):
    repo = lane_files / 'Repo'
    repo.mkdir()
    words = str(repo)
    expected = 'repository:' + cloud.sha256(words[:1].upper() + words[1:])
    assert cloud.repository_source(repo) == expected
    assert cloud.repository_source(words[:1].lower() + words[1:]) == expected


def legacy_id(repo):
    # repository_source at 60e0fada, before RV4-2: keep this independent of the repair.
    given = Path(repo)
    root = given.anchor if given.is_absolute() else Path.cwd()
    resolved = contained(root, repo, refuse_links=True)
    return hashlib.sha256(os.path.normcase(str(resolved)).encode('utf-8')).hexdigest()


def test_legacy_id_matches_repository_source_at_60e0fada(lane_files):
    repo = lane_files / 'Repo'
    repo.mkdir()
    assert record.legacy_project_id(repo) == legacy_id(repo)


@pytest.mark.skipif(os.name != 'nt', reason='Windows repository id upgrade')
@pytest.mark.parametrize('operation', ['delete', 'expire'])
def test_workflow_cleanup_reaches_both_ids_without_new_reads(lane_files, monkeypatch, operation):
    from tests.workflow.kit import T0, TASK, event, started

    monkeypatch.setenv('G6_HOME', str(lane_files / 'home'))
    repo = lane_files / 'Repo'
    repo.mkdir()
    project = record.project_id(repo)
    legacy = legacy_id(repo)
    assert project != legacy
    current = record.ProjectRecord(project)
    current_run = started(current, 'new-session')
    old = record.ProjectRecord(legacy)
    run = started(old)
    old.annotate(event(run, 'annotation', project=legacy, provenance='attributed_label',
                       data={'note': 'before upgrade', 'by': 'Fixture'}))
    assert [e.run for e in record.ProjectRecord(project).events()] == [current_run]
    if operation == 'delete':
        reply = lifecycle.delete(project, scope='project', by='Fixture', now=T0)
        assert reply['status'] == 'deleted'
        assert not old.root.exists()
    else:
        reply = lifecycle.expire(project, now=T0 + timedelta(days=3660))
        assert reply['status'] == 'expired'
    assert not old.annotation_chain(TASK).path.exists()
    assert not old.run_chain(TASK, run).path.exists()
    assert not current.run_chain(TASK, current_run).path.exists()


@pytest.mark.skipif(os.name != 'nt', reason='Windows repository id upgrade')
def test_workflow_cleanup_never_creates_a_legacy_record(lane_files, monkeypatch):
    monkeypatch.setenv('G6_HOME', str(lane_files / 'home'))
    repo = lane_files / 'Repo'
    repo.mkdir()
    project = record.project_id(repo)
    old = record.ProjectRecord(legacy_id(repo)).root
    assert not old.exists()
    assert lifecycle.delete(project, scope='project', by='Fixture')['status'] == 'deleted'
    assert not old.exists()


@pytest.mark.skipif(os.name != 'nt', reason='Windows repository id upgrade')
def test_workflow_legacy_removal_failure_is_incomplete(lane_files, monkeypatch):
    # LEAD NOTE 2026-12-03 (rc-0.4.0 merge of #63 with W5): W5 removes a record's contents through its own link-safe
    # walk, not shutil.rmtree, so patching rmtree no longer blocks the removal it was written to block. The legacy
    # file is now held open, which Windows refuses to delete (as tests/_review_lcfu2r4 does). Assertions unchanged.
    monkeypatch.setenv('G6_HOME', str(lane_files / 'home'))
    repo = lane_files / 'Repo'
    repo.mkdir()
    project = record.project_id(repo)
    old = record.ProjectRecord(legacy_id(repo))
    task = old.root / 'tasks' / ('a' * 64)
    task.mkdir(parents=True)
    (task / policy.ANNOTATIONS).write_text('old record', encoding='utf-8')
    with open(task / policy.ANNOTATIONS, 'r+b'):
        reply = lifecycle.delete(project, scope='project', by='Fixture')
    assert reply['status'] == 'incomplete'
    assert (task / policy.ANNOTATIONS).exists()


@pytest.mark.skipif(os.name != 'nt', reason='Windows repository id upgrade')
def test_project_deletion_with_mcp_ident_removes_legacy_folder(lane_files, monkeypatch):
    """W3: forwarding the current ident to the legacy deletion leaves its folder behind."""
    from tests.workflow.kit import T0, TASK, started

    monkeypatch.setenv('G6_HOME', str(lane_files / 'home'))
    repo = lane_files / 'Repo'
    repo.mkdir()
    project = record.project_id(repo)
    old = record.ProjectRecord(legacy_id(repo))
    run = started(old)
    reply = lifecycle.delete(project, scope='project', ident=project, by='Fixture', now=T0)
    assert reply['status'] == 'deleted'
    assert not os.path.lexists(old.run_chain(TASK, run).path)
    assert not old.root.exists()


@pytest.mark.skipif(os.name != 'nt', reason='Windows held file without delete sharing')
def test_legacy_folder_lock_failure_preserves_current_record(lane_files, monkeypatch):
    """W4 / LC3-2: a held legacy lock must return incomplete and preserve the current record."""
    from tests.workflow.kit import T0, TASK, started

    monkeypatch.setenv('G6_HOME', str(lane_files / 'home'))
    repo = lane_files / 'Repo'
    repo.mkdir()
    project = record.project_id(repo)
    current = record.ProjectRecord(project)
    current_run = started(current, 'new-session')
    old = record.ProjectRecord(legacy_id(repo))
    started(old)
    lock = old.root / ('held' + policy.LOCK)
    lock.write_text('', encoding='utf-8')
    with open(lock, 'r+b'):
        reply = lifecycle.delete(project, scope='project', by='Fixture', now=T0)
    # LEAD NOTE 2026-12-02 (ruling LC4-3)
    assert reply['status'] == 'incomplete' and reply['removed'] == 1
    assert old.root.exists()
    assert current.run_chain(TASK, current_run).path.exists()
    assert not lifecycle.receipts(project)


@pytest.mark.skipif(os.name != 'nt', reason='Windows repository id upgrade')
def test_expiry_counts_events_present_only_under_legacy_id(lane_files, monkeypatch):
    """W8: counting only the current id falsely reports no expiry for legacy-only events."""
    from tests.workflow.kit import T0, TASK, started

    monkeypatch.setenv('G6_HOME', str(lane_files / 'home'))
    repo = lane_files / 'Repo'
    repo.mkdir()
    project = record.project_id(repo)
    old = record.ProjectRecord(legacy_id(repo))
    run = started(old)
    reply = lifecycle.expire(project, now=T0 + timedelta(days=3660))
    assert reply['status'] == 'expired' and reply['removed'] >= 1
    assert not os.path.lexists(old.run_chain(TASK, run).path)
    assert not record.ProjectRecord(project).root.exists()


@pytest.mark.parametrize('clone', [copy.copy, copy.deepcopy, lambda value: pickle.loads(pickle.dumps(value))],
                         ids=['copy', 'deepcopy', 'pickle'])
def test_project_id_copy_keeps_legacy_cleanup_identity(clone):
    project = record._ProjectId('a' * 64, 'b' * 64)
    copied = clone(project)
    assert copied == project
    assert record.cleanup_ids(copied) == ('a' * 64, 'b' * 64)


@pytest.mark.skipif(os.name != 'nt', reason='Windows repository id upgrade')
def test_unreadable_legacy_registry_refuses_after_current_deletion(lane_files, monkeypatch):
    """LC3-1: unreadable earlier state cannot keep a current source active or claim full deletion."""
    from g6._context_engine import _engine as engine
    from g6._context_engine._registry import ProjectStore, Refused, STATE
    from tests.knowledge.corpus.rig import make

    rig = make(lane_files, monkeypatch, name='Repo')
    source = rig.add(backends=())['source']
    old = ProjectStore(replace(rig.binding, project=legacy_id(rig.project)))
    old.folder.mkdir(parents=True)
    old.path.write_bytes(b'not a database ' * 64)
    with pytest.raises(Refused) as refused:
        engine.delete(rig.local('delete'), source, complete=True, attribution='Fixture')
    assert refused.value.code == STATE
    assert 'earlier registry could not be read' in refused.value.reason
    current = ProjectStore(rig.binding)
    assert current.registration(source).state == 'deleted'
    assert not current.pending_removals()


@pytest.mark.parametrize('operation', ['repository_source', 'legacy_project_id'])
@pytest.mark.parametrize('failure', ['Refused', 'PathRefused', 'OSError'])
def test_legacy_id_lookup_failure_does_not_block_current_deletion(lane_files, monkeypatch, operation, failure):
    from g6._context_engine import _engine as engine
    from g6._context_engine._registry import ProjectStore, Refused, STATE
    from g6.core.storage import PathRefused
    from tests.knowledge.corpus.rig import make

    rig = make(lane_files, monkeypatch, name='Repo')
    source = rig.add(backends=())['source']
    error = {'Refused': Refused(STATE, 'fixture refused'), 'PathRefused': PathRefused('fixture link'),
             'OSError': OSError('fixture unavailable')}[failure]

    def unavailable(*args, **kwargs):
        raise error

    monkeypatch.setattr(cloud if operation == 'repository_source' else record, operation, unavailable)
    with pytest.raises(Refused) as refused:
        engine.delete(rig.local('delete'), source, complete=True, attribution='Fixture')
    assert refused.value.code == STATE
    assert 'earlier registry could not be read' in refused.value.reason
    assert ProjectStore(rig.binding).registration(source).state == 'deleted'


@pytest.mark.skipif(os.name != 'nt', reason='Windows repository id upgrade')
@pytest.mark.parametrize('both', [False, True])
def test_knowledge_deletion_reaches_legacy_registration_only_for_cleanup(lane_files, monkeypatch, both):
    from g6._context_engine import _engine as engine
    from g6._context_engine._registry import ProjectStore
    from g6._context_engine._scope import access
    from tests.knowledge.corpus import SUBJECTS
    from tests.knowledge.corpus.rig import NOW, make

    rig = make(lane_files, monkeypatch, name='Repo')
    current = rig.binding
    rig.binding = replace(current, project=legacy_id(rig.project))
    source = rig.add(backends=())['source']
    old = ProjectStore(rig.binding)
    rig.binding = current
    assert rig.items(SUBJECTS[0]) == []
    if both:
        # The same registration may exist under both ids. Both deletions must finish.
        import shutil
        shutil.copytree(old.folder, ProjectStore(current).folder)
    reply = engine.delete(access(current, 'delete', 'local'), source, complete=True, attribution='Fixture')
    assert reply['state'] == 'deleted' and reply['audit_copies'] == 'removed'
    assert old.registration(source).state == 'deleted'
    assert not old.members(old.published().number)
    assert not old.pending_removals()
    assert not rig.items(SUBJECTS[0], clock=lambda: NOW)


@pytest.mark.skipif(os.name != 'nt', reason='Windows repository id upgrade')
def test_knowledge_deletion_reports_legacy_held_index(lane_files, monkeypatch):
    from g6._context_engine import _engine as engine, _jobs
    from tests.knowledge.corpus.rig import make

    rig = make(lane_files, monkeypatch, name='Repo')
    current = rig.binding
    rig.binding = replace(current, project=legacy_id(rig.project))
    source = rig.add(backends=())['source']
    held = [{'backend': 'elastic_managed', 'index': 'legacy-index', 'records_sent': 1}]
    monkeypatch.setattr(_jobs, 'held', lambda store, ident: held)
    rig.binding = current
    reply = engine.delete(rig.local('delete'), source, complete=True, attribution='Fixture')
    assert reply['held_elsewhere'] == held
    assert 'legacy-index' in reply['note']


@pytest.mark.skipif(os.name != 'nt', reason='Windows repository id upgrade')
def test_knowledge_legacy_pending_removal_never_reports_deleted(lane_files, monkeypatch):
    from g6._context_engine import _engine as engine
    from g6._context_engine._registry import ProjectStore, Refused
    from tests.knowledge.corpus.rig import make

    rig = make(lane_files, monkeypatch, name='Repo')
    current = rig.binding
    rig.binding = replace(current, project=legacy_id(rig.project))
    source = rig.add(backends=())['source']
    old = ProjectStore(rig.binding)
    blocked = old.index_path('sqlite', old.published().number)
    remove = ProjectStore.remove_file

    def cannot_remove(store, path):
        if path == blocked:
            store.pend([path])
            return False
        return remove(store, path)

    monkeypatch.setattr(ProjectStore, 'remove_file', cannot_remove)
    rig.binding = current
    with pytest.raises(Refused) as refused:
        engine.delete(rig.local('delete'), source, complete=True, attribution='Fixture')
    assert refused.value.code == engine.DELETION_PENDING
    assert blocked.exists()
    monkeypatch.setattr(ProjectStore, 'remove_file', remove)
    assert engine.delete(rig.local('delete'), source, complete=True, attribution='Fixture')['state'] == 'deleted'
    assert not blocked.exists()


@pytest.fixture
def lane_case_sensitive(lane_files):
    folder = lane_files / 'P'
    folder.mkdir()
    done = subprocess.run(['fsutil.exe', 'file', 'setCaseSensitiveInfo', str(folder), 'enable'],
                          capture_output=True, text=True)
    if done.returncode:
        pytest.skip(f'sandbox-limited: {done.stdout.strip()} {done.stderr.strip()}')
    return folder


@pytest.fixture
def lane_junction():
    import _winapi
    made = []

    def make(link, target):
        try:
            _winapi.CreateJunction(str(target), str(link))
        except OSError as error:
            pytest.skip(f'sandbox-limited: {error}')
        made.append(link)
    yield make
    for link in made:
        if link.is_junction():
            os.rmdir(link)


@pytest.mark.skipif(os.name != 'nt', reason='Windows case-sensitive roots')
def test_second_root_case_variant_keeps_its_own_origin(lane_case_sensitive, transport):
    repo, other = lane_case_sensitive / 'Repo', lane_case_sensitive / 'repo'
    repo.mkdir()
    other.mkdir()
    (other / 'note.md').write_text('ledger external origin', encoding='utf-8')
    caller, sent = transport((repo,))
    with semantic.request(llm=caller):
        text, refs = semantic.read_text(other / 'note.md', (repo, other))
    assert text == 'ledger external origin'
    assert {r.source_id for r in refs} == {cloud.repository_source(other)}
    assert not sent


@pytest.mark.skipif(os.name != 'nt', reason='real Windows junction at read')
def test_junction_at_read_with_real_root_at_final_path_is_unknown(lane_case_sensitive, lane_junction, monkeypatch):
    from g6.core import storage

    repo, parked, outside = (lane_case_sensitive / name for name in ('Repo', 'parked', 'repo'))
    repo.mkdir()
    outside.mkdir()
    (repo / 'note.md').write_text('ledger inside origin', encoding='utf-8')
    (outside / 'note.md').write_text('ledger external origin', encoding='utf-8')

    def to_junction():
        if not repo.is_junction():
            repo.rename(parked)
            lane_junction(repo, outside)

    def to_real():
        if repo.is_junction():
            os.rmdir(repo)
        if parked.exists():
            parked.rename(repo)

    stage = 0
    boundary, walk = cloud.boundary_sources, storage.contained

    def boundary_hook(*args, **kwargs):
        nonlocal stage
        if stage == 0 and kwargs.get('directories'):
            to_real()
            stage = 1
        return boundary(*args, **kwargs)

    def contained_hook(root, raw, **kwargs):
        nonlocal stage
        if stage == 1 and Path(raw).name == 'note.md':
            try:
                return walk(root, raw, **kwargs)
            finally:
                to_junction()
                stage = 2
        return walk(root, raw, **kwargs)

    monkeypatch.setattr(cloud, 'boundary_sources', boundary_hook)
    monkeypatch.setattr(storage, 'contained', contained_hook)
    try:
        to_junction()
        with semantic.request(llm=FakeLLM()):
            text, refs = semantic.read_text(repo / 'note.md', (repo,))
        assert stage in (1, 2) and text == 'ledger external origin'
        assert refs == (cloud.UNKNOWN,)
    finally:
        to_real()


@pytest.mark.skipif(os.name != 'nt', reason='Windows lower-case drive')
def test_lower_drive_root_binds(lane_files):
    words = str(lane_files)
    root = words[:1].lower() + words[1:]
    (lane_files / 'note.md').write_text('ledger origin', encoding='utf-8')
    with semantic.request(llm=FakeLLM()):
        text, refs = semantic.read_text(Path(root) / 'note.md', (root,))
    assert text == 'ledger origin'
    assert {r.source_id for r in refs} == {cloud.repository_source(lane_files)}


def test_filesystem_root_binds_without_an_extra_separator(lane_files):
    note = lane_files / 'note.md'
    note.write_text('ledger origin', encoding='utf-8')
    root = Path(note.anchor)
    with semantic.request(llm=FakeLLM()):
        text, refs = semantic.read_text(note, (root,))
    assert text == 'ledger origin'
    assert {r.source_id for r in refs} == {cloud.repository_source(root)}


@pytest.mark.skipif(os.name != 'nt', reason='Windows repository id upgrade')
@pytest.mark.parametrize('failure', ['unopenable', 'TypeError', 'ValidationError', 'OSError'])
def test_legacy_lookup_exception_deletes_current_before_refusing(lane_files, monkeypatch, failure):
    """LC4-1/2: every ordinary legacy lookup failure leaves current deletion intact and tells the truth."""
    from pydantic import BaseModel, ValidationError
    from g6._context_engine import _engine as engine
    from g6._context_engine._registry import ProjectStore, Refused, STATE
    from tests.knowledge.corpus import SUBJECTS
    from tests.knowledge.corpus.rig import make

    rig = make(lane_files, monkeypatch, name='Repo')
    source = rig.add(backends=())['source']
    old = ProjectStore(replace(rig.binding, project=legacy_id(rig.project)))
    if failure == 'unopenable':
        old.path.mkdir(parents=True)
        error_class = 'OperationalError'
    else:
        class Row(BaseModel):
            count: int

        try:
            Row(count='malformed')
        except ValidationError as exc:
            malformed = exc
        error = {'TypeError': TypeError(str(old.path)), 'ValidationError': malformed,
                 'OSError': OSError(str(old.path))}[failure]
        lookup = ProjectStore.registration

        def broken(store, ident):
            if store.binding.project == old.binding.project:
                raise error
            return lookup(store, ident)

        monkeypatch.setattr(ProjectStore, 'registration', broken)
        error_class = failure
    for _ in range(2):
        with pytest.raises(Refused) as refused:
            engine.delete(rig.local('delete'), source, complete=True, attribution='Fixture')
        assert refused.value.code == STATE
        reason = refused.value.reason
        assert 'deleted' in reason and 'removed from search' in reason
        assert 'before the upgrade' in reason and error_class in reason
        assert 'not reported complete' in reason
        assert 'run the deletion again' not in reason and 'verified' not in reason.lower()
        assert str(old.path) not in reason
        assert ProjectStore(rig.binding).registration(source).state == 'deleted'
        assert not rig.items(SUBJECTS[0])


def _lane_both_records(lane_files, monkeypatch):
    from tests.workflow.kit import started

    monkeypatch.setenv('G6_HOME', str(lane_files / 'home'))
    monkeypatch.setenv('G6_WORKFLOW_RECORD', 'on')
    repo = lane_files / 'Repo'
    repo.mkdir()
    project = record.project_id(repo)
    current, old = record.ProjectRecord(project), record.ProjectRecord(legacy_id(repo))
    current_run = started(current, 'new-session')
    old_run = started(old)
    return project, current, current_run, old, old_run


@pytest.mark.skipif(os.name != 'nt', reason='Windows held files and repository id upgrade')
def test_current_failure_counts_legacy_removal_and_retry_counts_only_retry(lane_files, monkeypatch):
    """LC4-3 and L4: an early return is required for a CURRENT failure too."""
    from tests.workflow.kit import T0, TASK

    project, current, current_run, old, old_run = _lane_both_records(lane_files, monkeypatch)
    with open(current.run_chain(TASK, current_run).path, 'r+b'):
        reply = lifecycle.delete(project, scope='project', by='Fixture', now=T0)
    assert reply['status'] == 'incomplete'
    assert not old.root.exists() and reply['removed'] > 0
    assert 'pre-upgrade record' in reply['why'] and 'removed' in reply['why']
    assert 'no receipt' in reply['why'].lower() and 'receipt' not in reply
    assert os.path.lexists(current.run_chain(TASK, current_run).path)
    again = lifecycle.delete(project, scope='project', by='Fixture', now=T0)
    assert again['status'] == 'deleted' and again['removed'] > 0
    assert 'this run' in again['why']
    assert again['receipt'] == lifecycle.receipts(project)[-1]


@pytest.mark.skipif(os.name != 'nt', reason='Windows held files and repository id upgrade')
def test_legacy_folder_failure_counts_removed_content_and_names_kept_receipt(lane_files, monkeypatch):
    """LC4-3: the final rmtree may fail after _delete_one already removed legacy content."""
    from tests.workflow.kit import T0, TASK

    project, current, current_run, old, old_run = _lane_both_records(lane_files, monkeypatch)
    lock = old.root / ('held' + policy.LOCK)
    lock.write_text('', encoding='utf-8')
    with open(lock, 'r+b'):
        reply = lifecycle.delete(project, scope='project', by='Fixture', now=T0)
    assert reply['status'] == 'incomplete' and reply['removed'] > 0
    assert not os.path.lexists(old.run_chain(TASK, old_run).path)
    assert os.path.lexists(current.run_chain(TASK, current_run).path)
    assert 'pre-upgrade record' in reply['why'] and 'partly removed' in reply['why']
    kept = lifecycle.receipts(old.project)
    if kept:
        assert reply['receipt'] in kept and 'receipt is still kept' in reply['why']
    else:
        assert 'receipt' not in reply and 'no receipt' in reply['why'].lower()


@pytest.mark.skipif(os.name != 'nt', reason='Windows repository id upgrade')
def test_success_reply_carries_the_receipt_that_survives(lane_files, monkeypatch):
    """L3: appending legacy-first results returns the legacy receipt that rmtree removed."""
    from tests.workflow.kit import T0

    project, current, current_run, old, old_run = _lane_both_records(lane_files, monkeypatch)
    reply = lifecycle.delete(project, scope='project', ident=project, by='Fixture', now=T0)
    assert reply['status'] == 'deleted' and not old.root.exists()
    assert reply['receipt'] == lifecycle.receipts(project)[-1]


@pytest.mark.skipif(os.name != 'nt', reason='Windows repository id upgrade')
def test_mcp_partial_workflow_deletion_reports_progress(lane_files, monkeypatch, accepted_cloud_dialog):
    pytest.importorskip('fastmcp')
    import json
    from g6.mcp import build_server
    from tests.workflow.kit import TASK, call

    project, current, current_run, old, old_run = _lane_both_records(lane_files, monkeypatch)
    accepted_cloud_dialog(record.workflow_source(project), 'openai:codex', text='workflow record')

    async def handler(message, response_type, params, context):
        return {'confirm': 'delete', 'name': 'Fixture'}

    with open(current.run_chain(TASK, current_run).path, 'r+b'):
        reply = call(build_server(), 'g6_workflow_delete',
                     {'repo': str(lane_files / 'Repo'), 'scope': 'project'}, handler=handler)
    assert reply['result']['status'] == 'incomplete' and reply['result']['removed'] > 0
    said = json.dumps(reply)
    assert 'Part of the record was deleted' in said and 'deletion is not complete' in said
    assert 'Nothing was deleted' not in said


@pytest.mark.skipif(os.name != 'nt', reason='Windows repository id upgrade')
def test_mcp_deletes_legacy_only_registration_without_granting_new_reads(lane_files, monkeypatch):
    pytest.importorskip('fastmcp')
    from g6._context_engine._registry import ProjectStore
    from g6._context_engine._scope import consent_scope
    from g6.mcp import build_server
    from tests.core.test_mcp_knowledge import Dialog, call
    from tests.knowledge.corpus import SUBJECTS
    from tests.knowledge.corpus.rig import make, serve

    rig = make(lane_files, monkeypatch, name='Repo')
    serve(rig, monkeypatch)
    current = rig.binding
    rig.binding = replace(current, project=legacy_id(rig.project))
    source = rig.add(backends=())['source']
    old = ProjectStore(rig.binding)
    rig.binding = current
    assert not rig.items(SUBJECTS[0])
    dialog = Dialog()
    reply = call(build_server(), 'g6_knowledge_delete', {'source': source, 'complete': True}, dialog).data
    assert reply['ok'] is True and old.registration(source).state == 'deleted'
    assert dialog.questions
    assert not rig.items(SUBJECTS[0])
    assert not cloud.is_granted(consent_scope(source), 'anthropic:claude_code')


@pytest.mark.skipif(os.name != 'nt', reason='Windows repository id upgrade')
def test_mcp_unknown_source_with_unreadable_legacy_registry_refuses_source(lane_files, monkeypatch):
    pytest.importorskip('fastmcp')
    from g6._context_engine._registry import ProjectStore
    from g6.mcp import build_server
    from tests.core.test_mcp_knowledge import Dialog, call
    from tests.knowledge.corpus.rig import make, serve

    rig = make(lane_files, monkeypatch, name='Repo')
    serve(rig, monkeypatch)
    old = ProjectStore(replace(rig.binding, project=legacy_id(rig.project)))
    old.path.mkdir(parents=True)
    dialog = Dialog()
    reply = call(build_server(), 'g6_knowledge_delete', {'source': 'src-unknown'}, dialog).data
    assert reply['ok'] is False and 'G6_E_KNOWLEDGE_SOURCE' in reply['error']
    assert 'earlier registry could not be checked' in reply['error']
    assert 'OperationalError' in reply['error'] and str(old.path) not in reply['error']
    assert not dialog.questions
