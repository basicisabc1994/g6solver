"""Review 1 of the learning port: what each admitted outcome row and each copied-run receipt binds.

Outcome rows are admitted only on their own receipt (``outcome_history._receipt``, ``_admitted``); a copied run's
receipt binds the copy's bytes and nothing git says about a repository around it (``repo_tests._run``).
"""
import hashlib
import sys
from contextlib import contextmanager
from pathlib import Path

import pytest

from g6.core import confine
from g6.core.ledger import digest
from g6.harness import outcome_history as h
from g6.workforce import receipt_store, repo_tests as rt
from tests.harness.test_learning_review4 import REPOSITORY, memory_stores
from tests.harness.test_producer_report_paths import NODE as RUN_NODE, emit

SOURCE = 'def test_edge():\n    assert False\n'
OTHER = 'def test_edge():\n    assert True\n'
NODE = 'test_edge.py::test_edge'


SOURCE_SHA = hashlib.sha256(SOURCE.encode()).hexdigest()
OTHER_SHA = hashlib.sha256(OTHER.encode()).hexdigest()


def history(monkeypatch, *, receipt_repository=REPOSITORY, receipt_digest=SOURCE_SHA, row_digest=SOURCE_SHA):
    """One stored defect row on one stored receipt, read back as the history admits it."""
    memory_stores(monkeypatch)
    # LEAD NOTE 2026-12-02 (ruling LPF2-R): own-receipt and corrupt-row controls need their actual failed-call facts.
    body = {'schema': receipt_store.SCHEMA, 'repository_id': receipt_repository,
            'source_before': 'd' * 64, 'source_after': 'd' * 64,
            'check_digests': {'test_edge.py': receipt_digest},
            'tests': {'requested': [NODE], 'collected': [NODE]},
            'readings': {NODE: {'result': 'failed', 'collection': False}},
            'test_outcomes': {NODE: {'setup': 'passed', 'call': 'failed', 'teardown': 'passed'}},
            'result': {'verdict': 'failed', 'failed_ids': [NODE], 'completed': False}}
    receipt = receipt_store._record(body)
    row = {'schema': h.SCHEMA, 'repository_id': REPOSITORY, 'receipt': receipt,
           'artifact_digest': 'd' * 64, 'source_after': 'd' * 64,
           'classification': 'defect_detected', 'origin': 'proposed', 'node': NODE,
           'modules': [], 'finding': 'R', 'method': 'review',
           'check': {'file': 'test_edge.py', 'source': SOURCE, 'sha256': row_digest, 'test': 'test_edge',
                     'intent': 'preserve'}}
    h.ChainLedger(h.store_path(REPOSITORY)).append(h.KIND, digest(row), row)
    return h.read(Path.cwd())


def test_a_row_on_its_own_receipt_is_admitted(monkeypatch):
    loaded = history(monkeypatch)
    assert len(loaded.rows) == 1 and loaded.rejected == 0


@pytest.mark.parametrize('tamper', ['receipt_check_bytes', 'receipt_repository', 'source_and_digest'])
def test_a_row_its_receipt_does_not_vouch_for_is_rejected(monkeypatch, tamper):
    if tamper == 'receipt_check_bytes':
        # The receipt ran other check bytes than the row keeps (``_receipt``'s check digest).
        loaded = history(monkeypatch, receipt_digest=OTHER_SHA)
    elif tamper == 'receipt_repository':
        # The receipt is another repository's run (``_receipt``'s repository identity).
        loaded = history(monkeypatch, receipt_repository='e' * 64)
    else:
        # Digest and receipt agree on OTHER, but the row would replay SOURCE (``_admitted``'s source/digest rule).
        loaded = history(monkeypatch, receipt_digest=OTHER_SHA, row_digest=OTHER_SHA)
    assert loaded.rows == () and loaded.rejected == 1


@pytest.fixture
def copied_run(tmp_path, monkeypatch):
    """``repo_tests._run`` on a copy G6 made, with a receipt: the process and the OS boundary are doubles, the
    receipt store records what it is given."""
    repo = tmp_path / 'copy'
    repo.mkdir()
    (repo / 'test_calc.py').write_text('def test_add(): pass\n', encoding='utf-8')
    scratch = tmp_path / 'scratch'
    scratch.mkdir()

    @contextmanager
    def folder(**kwargs):
        path = scratch / str(len(list(scratch.iterdir())))
        path.mkdir()
        yield str(path)

    asked, scanned, recorded = [], [], {}

    def git(root, *args, **kwargs):
        asked.append(args)
        # A copy has no git metadata: git would answer for whatever repository encloses it.
        return b'f' * 40 + b'\n' if args[0] == 'rev-parse' else b''

    def ignored(root):
        scanned.append(root)
        return rt.Ignored((), {}, False)

    def record(body, *, learning=None):
        recorded.update(body=body, learning=learning)
        return 'r' * 64

    monkeypatch.setattr(confine, 'run_folder', folder)
    monkeypatch.setattr(confine, 'plan', lambda *a: confine.Plan('recorded-process', ''))
    monkeypatch.setattr(rt, '_git', git)
    monkeypatch.setattr(rt, '_private', lambda repo, commit, *commands: [b''] * len(commands))
    monkeypatch.setattr(rt, 'interpreter', lambda repo: sys.executable)
    monkeypatch.setattr(rt, '_bounded', lambda cmd, **kw: emit(cmd, repo, 'passed', kw['log']))
    monkeypatch.setattr(rt, 'ignored_inputs', ignored)
    monkeypatch.setattr(receipt_store, 'repository_id', lambda root: REPOSITORY)
    monkeypatch.setattr(receipt_store, '_body', lambda **kwargs: kwargs)
    monkeypatch.setattr(receipt_store, '_record', record)
    raw = rt._run(repo, [RUN_NODE], roots=(), timeout_s=10, network=False, copied=True, receipt=True,
                  python=sys.executable, scratch_dir=scratch, _receipt_repository=tmp_path / 'origin')
    return repo, raw, asked, scanned, recorded


def test_a_copied_run_receipt_names_no_commit_git_would_find_around_the_copy(copied_run):
    _, raw, asked, _, recorded = copied_run
    assert raw['receipt'] == 'r' * 64, raw.get('receipt_withheld')
    assert recorded['body']['base_commit'] == ''
    assert not any(args[0] == 'rev-parse' for args in asked)


def test_a_copied_run_is_not_given_the_ignored_file_scan(copied_run):
    _, raw, _, scanned, recorded = copied_run
    assert scanned == [] and raw['receipt'] == 'r' * 64, raw.get('receipt_withheld')
    assert recorded['body']['ignored'] == {}


def test_a_copied_run_binds_the_exact_check_bytes(copied_run):
    repo, raw, _, _, recorded = copied_run
    assert raw['receipt'] == 'r' * 64, raw.get('receipt_withheld')
    assert recorded['learning']['check_digests'] == {
        'test_calc.py': hashlib.sha256((repo / 'test_calc.py').read_bytes()).hexdigest()}
    assert recorded['learning']['repository_id'] == REPOSITORY
