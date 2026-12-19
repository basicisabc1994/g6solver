"""Last follow-up review: named-revision code, real records and local faults.

No git history, network or model process is needed. The inherited rig scripts
evaluation and supplies calibration; the disk fixture restores production writes.
Every test, including fixtures, has the runner plugin's 90-second hard watchdog.
"""
import asyncio
from dataclasses import replace
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.harness import control, control_data, session_frame, trained_route
from g6.harness.shared_budget import FAST_REVIEW, SLOW_REVIEW
from g6.harness.workflow import record, typed_writer
from g6.harness.workflow_boundary import EventBoundary
from g6.mcp import review_reply
from tests._review_w2bp2r4.test_adversarial import rig, route  # noqa: F401

REAL_APPEND = typed_writer.append_typed


@pytest.fixture
def disk(rig, monkeypatch):
    monkeypatch.setattr(typed_writer, 'append_typed', REAL_APPEND)
    held = record.ProjectRecord('b' * 64)
    task = 'a' * 64
    run = held.start_run(task, 'tool_calls', 'fu4-local', baseline_sha256='c' * 64)
    frame = session_frame.Frame(EventBoundary(held, task, run, hashlib.sha256(b'fu4').hexdigest(), 'repair'),
                                rig.root, 'Review routing', client='codex')

    def invoke(door='mcp'):
        with session_frame.use(frame), frame.entry('tool_review_patch', 'd' * 64, 'e' * 64):
            if door == 'python':
                with control.reviewing('stop', rig.root, 'HEAD', 'Review routing'):
                    return rig.evaluate(rig.root)
            return review_reply.review(rig.root, base='HEAD', task='Review routing', requirements=[])

    return SimpleNamespace(host=rig, frame=frame, held=held, invoke=invoke,
                           events=lambda: held.events(task=task, run=run))


def cell_kind(disk, monkeypatch, kind):
    if kind == 'high':
        inputs = dict(language='python', ast_kind='function', test_loading='unknown', risk='high', oracle_mask=0)
        cell = control_data.feature_cell(**inputs)
        monkeypatch.setattr(control, 'cell_inputs', lambda *a: dict(inputs))
        disk.host.registry['cells'][0]['scope_id'] = cell[0]
    elif kind == 'novel':
        disk.host.registry['cells'].clear()


@pytest.mark.parametrize('door', ['python', 'mcp'])
@pytest.mark.parametrize('kind', ['ordinary', 'high', 'novel'])
@pytest.mark.parametrize('fault', ['hash', 'missing', 'wrong_type', 'invalid', 'decode', 'digestless', 'open', 'source'])
def test_real_disk_cold_rule_single_event(disk, monkeypatch, door, kind, fault):
    cell_kind(disk, monkeypatch, kind)
    if fault == 'hash':
        def fails(raw):
            raise MemoryError('hash unavailable')
        monkeypatch.setattr(trained_route, 'sha256', fails)
    elif fault == 'missing':
        disk.host.path.unlink()
    elif fault == 'wrong_type':
        monkeypatch.setattr(trained_route, 'source', lambda: object())
    elif fault in ('invalid', 'decode'):
        disk.host.path.write_bytes(b'null' if fault == 'invalid' else b'\xff')
    elif fault == 'digestless':
        monkeypatch.setattr(trained_route, 'sha256', lambda raw: None)
    elif fault == 'source':
        def source():
            raise OSError('source unavailable')
        monkeypatch.setattr(trained_route, 'source', source)
    else:
        opened = Path.open
        def unreadable(path, *a, **kw):
            if path == disk.host.path and a == ('rb',):
                raise OSError('open unavailable')
            return opened(path, *a, **kw)
        monkeypatch.setattr(Path, 'open', unreadable)
    reply = disk.invoke(door)
    scope = disk.host.observations[-1]
    expected = 'fast' if kind == 'ordinary' else 'slow'
    selected, = [e for e in disk.events() if e.kind == 'mode_selected']
    assert selected.data['router_kind'] == 'cold_rule'
    assert selected.data['mode'] == scope.mode == expected
    assert scope.budget.ceilings == (FAST_REVIEW if expected == 'fast' else SLOW_REVIEW)
    assert scope.mode_result.event_id == selected.event_id
    invoked, = [e for e in disk.events() if e.kind == 'review_invoked']
    assert invoked.data['mode_event'] == selected.event_id
    assert selected.data['seq'] < invoked.data['seq']
    if fault != 'source':
        assert route(reply)['router'] == 'cold_rule' and route(reply)['mode'] == expected
    assert route(review_reply.compact(reply, 'fu4', None)) == route(reply)


@pytest.mark.parametrize('door', ['python', 'mcp'])
@pytest.mark.parametrize('stop', [KeyboardInterrupt, asyncio.CancelledError, GeneratorExit], ids=['interrupt', 'cancel', 'generator'])
@pytest.mark.parametrize('policy', ['trained', 'cold'])
def test_stop_inside_mode_append_preserves_readable_record(disk, monkeypatch, door, stop, policy):
    if policy == 'cold':
        disk.host.path.write_bytes(b'null')
    append = disk.held.append
    seen = []
    def stopped(event):
        if event.kind == 'mode_selected':
            seen.append(event)
            raise stop('stop after durable sequence reservation, before event append')
        return append(event)
    monkeypatch.setattr(disk.held, 'append', stopped)
    with pytest.raises(stop):
        disk.invoke(door)
    assert len(seen) == 1
    assert not disk.host.observations
    events = disk.events()
    finished, = [e for e in events if e.kind == 'entry_finished']
    assert (finished.data['status'], finished.data['code']) == ('cancelled', 'stopped')
    assert not [e for e in events if e.kind in ('mode_selected', 'review_invoked')]
    assert trained_route._ROUTE.get() is None
    index = typed_writer.load_session(disk.held, disk.frame.session_id, disk.frame.boundary.task)
    positions = sorted(e.data['seq'] for e in events if e.data.get('session_id') == disk.frame.session_id)
    # session_store.reserve_sequence explicitly preserves an unused reservation
    # after an interrupted append; a gap is not a truncated/invalid record.
    assert set(range(index['next_seq'])) - set(positions) == {seen[0].data['seq']}
    chain = disk.held.run_chain(disk.frame.boundary.task, disk.frame.boundary.run).path
    assert chain.read_bytes().endswith(b'\n')
    for line in chain.read_bytes().splitlines():
        json.loads(line)
    assert not list(typed_writer.session_path(disk.held, disk.frame.session_id).parent.glob('*.part'))


@pytest.mark.parametrize('door', ['python', 'mcp'])
@pytest.mark.parametrize('policy', ['trained', 'cold'])
@pytest.mark.parametrize('fault', ['none', 'raises'])
def test_final_ack_failure_is_reported(disk, monkeypatch, door, policy, fault):
    if policy == 'cold':
        disk.host.path.write_bytes(b'null')
    def append(*a, **kw):
        if a[3] == 'mode_selected':
            if fault == 'raises':
                raise OSError('mode write failed')
            return None
        return REAL_APPEND(*a, **kw)
    monkeypatch.setattr(typed_writer, 'append_typed', append)
    reply = disk.invoke(door)
    scope = disk.host.observations[-1]
    assert route(reply) == dict(router='cold_rule', mode='slow', reason='not_recorded'), route(reply)
    assert scope.mode == 'slow' and scope.budget.ceilings == SLOW_REVIEW
    assert scope.mode_result is None and scope.invoked is None


@pytest.mark.parametrize('door', ['python', 'mcp'])
@pytest.mark.parametrize('fault', ['session', 'task', 'run', 'invocation', 'phase', 'schema',
                                  'mode', 'competence', 'duplicate', 'collision', 'truncate', 'rewrite', 'read_raises'])
def test_cold_mode_ack_is_read_back(disk, monkeypatch, door, fault):
    disk.host.path.write_bytes(b'null')
    events = disk.held.events
    chain = disk.held.run_chain(disk.frame.boundary.task, disk.frame.boundary.run).path
    def append(*a, **kw):
        result = REAL_APPEND(*a, **kw)
        if a[3] != 'mode_selected':
            return result
        if fault in ('truncate', 'rewrite'):
            raw = chain.read_bytes()
            chain.write_bytes(raw[:-10] if fault == 'truncate' else raw.replace(b'"mode": "fast"', b'"mode": "slow"'))
        else:
            def changed(**filters):
                if fault == 'read_raises':
                    raise OSError('mode record no longer readable')
                found = list(events(**filters))
                index = next(i for i, e in enumerate(found) if e.event_id == result.event_id)
                event = found[index]
                if fault == 'duplicate':
                    return (*found, event)
                if fault == 'collision':
                    return (*found, replace(event, event_id='f' * 64))
                values = vars(event).copy()
                values['data'] = dict(event.data)
                if fault in ('task', 'run'):
                    values[fault] = '9' * (32 if fault == 'run' else 64)
                else:
                    key = dict(session='session_id', invocation='invocation_id', phase='phase', schema='router_kind',
                               mode='mode', competence='competence_event')[fault]
                    values['data'][key] = dict(phase='observe', schema='bad', mode='slow').get(fault, '9' * 64)
                found[index] = SimpleNamespace(**values)
                return tuple(found)
            monkeypatch.setattr(disk.held, 'events', changed)
        return result
    monkeypatch.setattr(typed_writer, 'append_typed', append)
    reply = disk.invoke(door)
    scope = disk.host.observations[-1]
    assert route(reply) == dict(router='cold_rule', mode='slow', reason='not_recorded'), route(reply)
    assert scope.mode == 'slow' and scope.budget.ceilings == SLOW_REVIEW
    assert scope.mode_result is None and scope.invoked is None


@pytest.mark.parametrize('door', ['python', 'mcp'])
@pytest.mark.parametrize('stop', [KeyboardInterrupt, asyncio.CancelledError, GeneratorExit], ids=['interrupt', 'cancel', 'generator'])
@pytest.mark.parametrize('stage', ['exists', 'plain_file', 'cold_ack_readback'])
def test_additional_stops_escape(disk, monkeypatch, door, stop, stage):
    called = []
    def stopped(*a, **kw):
        called.append(stage)
        raise stop('requested stop')
    if stage == 'exists':
        exists = Path.exists
        monkeypatch.setattr(Path, 'exists', lambda path: stopped() if path == disk.host.path else exists(path))
    elif stage == 'plain_file':
        from g6.core import storage
        original = storage.plain_file
        monkeypatch.setattr(storage, 'plain_file', lambda path: stopped() if path == disk.host.path else original(path))
    else:
        disk.host.path.write_bytes(b'null')
        events = disk.held.events
        def append(*a, **kw):
            result = REAL_APPEND(*a, **kw)
            if a[3] == 'mode_selected':
                def readback(**filters):
                    monkeypatch.setattr(disk.held, 'events', events)
                    stopped()
                monkeypatch.setattr(disk.held, 'events', readback)
            return result
        monkeypatch.setattr(typed_writer, 'append_typed', append)
    with pytest.raises(stop):
        disk.invoke(door)
    assert called == [stage]
    assert not disk.host.observations
    finished, = [e for e in disk.events() if e.kind == 'entry_finished']
    assert (finished.data['status'], finished.data['code']) == ('cancelled', 'stopped')
    assert trained_route._ROUTE.get() is None
    assert session_frame._REVIEW.get() is None and session_frame._INVOCATION.get() is None

