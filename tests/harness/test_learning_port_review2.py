"""Review 2 of the learning port (lead rulings 2026-12-02, R2-1 and R2-2): what a stored row's judge descriptor and
test selector may restore.

R2-1: a stored ``judging.judge.call`` that is not one of the listed judge names (a list, an object, a number, none)
is never run as evidence and never crashes admission or retention (``outcome_history._judging``).
R2-2: a row without a stored selector replays the node its receipt ran, never its whole file; a row whose node names
only a file restores the whole file only when its receipt ran the whole file (``outcome_history._admitted``).
"""
import hashlib
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.core.ledger import digest
from g6.harness import outcome_history as h
from g6.workforce import receipt_store
from tests.harness.test_learning_review4 import REPOSITORY, memory_stores


@pytest.fixture(autouse=True)
def _lead_learning_allowed(monkeypatch):
    # LEAD NOTE 2026-12-04 (0.4.0 wave 4, ruling L2): outcome history now holds learning unless a checked session
    # frame allows it, so a plain Python call records nothing. These tests are about what is recorded and reused,
    # not the hold (tests/harness/test_outcome_history_wiring.py covers it): learning is allowed here, and every
    # assertion stays as written.
    from g6.harness import outcome_history
    monkeypatch.setattr(outcome_history, "learning_reason", lambda: "")

SOURCE = 'def test_edge():\n    assert False\n\ndef test_unselected():\n    assert False\n'
SOURCE_SHA = hashlib.sha256(SOURCE.encode()).hexdigest()
FILE = 'test_edge.py'
NODE = FILE + '::test_edge'
MISSING = object()


def stored(monkeypatch, *, node=NODE, requested=NODE, test=MISSING, judging=None):
    """One stored defect row on one stored receipt that ran ``requested``; the change it is retained for."""
    memory_stores(monkeypatch)
    # LEAD NOTE 2026-12-02 (ruling LPF2-R): bind the scenario's failed call and completion in producer-shaped facts.
    body = {'schema': receipt_store.SCHEMA, 'repository_id': REPOSITORY,
            'source_before': 'd' * 64, 'source_after': 'd' * 64, 'check_digests': {FILE: SOURCE_SHA},
            'tests': {'requested': [requested], 'collected': [requested]},
            'readings': {node: {'result': 'failed', 'collection': False}},
            'test_outcomes': {requested: {'setup': 'passed', 'call': 'failed', 'teardown': 'passed'}},
            'result': {'verdict': 'failed', 'failed_ids': [node], 'completed': False}}
    check = {'file': FILE, 'source': SOURCE, 'sha256': SOURCE_SHA, 'intent': 'preserve'}
    if test is not MISSING:
        check['test'] = test
    if judging is not None:
        # LEAD NOTE 2026-12-02 (ruling LPF2-R): a patch-only formal judge restores a change counterexample on its trace.
        check['judging'] = judging
        check['intent'] = 'change'
        body['probe_observations'] = [{'input': 0, 'output': {'outcome': 'broken'}}]
    row = {'schema': h.SCHEMA, 'repository_id': REPOSITORY, 'receipt': receipt_store._record(body),
           'artifact_digest': 'd' * 64, 'source_after': 'd' * 64,
           # LEAD NOTE 2026-12-02 (ruling LPF2-R): match the listed patch-only judge's classification for restoration.
           'classification': 'counterexample' if judging is not None else 'defect_detected',
           'origin': 'proposed', 'node': node, 'modules': [], 'finding': 'R', 'method': 'review', 'check': check}
    h.ChainLedger(h.store_path(REPOSITORY)).append(h.KIND, digest(row), row)
    return SimpleNamespace(repo=Path.cwd(), files=[])


BAD_CALLS = [[], {}, 7, None, MISSING]
BAD_IDS = ['list', 'dict', 'int', 'None', 'missing']


def judging(call):
    judge = {'args': [1]} if call is MISSING else {'call': call, 'args': [1]}
    return {'judge': judge, 'keep_observations': True, 'patch_only': True}


@pytest.mark.parametrize('call', BAD_CALLS, ids=BAD_IDS)
def test_a_judge_that_is_not_a_listed_name_is_skipped_at_retention_never_a_crash(monkeypatch, call):
    change = stored(monkeypatch, test='test_edge', judging=judging(call))
    # LEAD NOTE 2026-12-02 (ruling LPF2-R): an unusable judge is skipped by admission; both calls must remain crash-free.
    loaded = h.read(change.repo)
    assert loaded.rows == () and loaded.rejected == 1
    checks, origins, skipped = h.retained_checks(change, 'R')
    assert checks == [] and origins == {}
    assert skipped == []  # refused rows never reach retention


@pytest.mark.parametrize('call', BAD_CALLS, ids=BAD_IDS)
def test_a_patch_only_counterexample_with_such_a_judge_is_refused_never_a_crash(monkeypatch, call):
    # Admission asks the judge too (``_admitted``'s patch-only rule), and ``_record`` calls admission unguarded.
    stored(monkeypatch, test='test_edge')
    [entry] = h.ChainLedger(h.store_path(REPOSITORY)).entries()
    row = {**entry['body'], 'classification': 'counterexample'}
    row['check'] = {**row['check'], 'judging': judging(call)}
    assert h._admitted(row, REPOSITORY) is False


def test_the_listed_judge_is_still_restored(monkeypatch):
    change = stored(monkeypatch, test='test_edge', judging=judging('g6.harness.verification_formal._judge'))
    checks, origins, skipped = h.retained_checks(change, 'R')
    assert len(checks) == 1 and not skipped
    assert origins[checks[0].id].judge.args == (1,)


def test_a_row_without_a_selector_replays_only_the_node_its_receipt_ran(monkeypatch):
    change = stored(monkeypatch)
    checks, _, skipped = h.retained_checks(change, 'R')
    assert len(checks) == 1 and not skipped
    assert checks[0].test == 'test_edge'


def test_a_row_without_a_selector_whose_node_names_no_test_pytest_selects_is_refused(monkeypatch):
    change = stored(monkeypatch, node=FILE + '::not a test', requested=FILE + '::not a test')
    loaded = h.read(change.repo)
    assert loaded.rows == () and loaded.rejected == 1


def test_a_whole_file_row_replays_the_whole_file_only_when_its_receipt_ran_the_whole_file(monkeypatch):
    change = stored(monkeypatch, node=FILE, requested=FILE)
    checks, _, skipped = h.retained_checks(change, 'R')
    assert len(checks) == 1 and not skipped and checks[0].test == ''
    narrower = stored(monkeypatch, node=FILE, requested=NODE)
    loaded = h.read(narrower.repo)
    assert loaded.rows == () and loaded.rejected == 1
