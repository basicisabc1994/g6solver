"""Invocation-wide independent probes; loaded by the named-revision runner.

The reused rig scripts feature/calibration inputs and evaluation only. Disk
probes restore the production typed writer, record, route and both public doors.
The review plugin gives every node a 90-second process watchdog.
"""
import pytest

from g6.harness import control, session_frame, trained_route
from g6.harness.shared_budget import FAST_REVIEW, SLOW_REVIEW
from g6.harness.workflow import typed_writer
from tests._review_w2bp2r4.test_adversarial import rig, route  # noqa: F401
from tests._review_w2bp2fu4.test_adversarial import disk, REAL_APPEND  # noqa: F401
from tests._review_w2bp2fu2r3.test_adversarial import invoke


def assert_unknown(disk, reply):
    scope = disk.host.observations[-1]
    assert scope.mode == 'slow', ('unproven decision retained its fast route', route(reply))
    assert scope.mode_result is None and scope.invoked is None
    assert scope.budget.ceilings == SLOW_REVIEW
    assert route(reply) == dict(router='cold_rule', mode='slow', reason='not_recorded')
    assert 'unproven mode acknowledgement was ignored' in str(reply.get('warning_card'))


@pytest.mark.parametrize('door', ['python', 'mcp'])
@pytest.mark.parametrize('trained', [False, True, None], ids=['cold', 'trained', 'no-cell'])
@pytest.mark.parametrize('fault', ['missing-budget', 'unreadable-chain'])
def test_failed_opening_meter_does_not_skip_final_decision_check(disk, monkeypatch, door, trained, fault):
    """An observation failure must not make the decision window optional.

    For missing-budget, two production mode appends exist before entry; only
    the first budget write is refused. For unreadable-chain, corrupt the real
    chain just before the first budget write; production read/write fail closed.
    """
    if trained:
        disk.host.mount('fast')
    else:
        monkeypatch.setattr(trained_route, 'source', lambda: None)
    if trained is None:
        monkeypatch.setattr(control, 'cell_inputs', lambda *args: None)
    mode_writes, attempted, originals, failed = [], [], [], []
    chain = disk.held.run_chain(disk.frame.boundary.task, disk.frame.boundary.run).path

    def append(*args, **kwargs):
        if args[3] == 'budget_snapshot' and not attempted:
            attempted.append(True)
            if fault == 'unreadable-chain':
                originals.append(chain.read_bytes())
                chain.write_bytes(originals[0][:-10])
                result = REAL_APPEND(*args, **kwargs)
                failed.append(result)
                return result
            mode_args, mode_kwargs = mode_writes[0]
            extra = REAL_APPEND(*mode_args, **dict(mode_kwargs,
                data=dict(mode_kwargs['data'], mode='slow')))
            assert extra.status == 'written'
            result = typed_writer.WriteResult('missing', missing=('append_failed',))
            failed.append(result)
            return result
        result = REAL_APPEND(*args, **kwargs)
        if args[3] == 'mode_selected':
            mode_writes.append((args, kwargs))
        return result

    monkeypatch.setattr(typed_writer, 'append_typed', append)
    try:
        reply = disk.invoke(door)
    finally:
        if originals:
            chain.write_bytes(originals[0])
    assert attempted and mode_writes
    assert len(failed) == 1 and failed[0].status == 'missing'
    if fault == 'missing-budget':
        assert len([e for e in disk.events() if e.kind == 'mode_selected']) == 2
    assert_unknown(disk, reply)


@pytest.mark.parametrize('door', ['python', 'mcp'])
@pytest.mark.parametrize('trained', [False, True, None], ids=['cold', 'trained', 'no-cell'])
@pytest.mark.parametrize('earlier_mode', ['fast', 'slow'])
def test_decision_during_opening_read_is_inside_construction_window(disk, monkeypatch, door, trained, earlier_mode):
    """A mode appended during the constructor's opening read is not a past review.

    An explicit entry already provides the invocation id before construction.
    Inject via the production writer inside the opening events() call, before
    that call reads the chain. No event reader or count is forged.
    """
    if trained:
        disk.host.mount('fast')
    else:
        monkeypatch.setattr(trained_route, 'source', lambda: None)
    if trained is None:
        monkeypatch.setattr(control, 'cell_inputs', lambda *args: None)
    injected = []
    real_events = disk.held.events

    def events(**filters):
        # reviewing() reads frame state before constructing Review. Inject only
        # when Review.__init__ is actually on stack, not in that earlier read.
        import inspect
        inside = any(frame.function == '__init__' and frame.frame.f_locals.get('self').__class__
                     is session_frame.Review for frame in inspect.stack()
                     if frame.frame.f_locals.get('self') is not None)
        if inside and not injected:
            boundary = disk.frame.boundary
            data = dict(mode=earlier_mode, router_kind='cold_rule', risk='medium', novelty='seen',
                        competence_event='f' * 64, choice_reason='fallback')
            result = REAL_APPEND(boundary.record, boundary.task, boundary.run, 'mode_selected',
                session_id=boundary.session_id, phase=boundary.phase,
                invocation_id=boundary.invocation_id, data=data)
            assert result.status == 'written'
            injected.append(result.event_id)
        return real_events(**filters)

    monkeypatch.setattr(disk.held, 'events', events)
    reply = disk.invoke(door)
    decisions = [e for e in disk.events() if e.kind == 'mode_selected']
    assert len(decisions) == 2 and injected == [decisions[0].event_id]
    assert len({e.data['invocation_id'] for e in decisions}) == 1
    assert not [e for e in disk.events() if e.kind == 'review_invoked'], (
        'decision written during construction was treated as past history', route(reply))
    assert_unknown(disk, reply)


@pytest.mark.parametrize('door', ['python', 'mcp'])
@pytest.mark.parametrize('fault', ['raises', 'false'])
def test_late_discard_annotation_failure_is_visible(disk, monkeypatch, door, fault):
    """A failed discard write cannot silently leave an effective fast record."""
    disk.host.mount('fast')
    modes, injected, refused = [], [], []

    def append(*args, **kwargs):
        result = REAL_APPEND(*args, **kwargs)
        if args[3] == 'mode_selected':
            modes.append((args, kwargs))
        if args[3] == 'budget_snapshot' and not injected:
            injected.append(REAL_APPEND(*modes[0][0], **modes[0][1]).event_id)
        return result

    def annotate(event):
        refused.append(event.event_id)
        if fault == 'raises':
            raise OSError('annotation store unavailable')
        return False

    monkeypatch.setattr(typed_writer, 'append_typed', append)
    monkeypatch.setattr(disk.held, 'annotate', annotate)
    reply = disk.invoke(door)
    assert_unknown(disk, reply)
    assert refused
    snapshots = [e for e in disk.events() if e.kind == 'budget_snapshot']
    fast = [e for e in snapshots if e.data['max_requests'] == FAST_REVIEW.requests]
    notes = disk.held.annotations(disk.frame.boundary.task)
    discarded = {e.data['target'] for e in notes if e.data.get('note') == 'DISCARDED'}
    assert all(e.event_id in discarded for e in fast), 'fast meter remains recorded without DISCARDED'
