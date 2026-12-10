"""Independent acceptance coverage of the repair's claimed safe paths."""
import importlib
from types import SimpleNamespace

import pytest

from g6.harness import control, session_frame, trained_route
from g6.harness.shared_budget import FAST_REVIEW, SLOW_REVIEW
from g6.harness.workflow import typed_writer
from g6.mcp import review_reply
from tests._review_w2bp2r4.test_adversarial import rig, route  # noqa: F401
from tests._review_w2bp2fu4.test_adversarial import disk, REAL_APPEND, cell_kind  # noqa: F401


IGNORED = 'unproven mode acknowledgement was ignored'


@pytest.mark.parametrize('door', ['python', 'mcp'])
@pytest.mark.parametrize('mounted', [True, False], ids=['mounted', 'unmounted'])
def test_unavailable_positive_is_fresh_and_warns_only_on_ignored_ack(disk, monkeypatch, door, mounted):
    disk.host.path.write_bytes(b'null')
    if not mounted:
        monkeypatch.setattr(trained_route, 'source', lambda: None)
    monkeypatch.setattr(control, 'cell_inputs', lambda *args: None)
    for _ in range(2):
        prior = {e.event_id for e in disk.events()}
        reply = disk.invoke(door)
        scope = disk.host.observations[-1]
        added = [e for e in disk.events() if e.event_id not in prior]
        mode, = [e for e in added if e.kind == 'mode_selected']
        invoked, = [e for e in added if e.kind == 'review_invoked']
        assert mode.task == scope.boundary.task and mode.run == scope.boundary.run
        assert mode.data['invocation_id'] == scope.boundary.invocation_id
        assert mode.data['phase'] == scope.boundary.phase
        assert mode.data['choice_reason'] == 'fallback'
        assert scope.mode == mode.data['mode'] == 'slow'
        assert scope.budget.ceilings == SLOW_REVIEW
        assert invoked.data['mode_event'] == scope.mode_result.event_id == mode.event_id
        assert route(reply) == dict(router='cold_rule', mode='slow', reason='invalid')
        assert IGNORED not in str(reply.get('warning_card'))


@pytest.mark.parametrize('door', ['python', 'mcp'])
@pytest.mark.parametrize('mounted', [True, False], ids=['mounted', 'unmounted'])
@pytest.mark.parametrize('ack', ['fabricated', 'earlier', 'delayed_foreign', 'missing'])
@pytest.mark.parametrize('readable', [True, False], ids=['readable', 'unreadable'])
def test_unavailable_ignores_ack_at_every_door(disk, monkeypatch, door, mounted, ack, readable):
    disk.host.path.write_bytes(b'null')
    if not mounted:
        monkeypatch.setattr(trained_route, 'source', lambda: None)
    monkeypatch.setattr(control, 'cell_inputs', lambda *args: None)
    old = None
    if ack in ('earlier', 'delayed_foreign'):
        disk.invoke(door)
        old, = [e for e in disk.events() if e.kind == 'mode_selected']
    prior = {e.event_id for e in disk.events()}
    reader = disk.held.events
    mode_attempted = []

    def events(**filters):
        if not readable:
            raise OSError('audit reader unavailable')
        found = reader(**filters)
        if ack == 'delayed_foreign' and not mode_attempted:
            # A delayed old decision first appears during this call's after
            # read. Its invocation still belongs to the previous call.
            found = tuple(e for e in found if e.event_id != old.event_id)
        return found

    monkeypatch.setattr(disk.held, 'events', events)

    def write(*args, **kwargs):
        if args[3] == 'mode_selected':
            mode_attempted.append(True)
            if old is not None:
                return typed_writer.WriteResult('duplicate', event_id=old.event_id, seq=old.data['seq'])
            if ack == 'missing':
                return typed_writer.WriteResult('missing')
            return typed_writer.WriteResult('written', event_id='f' * 64, seq=1000)
        return REAL_APPEND(*args, **kwargs)

    monkeypatch.setattr(typed_writer, 'append_typed', write)
    reply = disk.invoke(door)
    scope = disk.host.observations[-1]
    added = [e for e in reader(task=scope.boundary.task, run=scope.boundary.run) if e.event_id not in prior]
    assert mode_attempted == [True]
    assert not [e for e in added if e.kind in ('mode_selected', 'review_invoked')]
    assert scope.mode_result is None and scope.invoked is None
    assert scope.mode == 'slow' and scope.budget.ceilings == SLOW_REVIEW
    assert route(reply) == dict(router='cold_rule', mode='slow', reason='not_recorded')
    assert IGNORED in str(reply['warning_card'])
    assert IGNORED in str(review_reply.compact(reply, 'acceptance', None)['warning_card'])


@pytest.mark.parametrize('door', ['python', 'mcp'])
@pytest.mark.parametrize('kind', ['ordinary', 'high', 'novel'])
@pytest.mark.parametrize('absent', ['task', 'run', 'invocation_id', 'phase'])
def test_absent_attribution_keeps_cold_route_without_link(disk, monkeypatch, door, kind, absent):
    disk.host.path.write_bytes(b'null')
    cell_kind(disk, monkeypatch, kind)
    events = disk.held.events

    def unattributed(**filters):
        found = []
        for event in events(**filters):
            if event.kind == 'mode_selected':
                values = dict(vars(event), data=dict(event.data))
                (values if absent in ('task', 'run') else values['data']).pop(absent)
                event = SimpleNamespace(**values)
            found.append(event)
        return tuple(found)

    monkeypatch.setattr(disk.held, 'events', unattributed)
    reply = disk.invoke(door)
    scope = disk.host.observations[-1]
    expected = 'fast' if kind == 'ordinary' else 'slow'
    assert scope.mode == expected
    assert scope.budget.ceilings == (FAST_REVIEW if expected == 'fast' else SLOW_REVIEW)
    assert scope.mode_result is None and scope.invoked is None
    assert route(reply) == dict(router='cold_rule', mode=expected, reason='invalid')
    assert IGNORED in str(reply['warning_card'])
    assert not [e for e in events(task=scope.boundary.task, run=scope.boundary.run) if e.kind == 'review_invoked']


@pytest.mark.parametrize('door', ['python', 'mcp'])
@pytest.mark.parametrize('stage', ['control', 'select', 'cold', 'judge'])
def test_import_failure_at_use_falls_back_slow(disk, monkeypatch, door, stage):
    if stage != 'judge':
        disk.host.path.write_bytes(b'null')
    original = importlib.import_module
    calls = []
    at = {'control': 1, 'select': 2, 'cold': 3, 'judge': 3}[stage]

    def missing(name, *args, **kwargs):
        if name == 'g6.harness.control_data':
            calls.append(name)
            if len(calls) == at:
                raise ImportError('optional routing module unavailable')
        return original(name, *args, **kwargs)

    monkeypatch.setattr(importlib, 'import_module', missing)
    monkeypatch.setattr(trained_route, 'import_module', missing)
    reply = disk.invoke(door)
    scope = disk.host.observations[-1]
    assert len(calls) == at
    assert reply['ok'] and reply.get('warning_card')
    assert scope.mode == 'slow' and scope.budget.ceilings == SLOW_REVIEW
    assert scope.mode_result is None and scope.invoked is None
    assert not [e for e in disk.events() if e.kind in ('mode_selected', 'review_invoked')]

