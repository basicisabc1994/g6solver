"""Offline revision-loaded probes; the runner enforces a hard timeout per node.

Evaluation and feature inputs use the inherited rig. The disk fixture restores
the production writer, ledger, route read-back, review scope and MCP reply.
"""
from contextlib import nullcontext
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
import threading

import pytest

from g6.harness import control, session_frame
from g6.harness.workflow import typed_writer
from g6.mcp import review_reply
from tests._review_w2bp2r4.test_adversarial import rig, route  # noqa: F401
from tests._review_w2bp2fu4.test_adversarial import disk, REAL_APPEND  # noqa: F401
from tests._review_w2bp2fu2r2.test_adversarial import safe
from tests._review_w2bp2r2.test_adversarial import rig as legacy_rig, evaluate  # noqa: F401


def invoke(disk, door, entry=True):
    with session_frame.use(disk.frame), (
        disk.frame.entry('tool_review_patch', 'd' * 64, 'e' * 64) if entry else nullcontext()
    ):
        if door == 'python':
            with control.reviewing('stop', disk.host.root, 'HEAD', 'Review routing'):
                return disk.host.evaluate(disk.host.root)
        return review_reply.review(disk.host.root, base='HEAD', task='Review routing', requirements=[])


@pytest.mark.parametrize('door', ['python', 'mcp'])
@pytest.mark.parametrize('trained', [False, True, None], ids=['cold', 'trained', 'no-cell'])
@pytest.mark.parametrize('earlier_mode', ['fast', 'slow'])
@pytest.mark.parametrize('entry', [False, True], ids=['entryless', 'entry'])
def test_decision_before_final_write_snapshot_is_still_in_this_invocation(
        disk, monkeypatch, door, trained, earlier_mode, entry):
    """A decision emitted during competence recording precedes the local before-read.

    Both mode decisions are fresh, typed production appends carrying the same
    task, run, session, invocation, phase and competence link. Only their order
    relative to the final mode writer's snapshot differs from repair coverage.
    """
    if trained:
        disk.host.mount('fast')
    else:
        disk.host.path.write_bytes(b'null')
    if trained is None:
        monkeypatch.setattr(control, 'cell_inputs', lambda *args: None)
    injected = []

    def append(*args, **kwargs):
        result = REAL_APPEND(*args, **kwargs)
        if args[3] == 'competence_assessed':
            data = dict(mode=earlier_mode, router_kind='cold_rule', risk='medium',
                        novelty='seen', competence_event=result.event_id, choice_reason='fallback')
            extra = REAL_APPEND(*(*args[:3], 'mode_selected'), **dict(kwargs, data=data))
            assert extra.status == 'written'
            injected.append(extra.event_id)
        return result

    monkeypatch.setattr(typed_writer, 'append_typed', append)
    reply = invoke(disk, door, entry)
    decisions = [event for event in disk.events() if event.kind == 'mode_selected']
    assert len(decisions) == 2 and decisions[0].event_id == injected[0]
    for key in ('session_id', 'invocation_id', 'phase', 'competence_event'):
        assert len({event.data.get(key) for event in decisions}) == 1
    assert len({(event.task, event.run) for event in decisions}) == 1
    assert not [event for event in disk.events() if event.kind == 'review_invoked'], (
        'two fresh decisions in this invocation were linked', route(reply))
    safe(reply, disk)


@pytest.mark.parametrize('door', ['python', 'mcp'])
@pytest.mark.parametrize('trained', [False, True], ids=['cold', 'trained'])
def test_concurrent_legacy_reviews_do_not_count_each_others_decision(
        legacy_rig, monkeypatch, door, trained):
    """Use the same optional-envelope sink covered by repair3c2's sequential test.

    This is consumer compatibility evidence, not production disk durability.
    Each review writes a different competence record and its own decision;
    the supported legacy sink omits the optional invocation field on both.
    """
    from g6.harness import patch_review, trained_route

    host = legacy_rig
    digest = host.mount() if trained else None
    if not trained:
        monkeypatch.setattr(trained_route, 'source', lambda: None)
    observations = []
    gate = threading.RLock()
    together = threading.Barrier(2)

    def append(*args, **kwargs):
        with gate:
            result = host.append(*args, **kwargs)
        if args[3] == 'mode_selected':
            together.wait(timeout=10)
        return result

    def evaluated(root, **kwargs):
        observations.append(session_frame._REVIEW.get())
        return evaluate(root, **kwargs)

    monkeypatch.setattr(typed_writer, 'append_typed', append)
    monkeypatch.setattr(patch_review, 'review_patch', evaluated)

    def review():
        with session_frame.use(host.frame):
            if door == 'python':
                with control.reviewing('stop', host.root, 'HEAD', 'Review routing'):
                    return evaluated(host.root)
            return review_reply.review(host.root, base='HEAD', task='Review routing', requirements=[])

    with ThreadPoolExecutor(max_workers=2) as pool:
        pending = [pool.submit(review) for _ in range(2)]
        replies = [future.result(timeout=20) for future in pending]
    decisions = [event for event in host.stored if event.kind == 'mode_selected']
    assert len(decisions) == len(observations) == 2
    assert len({event.data['competence_event'] for event in decisions}) == 2
    assert all('invocation_id' not in event.data for event in host.stored)
    assert all(scope.mode_result is not None and scope.invoked is not None for scope in observations), (
        'another review was counted as a second decision', [route(reply) for reply in replies])
    expected = dict(router='trained', mode='slow', reason='measured_cost', policy_sha256=digest) if trained else None
    assert all(route(reply) == expected for reply in replies)
    assert len({scope.mode_result.event_id for scope in observations}) == 2


@pytest.mark.parametrize('door', ['python', 'mcp'])
def test_new_entry_in_inherited_context_gets_its_own_route(disk, door):
    """Worker jobs inherit context, then enter a distinct public invocation.

    Unlike the excluded receipt-link test, this checks mode ownership, not
    advisory receipts. Both the writer and the event reader are production.
    """
    disk.host.mount('fast')
    with session_frame.use(disk.frame), disk.frame.entry('tool_review_patch', 'd' * 64, 'e' * 64):
        with control.reviewing('stop', disk.host.root, 'HEAD', 'Review routing') as outer:
            assert outer.mode == 'fast'
            disk.host.mount('slow')
            inherited = copy_context()
            with ThreadPoolExecutor(max_workers=1) as pool:
                child = pool.submit(inherited.run, invoke, disk, door).result(timeout=20)
            child_scope = disk.host.observations[-1]
            entries = [event for event in disk.events() if event.kind == 'entry_started']
            assert len(entries) == 2
            assert entries[0].data['invocation_id'] != entries[1].data['invocation_id']
            assert child_scope.boundary.invocation_id == entries[1].data['invocation_id'], (
                'new invocation reused the enclosing review and its fast route', route(child))
            assert child_scope is not outer
            assert child_scope.mode == route(child)['mode'] == 'slow'
            assert child_scope.invoked is not None and child_scope.mode_result is not None


@pytest.mark.parametrize('door', ['python', 'mcp'])
@pytest.mark.parametrize('trained', [False, True, None], ids=['cold', 'trained', 'no-cell'])
@pytest.mark.parametrize('other_mode', ['fast', 'slow'])
def test_second_decision_before_invocation_link_is_not_accepted(
        disk, monkeypatch, door, trained, other_mode):
    """A second fully attributed mode arrives after read-back, before review_invoked."""
    if trained:
        disk.host.mount('fast')
    else:
        disk.host.path.write_bytes(b'null')
    if trained is None:
        monkeypatch.setattr(control, 'cell_inputs', lambda *args: None)
    mode_write = []
    extras = []

    def append(*args, **kwargs):
        result = REAL_APPEND(*args, **kwargs)
        if args[3] == 'mode_selected':
            mode_write.append((args, kwargs))
        if args[3] == 'budget_snapshot' and not extras:
            mode_args, mode_kwargs = mode_write[0]
            extra = REAL_APPEND(*mode_args, **dict(mode_kwargs, data=dict(mode_kwargs['data'], mode=other_mode)))
            assert extra.status == 'written'
            extras.append(extra.event_id)
        return result

    monkeypatch.setattr(typed_writer, 'append_typed', append)
    reply = disk.invoke(door)
    decisions = [event for event in disk.events() if event.kind == 'mode_selected']
    assert len(decisions) == 2 and decisions[1].event_id == extras[0]
    for key in ('session_id', 'invocation_id', 'phase', 'competence_event', 'policy_sha256'):
        assert len({event.data.get(key) for event in decisions}) == 1
    assert not [event for event in disk.events() if event.kind == 'review_invoked'], (
        'second decision was present before the invocation link', route(reply))
    safe(reply, disk)
