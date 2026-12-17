"""Fu review 3: real revision-bound routing, records, budgets and MCP replies.

Inherited rig scripts evaluation and supplies an actual decoded calibration;
disk restores the production writer. Faults target only the operation named.
"""
import asyncio
import json
from pathlib import Path

import pytest

from g6.harness import control, control_data, session_frame, trained_route
from g6.harness.shared_budget import FAST_REVIEW, SLOW_REVIEW
from g6.harness.workflow import typed_writer
from g6.mcp import review_reply
from tests._review_w2bp2r4.test_adversarial import rig, route  # noqa: F401
from tests._review_w2bp2fu2.test_adversarial import disk, REAL_APPEND  # noqa: F401


@pytest.mark.parametrize('door', ['python', 'mcp'])
@pytest.mark.parametrize('end,reason', [(10.5, 'unreadable'), (11., 'deadline')], ids=['before', 'deadline'])
def test_hash_failure_has_exactly_one_cold_mode_event(disk, monkeypatch, door, end, reason):
    ticks = [10.]
    original = trained_route.read
    monkeypatch.setattr(trained_route, 'read', lambda path: original(path, clock=lambda: ticks[0]))

    def failed_hash(raw):
        ticks[0] = end
        raise MemoryError('policy hash unavailable')

    monkeypatch.setattr(trained_route, 'sha256', failed_hash)
    reply = disk.invoke(door)
    scope = disk.host.observations[-1]
    selected = [e for e in disk.events() if e.kind == 'mode_selected']
    assert len(selected) == 1, f'cold fallback must have one mode_selected; got {len(selected)}; route={route(reply)}; allowance={scope.mode}'
    event, = selected
    assert event.data['router_kind'] == 'cold_rule'
    assert event.data['mode'] == scope.mode == route(reply)['mode'] == 'fast'
    assert scope.budget.ceilings == FAST_REVIEW
    assert route(reply) == dict(router='cold_rule', mode='fast', reason=reason)
    assert scope.mode_result.event_id == event.event_id


@pytest.mark.parametrize('door', ['python', 'mcp'])
@pytest.mark.parametrize('ack', ['unbacked', 'previous'], ids=['unbacked', 'previous_review'])
def test_unreadable_cold_ack_store_cannot_change_allowance(disk, monkeypatch, door, ack):
    disk.host.path.write_bytes(b'{}')
    old = None
    events = disk.held.events
    if ack == 'previous':
        assert route(disk.invoke(door))['mode'] == 'fast'
        old, = [e for e in disk.events() if e.kind == 'mode_selected']
    disk.host.observations.clear()
    prior = {e.event_id for e in disk.events()}

    def broken(**kwargs):
        raise OSError('reader unavailable before and after mode write')

    def append(*args, **kwargs):
        if args[3] == 'competence_assessed':
            result = REAL_APPEND(*args, **kwargs)
            monkeypatch.setattr(disk.held, 'events', broken)
            return result
        if args[3] == 'mode_selected':
            # This write does not happen. A valid-looking id is insufficient.
            if ack == 'previous':
                return typed_writer.WriteResult('duplicate', event_id=old.event_id, seq=old.data['seq'])
            return typed_writer.WriteResult('written', event_id='e' * 64, seq=1000)
        return REAL_APPEND(*args, **kwargs)

    monkeypatch.setattr(typed_writer, 'append_typed', append)
    reply = disk.invoke(door)
    scope = disk.host.observations[-1]
    added = [e for e in events(task=disk.frame.boundary.task, run=disk.frame.boundary.run) if e.event_id not in prior]
    assert not [e for e in added if e.kind == 'mode_selected']
    assert route(reply) == dict(router='cold_rule', mode='slow', reason='not_recorded'), (
        route(reply), scope.mode, scope.budget.ceilings, scope.mode_result, scope.invoked)
    assert scope.budget.ceilings == SLOW_REVIEW and scope.mode == 'slow'
    assert scope.mode_result is None and scope.invoked is None


@pytest.mark.parametrize('door', ['python', 'mcp'])
@pytest.mark.parametrize('fault', ['missing', 'wrong_type', 'directory', 'oversized', 'decode', 'invalid', 'unmounted'])
def test_other_cold_fallbacks_have_one_agreeing_event(disk, monkeypatch, door, fault):
    if fault == 'missing':
        disk.host.path.unlink()
    elif fault == 'wrong_type':
        monkeypatch.setattr(trained_route, 'source', lambda: object())
    elif fault == 'directory':
        monkeypatch.setattr(trained_route, 'source', lambda: disk.host.root)
    elif fault == 'unmounted':
        monkeypatch.setattr(trained_route, 'source', lambda: None)
    else:
        disk.host.path.write_bytes({'oversized': b' ' * (trained_route.MAX_POLICY_BYTES + 1),
                                   'decode': b'\xff', 'invalid': b'null'}[fault])
    reply = disk.invoke(door)
    scope = disk.host.observations[-1]
    event, = [e for e in disk.events() if e.kind == 'mode_selected']
    assert event.data['router_kind'] == 'cold_rule'
    assert event.data['mode'] == scope.mode == 'fast'
    assert scope.budget.ceilings == FAST_REVIEW
    assert route(reply) is None if fault == 'unmounted' else route(reply)['mode'] == 'fast'
    assert route(review_reply.compact(reply, 'fu3', None)) == route(reply)


@pytest.mark.parametrize('door', ['python', 'mcp'])
@pytest.mark.parametrize('cell_kind', ['high_risk', 'novel'])
@pytest.mark.parametrize('fault', ['missing', 'invalid', 'unreadable'])
def test_every_unusable_policy_fallback_is_fast(disk, monkeypatch, door, cell_kind, fault):
    """Literal lead ruling: every cold fallback is FAST, including these cells.

    This deliberately distinguishes the universal new ruling from the inherited
    cold rule's high-risk/novel exceptions; both versions retain those exceptions.
    """
    if cell_kind == 'high_risk':
        inputs = dict(language='python', ast_kind='function', test_loading='unknown', risk='high', oracle_mask=0)
        cell = control_data.feature_cell(**inputs)
        monkeypatch.setattr(control, 'cell_inputs', lambda *args: dict(inputs))
        disk.host.registry['cells'][0]['scope_id'] = cell[0]
    else:
        disk.host.registry['cells'].clear()
    if fault == 'missing':
        disk.host.path.unlink()
    elif fault == 'invalid':
        disk.host.path.write_bytes(b'null')
    else:
        opened = Path.open
        def unreadable(path, *args, **kwargs):
            if path == disk.host.path and args == ('rb',):
                raise OSError('policy unreadable')
            return opened(path, *args, **kwargs)
        monkeypatch.setattr(Path, 'open', unreadable)
    reply = disk.invoke(door)
    scope = disk.host.observations[-1]
    selected, = [e for e in disk.events() if e.kind == 'mode_selected']
    observed = (route(reply)['mode'], scope.mode, selected.data['mode'])
    # LEAD NOTE 2026-12-10 (w2b-p2-fu step 4): an unusable policy falls back to exactly the cold rule (FAST for ordinary cells, SLOW for high-risk or novel).
    assert observed == ('slow', 'slow', 'slow'), f'{cell_kind}/{fault}: reply, allowance, event={observed}; choice_reason={selected.data["choice_reason"]}'
    assert scope.budget.ceilings == SLOW_REVIEW


@pytest.mark.parametrize('door', ['python', 'mcp'])
@pytest.mark.parametrize('stop', [KeyboardInterrupt, asyncio.CancelledError, GeneratorExit], ids=['interrupt', 'cancel', 'generator'])
@pytest.mark.parametrize('checkpoint', [1, 2, 3, 4, 'exception_handler'])
def test_clock_stops_escape_without_routing(disk, monkeypatch, door, stop, checkpoint):
    original = trained_route.read
    calls = []
    def clock():
        calls.append(1)
        if checkpoint == 'exception_handler' and len(calls) == 3 or len(calls) == checkpoint:
            raise stop('clock stop')
        return 10.
    monkeypatch.setattr(trained_route, 'read', lambda path: original(path, clock=clock))
    if checkpoint == 'exception_handler':
        def decode(*args, **kwargs):
            raise ValueError('decode failed before clock stop')
        monkeypatch.setattr(trained_route, 'json_value', decode)
    with pytest.raises(stop):
        disk.invoke(door)
    assert not disk.host.observations
    assert not [e for e in disk.events() if e.kind in ('mode_selected', 'routing_policy', 'signal_calibration')]
    finished, = [e for e in disk.events() if e.kind == 'entry_finished']
    assert (finished.data['status'], finished.data['code']) == ('cancelled', 'stopped')


STOPS = [KeyboardInterrupt, asyncio.CancelledError, GeneratorExit]


@pytest.mark.parametrize('door', ['python', 'mcp'])
@pytest.mark.parametrize('stop', STOPS, ids=['interrupt', 'cancel', 'generator'])
@pytest.mark.parametrize('stage', ['source', 'open', 'read', 'close', 'hash', 'decode', 'validation',
    'calibration_write', 'policy_write', 'mode_write', 'calibration_readback', 'policy_readback', 'mode_readback'])
def test_stops_escape_and_finish_entry(disk, monkeypatch, door, stop, stage):
    original_events = disk.held.events
    raised = []

    def fail(*args, **kwargs):
        raised.append(stage)
        raise stop('requested stop')

    if stage == 'source':
        monkeypatch.setattr(trained_route, 'source', fail)
    elif stage in ('open', 'read', 'close'):
        original_open = Path.open

        class Stream:
            def __init__(self, handle):
                self.handle = handle
            def __enter__(self):
                return self
            def read(self, *args):
                return fail() if stage == 'read' else self.handle.read(*args)
            def __exit__(self, *args):
                self.handle.close()
                if stage == 'close':
                    fail()

        def opened(path, *args, **kwargs):
            if path == disk.host.path and args == ('rb',):
                if stage == 'open':
                    fail()
                return Stream(original_open(path, *args, **kwargs))
            return original_open(path, *args, **kwargs)

        monkeypatch.setattr(Path, 'open', opened)
    elif stage in ('hash', 'decode', 'validation'):
        monkeypatch.setattr(trained_route, {'hash': 'sha256', 'decode': 'json_value', 'validation': 'valid'}[stage], fail)
    else:
        target = {'calibration': 'signal_calibration', 'policy': 'routing_policy', 'mode': 'mode_selected'}[stage.split('_')[0]]

        def append(*args, **kwargs):
            if args[3] != target:
                return REAL_APPEND(*args, **kwargs)
            if stage.endswith('_write'):
                fail()
            result = REAL_APPEND(*args, **kwargs)
            # Stop on the real consumer's read by id, after the actual write.
            def readback(**filters):
                monkeypatch.setattr(disk.held, 'events', original_events)
                fail()
            monkeypatch.setattr(disk.held, 'events', readback)
            return result

        monkeypatch.setattr(typed_writer, 'append_typed', append)

    with pytest.raises(stop) as caught:
        disk.invoke(door)
    assert type(caught.value) is stop and raised == [stage]
    assert not disk.host.observations, 'stopped route must never evaluate or return a reply'
    finished, = [e for e in original_events(task=disk.frame.boundary.task, run=disk.frame.boundary.run) if e.kind == 'entry_finished']
    assert finished.data['status'] == 'cancelled' and finished.data['code'] == 'stopped', finished.data
    assert trained_route._ROUTE.get() is None
    assert session_frame._REVIEW.get() is None and session_frame._INVOCATION.get() is None
    chain = disk.held.run_chain(disk.frame.boundary.task, disk.frame.boundary.run).path
    assert chain.read_bytes().endswith(b'\n')
    for line in chain.read_bytes().splitlines():
        json.loads(line)
    assert not list(Path(typed_writer.session_path(disk.held, disk.frame.session_id)).parent.glob('*.part'))
