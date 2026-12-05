"""Learning-port follow-up: selectors, receipt agreement and formal admission."""
import hashlib
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.core.ledger import digest
from g6.harness import outcome_history as h, verification_search as vs
from g6.workforce import receipt_store as rs, repo_tests as rt
from tests.harness.test_learning_fu_review2_retention import formal_case, search
from tests.harness import test_learning_review1_outcome_history as copied_cases
from tests.harness.test_learning_review4 import REPOSITORY, memory_stores
from tests.harness.test_proposed_checks import result


@pytest.fixture(autouse=True)
def _lead_learning_allowed(monkeypatch):
    # LEAD NOTE 2026-12-04 (0.4.0 wave 4, ruling L2): outcome history now holds learning unless a checked session
    # frame allows it, so a plain Python call records nothing. These tests are about what is recorded and reused,
    # not the hold (tests/harness/test_outcome_history_wiring.py covers it): learning is allowed here, and every
    # assertion stays as written.
    from g6.harness import outcome_history
    monkeypatch.setattr(outcome_history, "learning_reason", lambda: "")

FILE = 'test_pair.py'
SOURCE = 'def test_a():\n    assert True\n\ndef test_b():\n    assert False\n'
SHA = hashlib.sha256(SOURCE.encode()).hexdigest()
copied_run = copied_cases.copied_run


def store(monkeypatch, raw, requested, *, alter=None):
    memory_stores(monkeypatch)
    monkeypatch.setattr(rs, '_executable', lambda _: {})
    original = rs._body(started_at='s', finished_at='f', before={}, after={}, base_commit='b' * 40,
                        python='', requested=[requested], found=raw)
    binding = rt._learning_binding(raw, [requested], repository=REPOSITORY, check_digests={FILE: SHA})
    if alter:
        alter(original)
    ident = rs._record(original, learning=binding)
    learned = rs.lookup_learning(ident, artifact_digest=original['source_before'])
    assert rs.lookup(ident, artifact_digest=original['source_before']) == original
    return ident, original, learned


@pytest.mark.parametrize('selector,leaves', [
    (FILE + '::test_b', [FILE + '::test_b']),
    (FILE, [FILE + '::test_a', FILE + '::test_b']),
    (FILE + '::TestPair', [FILE + '::TestPair::test_a', FILE + '::TestPair::test_b']),
    (FILE + '::test_b', [FILE + '::test_b[1]', FILE + '::test_b[2]']),
], ids=['leaf', 'file', 'class', 'parameters'])
@pytest.mark.parametrize('passed', [False, True], ids=['failure', 'pass'])
def test_selectors_keep_the_receipted_live_reading(monkeypatch, selector, leaves, passed):
    raw = result(leaves if passed else leaves[:-1], [] if passed else leaves[-1:],
                 messages={} if passed else {leaves[-1]: 'AssertionError: broken'})
    raw['completed'] = passed
    ident, original, learned = store(monkeypatch, raw, selector)
    assert h._status(learned, selector) == (passed, not passed), learned['readings']
    h.record_stated(SimpleNamespace(repo=Path.cwd(), files=[]), {selector: SOURCE},
                    [{'receipt': ident, 'provenance': 'stated'}], artifact=original['source_before'])
    assert [row['classification'] for row in h.read(Path.cwd()).rows] == [
        'not_refuted' if passed else 'defect_detected']


@pytest.mark.parametrize('case,passed', [
    ('uncollected', False), ('omitted', False), ('degraded', False),
    ('completion-type', False), ('run-verdict', False), ('failed-ids', False),
    ('incomplete-pass', True),
])
def test_aggregate_reading_is_removed_on_receipt_disagreement(monkeypatch, case, passed):
    leaf = FILE + '::test_b[1]'
    raw = result([leaf] if passed else [], [] if passed else [leaf])
    raw['completed'] = passed

    def alter(body):
        if case == 'uncollected':
            body['tests']['collected'] = []
        elif case == 'omitted':
            body['tests']['omitted'] = [leaf]
        else:
            field, value = {
                'degraded': ('degraded', True), 'completion-type': ('completed', 0),
                'run-verdict': ('verdict', 'passed'), 'failed-ids': ('failed_ids', []),
                'incomplete-pass': ('completed', False),
            }[case]
            body['result'][field] = value

    _, _, learned = store(monkeypatch, raw, FILE, alter=alter)
    # Inspect the filter itself: downstream verdict guards must not mask R14.
    assert FILE not in learned['readings']


def test_null_degraded_is_a_learning_pass(monkeypatch):
    node = FILE + '::test_a'
    raw = result([node])
    raw['completed'] = True
    raw.pop('degraded')
    _, original, learned = store(monkeypatch, raw, node)
    assert original['result']['degraded'] is None and rs.counts_as_pass(original)
    assert h._status(learned, node) == (True, False)


@pytest.mark.parametrize('base_mode', ['holds', 'not_replayable'])
def test_formal_counterexample_agrees_with_judge_on_passing_base(monkeypatch, base_mode):
    change, check, _, origin, mode = formal_case(monkeypatch)
    mode['base'] = base_mode
    done = search(change, [check], {check.id: origin})
    one, node, patch, base, classification, label, differs = done.outcomes[0]
    assert vs.reading(base, node)['result'] == 'passed'
    expected = 'counterexample' if base_mode == 'holds' else 'check_error'
    assert classification == expected
    rows = []
    with monkeypatch.context() as local:
        local.setattr(h, '_record', lambda root, row: rows.append(row))
        h.record_check(change, one, node, patch, base, classification, origin=label,
                       refuted_by_difference=differs)
    [row] = rows
    row['classification'] = 'counterexample'
    h.ChainLedger(h.store_path(REPOSITORY)).append(h.KIND, digest(row), row)
    loaded = h.read(change.repo)
    assert bool(loaded.retained) is (expected == 'counterexample')
    assert loaded.rejected == (expected != 'counterexample')


def test_learning_binding_keeps_collection_failure_qualifier():
    missing, failed = 'test_optional.py', FILE + '::test_b'
    raw = result(failed=[failed], messages={missing: 'ImportError: unavailable', failed: 'AssertionError: broken'})
    raw.update(completed=False, collection_stopped=False)
    assert rt.read_report(raw).valid
    assert vs.reading(raw, missing)['collection'] is True
    binding = rt._learning_binding(raw, [missing], repository=REPOSITORY, check_digests={})
    assert binding['readings'][missing] == {'result': 'failed', 'collection': True}
    body = {'schema': rs.SCHEMA, 'source_before': 'a', 'source_after': 'a',
            'result': {'verdict': 'failed'}, **binding}
    assert h._status(body, missing) == (False, False)


def test_copied_receipt_scans_python_sources_for_shadowing(monkeypatch, copied_run):
    """Use the existing copied-run fixture; filesystem-limited here, never replace its filesystem boundary."""
    repo, _, _, _, recorded = copied_run
    calls = []

    def shadowed(sources, raw):
        calls.append(sources)
        return {'test_calc.py': {'module': 'test_calc', 'file': 'installed/test_calc.py'}}

    monkeypatch.setattr(rt, 'shadowed', shadowed)
    recorded.clear()
    raw = rt._run(repo, ['test_calc.py::test_add'], roots=(), timeout_s=10, network=False,
                  copied=True, receipt=True, scratch_dir=repo.parent / 'scratch')
    assert calls == [['test_calc.py']]
    assert not raw['receipt'] and 'receipt_withheld' in raw
    assert not recorded


@pytest.mark.parametrize('selector,leaves', [
    (FILE, [FILE + '::test_a', FILE + '::test_b']),
    (FILE + '::TestPair', [FILE + '::TestPair::test_a', FILE + '::TestPair::test_b']),
    (FILE + '::test_a', [FILE + '::test_a[1]', FILE + '::test_a[2]']),
], ids=['file', 'class', 'parameters'])
@pytest.mark.parametrize('not_passed', [0, 1, None], ids=['control-pass', 'skipped', 'unknown'])
def test_aggregate_pass_needs_receipted_all_passed(monkeypatch, selector, leaves, not_passed):
    raw = result(leaves)
    raw['completed'] = True

    def alter(body):
        # Current receipts bind counts, not per-leaf dispositions. The sidecar cannot fill that gap.
        body['result']['not_passed'] = not_passed

    _, _, learned = store(monkeypatch, raw, selector, alter=alter)
    assert (selector in learned['readings']) is (not_passed == 0)


@pytest.mark.parametrize('metadata', [
    'intact', 'unreadable-call', 'unreadable-args', 'missing-judge', 'no-observations',
], ids=['control-judge', 'bad-call', 'bad-args', 'no-judge', 'no-observations'])
def test_formal_counterexample_never_falls_back_from_unusable_judging(monkeypatch, metadata):
    change, check, _, origin, _ = formal_case(monkeypatch)
    done = search(change, [check], {check.id: origin})
    one, node, patch, base, classification, label, differs = done.outcomes[0]
    assert classification == 'counterexample'
    rows = []
    with monkeypatch.context() as local:
        local.setattr(h, '_record', lambda root, row: rows.append(row))
        h.record_check(change, one, node, patch, base, classification, origin=label,
                       refuted_by_difference=differs)
    [row] = rows
    judging = row['check']['judging']
    if metadata == 'unreadable-call':
        judging['judge']['call'] = ['unreadable']
    elif metadata == 'unreadable-args':
        judging['judge']['args'] = {}
    elif metadata == 'missing-judge':
        judging['judge'] = None
    elif metadata == 'no-observations':
        judging['keep_observations'] = False
    h.ChainLedger(h.store_path(REPOSITORY)).append(h.KIND, digest(row), row)
    loaded = h.read(change.repo)
    assert bool(loaded.rows) is (metadata == 'intact')
    assert loaded.rejected == (metadata != 'intact')


@pytest.mark.parametrize('requested,selector,allowed', [
    (FILE, FILE, True),
    (FILE, FILE + '::test_a', True),
    (FILE + '::test_a', FILE + '::test_a', True),
    (FILE + '::test_a', FILE, False),
    (FILE + '::TestPair::test_a', FILE + '::TestPair', False),
    (FILE + '::test_a[1]', FILE + '::test_a', False),
], ids=['control-file', 'control-narrower', 'control-leaf', 'widen-file', 'widen-class', 'widen-parameters'])
def test_sidecar_selection_stays_within_requested_scope(monkeypatch, requested, selector, allowed):
    memory_stores(monkeypatch)
    monkeypatch.setattr(rs, '_executable', lambda _: {})
    leaf = requested if '::' in requested else FILE + '::test_a'
    raw = result([leaf])
    raw['completed'] = True
    original = rs._body(started_at='s', finished_at='f', before={}, after={}, base_commit='b' * 40,
                        python='', requested=[requested], found=raw)
    ident = rs._record(original, learning={'repository_id': REPOSITORY,
                      'readings': {selector: {'result': 'passed', 'collection': False}}})
    learned = rs.lookup_learning(ident, artifact_digest=original['source_before'])
    assert (selector in learned['readings']) is allowed


@pytest.mark.parametrize('selector', [FILE, FILE + '::test_b'], ids=['file', 'leaf'])
@pytest.mark.parametrize('phase', ['setup', 'call', 'teardown'])
def test_learning_failure_needs_a_receipted_call_failure(monkeypatch, selector, phase):
    leaf = FILE + '::test_b'
    raw = result(failed=[leaf])
    raw['completed'] = False
    if phase == 'setup':
        raw['test_outcomes'][leaf] = {'setup': 'failed', 'teardown': 'passed'}
    elif phase == 'teardown':
        raw['test_outcomes'][leaf]['call'] = 'passed'
        raw['test_outcomes'][leaf]['teardown'] = 'failed'
        raw.update(passed=1, total=2)
    assert rt.read_report(raw).valid
    memory_stores(monkeypatch)
    monkeypatch.setattr(rs, '_executable', lambda _: {})
    body = rs._body(started_at='s', finished_at='f', before={}, after={}, base_commit='',
                    python='', requested=[FILE], found=raw)
    binding = rt._learning_binding(raw, [selector], repository=REPOSITORY, check_digests={FILE: SHA})
    binding['readings'][selector] = {'result': 'failed', 'collection': False}
    ident = rs._record(body, learning=binding)
    learned = rs.lookup_learning(ident, artifact_digest=body['source_before'])
    assert h._status(learned, selector) == (False, phase == 'call')


@pytest.mark.parametrize('bare', [False, True], ids=['qualified', 'bare'])
@pytest.mark.parametrize('skipped', [False, True], ids=['real-pass', 'skip'])
def test_learning_leaf_pass_needs_its_own_three_passed_phases(monkeypatch, bare, skipped):
    a, b = FILE + '::test_a', FILE + '::test_b'
    raw = result([a, b])
    raw['completed'] = True
    if skipped:
        raw['test_outcomes'][b]['call'] = 'skipped'
        raw.update(passed=1, total=1, not_passed=1)
    _, body, _ = store(monkeypatch, raw, FILE)
    # Only the sidecar is replaced; the receipt retains the actual phase facts.
    reading = 'passed' if bare else {'result': 'passed', 'collection': False}
    # Use a fresh store so a duplicate sidecar does not itself refuse admission.
    memory_stores(monkeypatch)
    ident = rs._record(body, learning={'repository_id': REPOSITORY, 'readings': {b: reading}})
    learned = rs.lookup_learning(ident, artifact_digest=body['source_before'])
    assert h._status(learned, b) == (not skipped, False)


@pytest.mark.parametrize('inline', [False, True], ids=['sidecar', 'inline'])
@pytest.mark.parametrize('passed', [False, True], ids=['failure', 'pass'])
def test_receipts_without_phase_facts_teach_nothing(monkeypatch, inline, passed):
    node = FILE + '::test_b'
    raw = result([node] if passed else [], [] if passed else [node])
    raw['completed'] = passed
    _, body, _ = store(monkeypatch, raw, node)
    body.pop('test_outcomes', None)
    binding = rt._learning_binding(raw, [node], repository=REPOSITORY, check_digests={FILE: SHA})
    # Even an old sidecar's phase listing cannot supply missing receipt facts.
    binding['test_outcomes'] = raw['test_outcomes']
    if inline:
        body.update({key: value for key, value in binding.items() if key != 'test_outcomes'})
    memory_stores(monkeypatch)
    ident = rs._record(body, learning=None if inline else binding)
    learned = rs.lookup_learning(ident, artifact_digest=body['source_before'])
    assert learned is None or h._status(learned, node) == (False, False)
    h.record_stated(SimpleNamespace(repo=Path.cwd(), files=[]), {node: SOURCE},
                    [{'receipt': ident, 'provenance': 'stated'}], artifact=body['source_before'])
    assert not h.read(Path.cwd()).rows


def test_receipt_phase_facts_cover_unrun_nodes_and_change_the_digest(monkeypatch):
    a, b = FILE + '::test_a', FILE + '::test_b'
    raw = result([a])
    raw.update(completed=True, collected_ids=[a, b], omitted_ids=[b], deselected=1)
    assert rt.read_report(raw).valid
    ident, body, _ = store(monkeypatch, raw, FILE)
    assert body['test_outcomes'] == {
        a: {'setup': 'passed', 'call': 'passed', 'teardown': 'passed'},
        b: {'setup': 'not_run', 'call': 'not_run', 'teardown': 'not_run'},
    }
    assert rs._record(body) == ident
    changed = {**body, 'test_outcomes': {**body['test_outcomes'], b: {
        'setup': 'passed', 'call': 'passed', 'teardown': 'passed'}}}
    assert rs._record(changed) != ident
    assert len(rs.ChainLedger(rs.store_path()).entries()) == 2
    sidecar = rs.ChainLedger(rs.state_path('evidence', 'test_learning_bindings.jsonl')).entries()
    assert all('test_outcomes' not in entry['body'] for entry in sidecar)


def formal_row(monkeypatch, *, intent='preserve', base='holds'):
    change, check, _, origin, mode = formal_case(monkeypatch, intent=intent)
    mode['base'] = base
    done = search(change, [check], {check.id: origin})
    one, node, patch, before, classification, label, differs = done.outcomes[0]
    rows = []
    with monkeypatch.context() as local:
        local.setattr(h, '_record', lambda root, row: rows.append(row))
        h.record_check(change, one, node, patch, before, classification, origin=label,
                       refuted_by_difference=differs)
    [row] = rows
    return change, row


@pytest.mark.parametrize('metadata', ['template_instance', 'template', 'template_id', 'judging',
                                    'unreadable-instance', 'null-instance'])
def test_formal_metadata_requires_a_usable_judge_at_admission(monkeypatch, metadata):
    _, row = formal_row(monkeypatch, base='not_replayable')
    row['classification'] = 'counterexample'
    if metadata != 'judging':
        del row['check']['judging']
    else:
        row['check']['judging']['judge'] = None
    if metadata != 'template_instance':
        del row['check']['template_instance']
    if metadata in ('template', 'template_id'):
        row['check'][metadata] = 'state_invariant.v1'
    elif metadata in ('unreadable-instance', 'null-instance'):
        row['check']['template_instance'] = [] if metadata == 'unreadable-instance' else None
    assert not h._admitted(row, REPOSITORY)


@pytest.mark.parametrize('metadata', ['intact', 'wrong-count', 'null', 'bad-args', 'no-observations'])
def test_patch_only_admission_invokes_its_judge(monkeypatch, metadata):
    _, row = formal_row(monkeypatch, intent='change')
    assert row['classification'] == 'counterexample' and 'base_receipt' not in row
    judging = row['check']['judging']
    if metadata == 'wrong-count':
        judging['judge']['args'] = [2]
    elif metadata == 'null':
        judging['judge'] = None
    elif metadata == 'bad-args':
        judging['judge']['args'] = []
    elif metadata == 'no-observations':
        judging['keep_observations'] = False
    assert h._admitted(row, REPOSITORY) is (metadata == 'intact')
