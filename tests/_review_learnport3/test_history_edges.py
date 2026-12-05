"""Additional receipt-backed history contracts, using real in-memory hash chains."""
import hashlib
import functools
import io
import sys
import types
from contextlib import nullcontext, redirect_stdout
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.core.ledger import digest
from g6.harness import outcome_history as h, verification_formal as vf
from g6.harness import verification_search as vs, verification_templates as vt
from g6.workforce import receipt_store as rs, repo_tests as rt
from tests.harness.test_learning_review4 import memory_stores, REPOSITORY
from tests.harness.test_proposed_checks import result


@pytest.fixture(autouse=True)
def _lead_learning_allowed(monkeypatch):
    # LEAD NOTE 2026-12-04 (0.4.0 wave 4, ruling L2): outcome history now holds learning unless a checked session
    # frame allows it, so a plain Python call records nothing. These tests are about what is recorded and reused,
    # not the hold (tests/harness/test_outcome_history_wiring.py covers it): learning is allowed here, and every
    # assertion stays as written.
    from g6.harness import outcome_history
    monkeypatch.setattr(outcome_history, "learning_reason", lambda: "")

SOURCE = 'def test_a():\n    assert False\n\ndef test_b():\n    assert False\n'
FILE = 'test_pair.py'
SHA = hashlib.sha256(SOURCE.encode()).hexdigest()


def receipt(node, passed=False, artifact='d' * 64):
    body = {'schema': rs.SCHEMA, 'repository_id': REPOSITORY,
            'source_before': artifact, 'source_after': artifact,
            'check_digests': {FILE: SHA}, 'tests': {'requested': [node], 'collected': [node]},
            'readings': {node: {'result': 'passed' if passed else 'failed', 'collection': False}},
            # LEAD NOTE 2026-12-02 (ruling LPF2-R): the receipt owns its node's phase facts, as the producer writes them.
            'test_outcomes': {node: {'setup': 'passed', 'call': 'passed' if passed else 'failed', 'teardown': 'passed'}},
            'result': {'verdict': 'passed' if passed else 'failed', 'failed_ids': [] if passed else [node],
                       'completed': passed}}
    return rs._record(body), body


def row(node, *, explicit=False):
    ident, body = receipt(node)
    return {'schema': h.SCHEMA, 'repository_id': REPOSITORY, 'receipt': ident,
            'artifact_digest': body['source_before'], 'source_after': body['source_after'],
            'classification': 'defect_detected', 'origin': 'proposed', 'node': node,
            'modules': [], 'finding': 'R', 'method': 'review',
            'check': {'file': FILE, 'source': SOURCE, 'sha256': SHA, 'intent': 'preserve',
                      **({'test': node.partition('::')[2]} if explicit else {})}}


def append(value):
    h.ChainLedger(h.store_path(REPOSITORY)).append(h.KIND, digest(value), value)


def change():
    return SimpleNamespace(repo=Path.cwd(), files=[])


def test_control_distinct_explicit_selectors_are_both_retained(monkeypatch):
    memory_stores(monkeypatch)
    for test in ('test_a', 'test_b'):
        append(row(FILE + '::' + test, explicit=True))
    checks, _, skipped = h.retained_checks(change(), 'R')
    assert not skipped and {one.test for one in checks} == {'test_a', 'test_b'}


def test_distinct_receipted_nodes_without_stored_selectors_are_both_retained(monkeypatch):
    memory_stores(monkeypatch)
    for test in ('test_a', 'test_b'):
        append(row(FILE + '::' + test))
    loaded = h.read(Path.cwd())
    assert len(loaded.rows) == 2 and loaded.rejected == 0
    checks, _, skipped = h.retained_checks(change(), 'R')
    assert not skipped and {one.test for one in checks} == {'test_a', 'test_b'}


@pytest.mark.parametrize('base_already_broken', [False, True], ids=['control', 'new-and-old-break'])
def test_formal_counterexample_keeps_a_new_broken_trace(monkeypatch, base_already_broken):
    memory_stores(monkeypatch)
    one = vt.TemplateInstance(id='wallet', template='state_invariant.v1', requirement_id='R',
                              intent='preserve', bindings={})
    action = lambda amount: {'call': ['module', 'wallet', 'withdraw'], 'args': [amount], 'kwargs': {}}
    data = {'constructor': {'call': ['module', 'wallet', 'new_wallet'], 'args': [], 'kwargs': {}},
            'actions': {'1': action(1), '2': action(2)},
            'observe': {'bal': {'call': ['module', 'wallet', 'balance'], 'args': [], 'kwargs': {},
                                'refusal': None, 'error': None}},
            'sorts': {'bal': 'Int'}, 'invariants': {'safe': ['>=', 'bal', 0]},
            'traces': [{'actions': [1], 'ghost': {}}, {'actions': [2], 'ghost': {}}]}
    check, placed, origin = vt.compiled_check(Path.cwd(), one, data, [], keep_observations=True,
                                             judge=functools.partial(vf._judge, 2))
    current = SimpleNamespace(repo=Path.cwd(), files=[], sources=(), base_commit='b' * 40)

    def run(change, placed, source, node, *, at_base, **kwargs):
        wallet = types.ModuleType('wallet')
        wallet.new_wallet = lambda: {'bal': 0}
        wallet.balance = lambda state: state['bal']

        def withdraw(state, amount):
            state['bal'] = -amount if not at_base or (base_already_broken and amount == 2) else 0

        wallet.withdraw = withdraw
        output, namespace = io.StringIO(), {}
        with monkeypatch.context() as local:
            local.setitem(sys.modules, 'wallet', wallet)
            exec(compile(source, placed, 'exec'), namespace)
            with redirect_stdout(output):
                try:
                    namespace['test_replay'](SimpleNamespace(disabled=nullcontext))
                except pytest.fail.Exception as exc:
                    raw = result(failed=[node], messages={node: 'Failed: ' + str(exc)})
                else:
                    raw = result([node])
        raw.update(output=output.getvalue(), probe_observations=rt.probe_observations(output.getvalue()),
                   completed=raw['verdict'] == 'passed')
        artifact = digest({'base': at_base, 'base_already_broken': base_already_broken})
        body = {'schema': rs.SCHEMA, 'source_before': artifact, 'source_after': artifact,
                'tests': {'requested': [node], 'collected': [node]}, 'result': raw,
                **rt._learning_binding(raw, [node], repository=REPOSITORY,
                                       check_digests={placed: hashlib.sha256(source.encode()).hexdigest()})}
        raw.update(source_before=artifact, receipt=rs._record(body))
        return raw

    monkeypatch.setattr(vs, '_run_check', run)
    done = vs.search(current, [check], {check.id: placed}, deadline=vs._clock() + 60,
                     artifact='a' * 64, origins={check.id: origin})
    assert done.activities[0]['result'] == 'counterexample', done.activities
    for check, node, patch, base, classification, label, differs in done.outcomes:
        h.record_check(current, check, node, patch, base, classification,
                       origin=label, refuted_by_difference=differs)
    loaded = h.read(Path.cwd())
    assert len(loaded.retained) == 1 and loaded.rejected == 0, (done.activities, loaded)
