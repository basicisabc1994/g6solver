"""Review 2: schema-valid chains must refuse malformed replay metadata."""
import hashlib
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.core.ledger import digest
from g6.harness import outcome_history as h, verification_search as vs
from g6.workforce import receipt_store
from tests.harness.test_learning_review4 import memory_stores
from tests.harness.test_proposed_checks import result


@pytest.fixture(autouse=True)
def _lead_learning_allowed(monkeypatch):
    # LEAD NOTE 2026-12-04 (0.4.0 wave 4, ruling L2): outcome history now holds learning unless a checked session
    # frame allows it, so a plain Python call records nothing. These tests are about what is recorded and reused,
    # not the hold (tests/harness/test_outcome_history_wiring.py covers it): learning is allowed here, and every
    # assertion stays as written.
    from g6.harness import outcome_history
    monkeypatch.setattr(outcome_history, "learning_reason", lambda: "")

SOURCE = ('def test_edge():\n    assert __name__ != "PATCH"\n\n'
          'def test_unselected():\n    assert False\n')
NODE = 'test_edge.py::test_edge'


def stored(monkeypatch, *, omit_test=False, judging=None):
    memory_stores(monkeypatch)
    body = {'schema': receipt_store.SCHEMA, 'repository_id': 'c' * 64,
            'source_before': 'd' * 64, 'source_after': 'd' * 64,
            'check_digests': {'test_edge.py': hashlib.sha256(SOURCE.encode()).hexdigest()},
            'tests': {'requested': [NODE], 'collected': [NODE]},
            'readings': {NODE: {'result': 'failed', 'collection': False}},
            # LEAD NOTE 2026-12-02 (ruling LPF2-R): the receipt owns its node's phase facts, as the producer writes them.
            'test_outcomes': {NODE: {'setup': 'passed', 'call': 'failed', 'teardown': 'passed'}},
            'result': {'verdict': 'failed', 'failed_ids': [NODE], 'completed': False}}
    receipt = receipt_store._record(body)
    check = {'file': 'test_edge.py', 'source': SOURCE,
             'sha256': body['check_digests']['test_edge.py'], 'intent': 'preserve'}
    if not omit_test:
        check['test'] = 'test_edge'
    if judging is not None:
        check['judging'] = judging
    row = {'schema': h.SCHEMA, 'repository_id': 'c' * 64, 'receipt': receipt,
           'artifact_digest': 'd' * 64, 'source_after': 'd' * 64,
           'classification': 'defect_detected', 'origin': 'proposed', 'node': NODE,
           'modules': [], 'finding': 'R', 'method': 'review', 'check': check}
    h.ChainLedger(h.store_path('c' * 64)).append(h.KIND, digest(row), row)
    return SimpleNamespace(repo=Path.cwd(), files=[], sources=(), base_commit='b' * 40)


def replay(monkeypatch, change, checks, origins):
    def run(change, placed, source, node, *, at_base, **kwargs):
        namespace = {'__name__': 'BASE' if at_base else 'PATCH'}
        exec(compile(source, placed, 'exec'), namespace)
        selected = node.partition('::')[2]
        passed, failed = [], []
        for name, function in namespace.items():
            if not name.startswith('test_') or (selected and name != selected):
                continue
            try:
                function()
            except AssertionError:
                failed.append(placed + '::' + name)
            else:
                passed.append(placed + '::' + name)
        return result(passed, failed)
    monkeypatch.setattr(vs, '_run_check', run)
    return vs.search(change, checks, vs.placements(change.repo, checks), deadline=vs._clock() + 60,
                     artifact='a' * 64, origins=origins)


def test_control_explicit_selector_replays_only_the_receipted_node(monkeypatch):
    change = stored(monkeypatch)
    checks, origins, skipped = h.retained_checks(change, 'R')
    assert len(checks) == 1 and not skipped
    assert replay(monkeypatch, change, checks, origins).activities[0]['result'] == 'counterexample'


def test_missing_selector_cannot_expand_the_receipted_selection(monkeypatch):
    change = stored(monkeypatch, omit_test=True)
    checks, origins, skipped = h.retained_checks(change, 'R')
    if not checks:
        assert h.read(change.repo).rejected == 1
        return
    observed = replay(monkeypatch, change, checks, origins).activities[0]['result']
    assert observed == 'counterexample', ('receipt selected test_edge; replay selected the whole file', observed)


@pytest.mark.parametrize('bad_call', [[], {}], ids=['list', 'dict'])
def test_corrupt_judge_name_is_rejected_without_crashing_retention(monkeypatch, bad_call):
    change = stored(monkeypatch, judging={'judge': {'call': bad_call, 'args': [1]},
                                        'keep_observations': True, 'patch_only': False})
    checks, origins, skipped = h.retained_checks(change, 'R')
    assert checks == [] and origins == {}
    assert h.read(change.repo).rejected == 1 or (skipped and skipped[0]['reason'] == h.UNJUDGED)


def test_control_unlisted_string_judge_is_skipped(monkeypatch):
    change = stored(monkeypatch, judging={'judge': {'call': 'unlisted.judge', 'args': [1]},
                                        'keep_observations': True, 'patch_only': False})
    checks, origins, skipped = h.retained_checks(change, 'R')
    assert checks == [] and origins == {}
    # LEAD NOTE 2026-12-02 (ruling LPF2-R; LPF2-2): an unusable judge is refused at admission, which counts as skipped.
    assert h.read(change.repo).rejected == 1 or (skipped and skipped[0]['reason'] == h.UNJUDGED)
