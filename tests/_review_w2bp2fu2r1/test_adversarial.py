"""Fu2 review 1: production snapshots, disk read faults, cold audit count and stops.

Evaluation is scripted; routing, readback, disk writer, scope, budget and MCP reply
are production. Each node has the runner plugin's 90 second process watchdog.
"""
import asyncio
from pathlib import Path

import pytest

from g6.harness import control, session_frame, trained_route
from g6.harness.shared_budget import FAST_REVIEW, SLOW_REVIEW
from g6.harness.workflow import typed_writer
from g6.mcp import review_reply
from tests._review_w2bp2r4.test_adversarial import rig, route  # noqa: F401
from tests._review_w2bp2fu4.test_adversarial import disk, REAL_APPEND, cell_kind  # noqa: F401


def safe(reply, disk):
    scope = disk.host.observations[-1]
    assert route(reply) == dict(router='cold_rule', mode='slow', reason='not_recorded'), route(reply)
    assert scope.mode == 'slow' and scope.budget.ceilings == SLOW_REVIEW
    assert scope.mode_result is None and scope.invoked is None
    assert reply.get('warning_card')
    compact = review_reply.compact(reply, 'fu2r1', None)
    assert route(compact) == route(reply) and compact.get('warning_card')


@pytest.mark.parametrize('door', ['python', 'mcp'])
@pytest.mark.parametrize('when', ['before', 'after'])
@pytest.mark.parametrize('fault', ['open', 'decode', 'partial', 'schema', 'duplicate_id'])
def test_disk_store_damage_fails_safe(disk, monkeypatch, door, when, fault):
    disk.host.path.write_bytes(b'null')
    chain = disk.held.run_chain(disk.frame.boundary.task, disk.frame.boundary.run).path
    opened = Path.open
    def damaged_open(path, *args, **kwargs):
        if path == chain:
            raise PermissionError('audit store unavailable')
        return opened(path, *args, **kwargs)
    def damage():
        raw = chain.read_bytes()
        if fault == 'open':
            monkeypatch.setattr(Path, 'open', damaged_open)
        elif fault == 'decode':
            chain.write_bytes(raw + b'\xff\n')
        elif fault == 'partial':
            chain.write_bytes(raw[:-12])
        elif fault == 'schema':
            chain.write_bytes(raw.replace(b'"w_version": 1', b'"w_version": 9'))
        else:
            chain.write_bytes(raw + raw.splitlines(keepends=True)[-1])
    def append(*args, **kwargs):
        result = REAL_APPEND(*args, **kwargs)
        if args[3] == ('competence_assessed' if when == 'before' else 'mode_selected'):
            damage()
        return result
    monkeypatch.setattr(typed_writer, 'append_typed', append)
    safe(disk.invoke(door), disk)


@pytest.mark.parametrize('door', ['python', 'mcp'])
@pytest.mark.parametrize('kind', ['ordinary', 'high', 'novel'])
@pytest.mark.parametrize('second', ['same', 'opposite'])
def test_cold_readback_rejects_two_new_mode_decisions(disk, monkeypatch, door, kind, second):
    """Both events are durably written, schema valid, and in this review's invocation.

    This tests audit uniqueness, not trained schema/attribution requirements.
    A faulty sink must not establish agreement by picking one of two decisions.
    """
    disk.host.path.write_bytes(b'null')
    cell_kind(disk, monkeypatch, kind)
    written = []
    def append(*args, **kwargs):
        result = REAL_APPEND(*args, **kwargs)
        if args[3] == 'mode_selected':
            data = dict(kwargs['data'])
            if second == 'opposite':
                data['mode'] = 'slow' if data['mode'] == 'fast' else 'fast'
            extra = REAL_APPEND(*args, **dict(kwargs, data=data))
            assert result.status == extra.status == 'written'
            assert result.event_id != extra.event_id and result.seq != extra.seq
            written.extend([result.event_id, extra.event_id])
        return result
    monkeypatch.setattr(typed_writer, 'append_typed', append)
    reply = disk.invoke(door)
    events = [e for e in disk.events() if e.kind == 'mode_selected']
    assert len(events) == 2 and {e.event_id for e in events} == set(written)
    safe(reply, disk)


@pytest.mark.parametrize('door', ['python', 'mcp'])
@pytest.mark.parametrize('reader', ['record', 'session'])
@pytest.mark.parametrize('when', ['before', 'after'])
@pytest.mark.parametrize('stop', [KeyboardInterrupt, asyncio.CancelledError, GeneratorExit],
                         ids=['interrupt', 'cancel', 'generator'])
def test_new_cold_readback_stops_escape(rig, monkeypatch, door, reader, when, stop):
    rig.path.write_bytes(b'null')
    frame = rig.frame
    if reader == 'session':
        monkeypatch.delattr(frame.boundary.record, 'events')
    owner = frame.boundary.record if reader == 'record' else frame
    name = 'events' if reader == 'record' else '_events'
    original = getattr(owner, name)
    calls = []
    def stopped(*args, **kwargs):
        monkeypatch.setattr(owner, name, original)
        calls.append(when)
        raise stop('requested stop')
    def append(*args, **kwargs):
        result = rig.append(*args, **kwargs)
        if args[3] == ('competence_assessed' if when == 'before' else 'mode_selected'):
            monkeypatch.setattr(owner, name, stopped)
        return result
    monkeypatch.setattr(typed_writer, 'append_typed', append)
    with pytest.raises(stop):
        with session_frame.use(frame):
            if door == 'python':
                with control.reviewing('stop', rig.root, 'HEAD', 'Review routing'):
                    rig.evaluate(rig.root)
            else:
                review_reply.review(rig.root, base='HEAD', task='Review routing', requirements=[])
    assert calls == [when] and not rig.observations
    assert not [e for e in rig.stored if e.kind == 'review_invoked']
    assert len([e for e in rig.stored if e.kind == 'mode_selected']) == (when == 'after')
    assert trained_route._ROUTE.get() is None
    assert session_frame._REVIEW.get() is None and session_frame._INVOCATION.get() is None


@pytest.mark.parametrize('door', ['python', 'mcp'])
@pytest.mark.parametrize('kind', ['ordinary', 'high', 'novel'])
def test_disk_cold_positive_control(disk, monkeypatch, door, kind):
    disk.host.path.write_bytes(b'null')
    cell_kind(disk, monkeypatch, kind)
    reply = disk.invoke(door)
    scope = disk.host.observations[-1]
    event, = [e for e in disk.events() if e.kind == 'mode_selected']
    expected = 'fast' if kind == 'ordinary' else 'slow'
    assert route(reply) == dict(router='cold_rule', mode=expected, reason='invalid')
    assert event.data['mode'] == scope.mode == expected
    assert scope.budget.ceilings == (FAST_REVIEW if expected == 'fast' else SLOW_REVIEW)
    assert scope.mode_result.event_id == event.event_id


@pytest.mark.parametrize('door', ['python', 'mcp'])
@pytest.mark.parametrize('fault', ['fabricated', 'previous'])
@pytest.mark.parametrize('readable', [True, False], ids=['readable', 'unreadable'])
def test_unproven_identity_never_changes_allowance(disk, monkeypatch, door, fault, readable):
    disk.host.path.write_bytes(b'null')
    events = disk.held.events
    old = None
    if fault == 'previous':
        disk.invoke(door)
        old, = [e for e in disk.events() if e.kind == 'mode_selected']
    disk.host.observations.clear()
    prior = {e.event_id for e in disk.events()}
    def unavailable(**kwargs):
        raise OSError('cold reader unavailable')
    def append(*args, **kwargs):
        if args[3] == 'mode_selected':
            if fault == 'previous':
                return typed_writer.WriteResult('duplicate', event_id=old.event_id, seq=old.data['seq'])
            return typed_writer.WriteResult('written', event_id='f' * 64, seq=1000)
        result = REAL_APPEND(*args, **kwargs)
        if args[3] == 'competence_assessed' and not readable:
            monkeypatch.setattr(disk.held, 'events', unavailable)
        return result
    monkeypatch.setattr(typed_writer, 'append_typed', append)
    safe(disk.invoke(door), disk)
    added = [e for e in events(task=disk.frame.boundary.task, run=disk.frame.boundary.run)
             if e.event_id not in prior]
    assert not [e for e in added if e.kind in ('mode_selected', 'review_invoked')]


@pytest.mark.parametrize('door', ['python', 'mcp'])
@pytest.mark.parametrize('fault', ['fabricated', 'previous'])
@pytest.mark.parametrize('readable', [True, False], ids=['readable', 'unreadable'])
def test_unavailable_feature_cell_rejects_unproven_mode_identity(disk, monkeypatch, door, fault, readable):
    """A mounted policy plus an unreadable feature cell must not bypass cold ack safety.

    cell_inputs returns None in production when the diff cannot be read. The
    allowance is already slow here; this check concerns a false audit claim.
    """
    disk.host.path.write_bytes(b'null')
    old = None
    if fault == 'previous':
        disk.invoke(door)
        old, = [e for e in disk.events() if e.kind == 'mode_selected']
    disk.host.observations.clear()
    events = disk.held.events
    prior = {e.event_id for e in disk.events()}
    monkeypatch.setattr(control, 'cell_inputs', lambda *args: None)
    def unavailable(**kwargs):
        raise OSError('cold reader unavailable with no feature cell')
    def append(*args, **kwargs):
        if args[3] == 'mode_selected':
            if fault == 'previous':
                return typed_writer.WriteResult('duplicate', event_id=old.event_id, seq=old.data['seq'])
            return typed_writer.WriteResult('written', event_id='f' * 64, seq=1000)
        result = REAL_APPEND(*args, **kwargs)
        if args[3] == 'competence_assessed' and not readable:
            monkeypatch.setattr(disk.held, 'events', unavailable)
        return result
    monkeypatch.setattr(typed_writer, 'append_typed', append)
    reply = disk.invoke(door)
    scope = disk.host.observations[-1]
    assert scope.mode == 'slow' and scope.budget.ceilings == SLOW_REVIEW
    added = [e for e in events(task=disk.frame.boundary.task, run=disk.frame.boundary.run)
             if e.event_id not in prior]
    assert not [e for e in added if e.kind == 'mode_selected']
    invoked = [e for e in added if e.kind == 'review_invoked']
    assert not invoked, 'unproven mode ack was claimed by review_invoked; route=' + repr(route(reply)) + ': ' + str([
        (e.data['mode_event'], scope.mode_result.status) for e in invoked])
    assert scope.mode_result is None and scope.invoked is None
