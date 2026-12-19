"""Revision-bound offline review probes; watchdog supplied by review_fixtures.

Evaluation and feature inputs are scripted by the inherited rig. The disk
record, writer, read-back, review scope, allowance and MCP reply are production.
"""
import asyncio
from dataclasses import replace
import importlib
from types import SimpleNamespace

import pytest

from g6.harness import control, session_frame, trained_route
from g6.harness.shared_budget import FAST_REVIEW, SLOW_REVIEW
from g6.harness.workflow import typed_schema, typed_writer
from g6.mcp import review_reply
from tests._review_w2bp2r4.test_adversarial import rig, route  # noqa: F401
from tests._review_w2bp2fu4.test_adversarial import disk, REAL_APPEND, cell_kind  # noqa: F401


def safe(reply, disk):
    scope = disk.host.observations[-1]
    assert route(reply) == dict(router='cold_rule', mode='slow', reason='not_recorded'), route(reply)
    assert scope.mode == 'slow' and scope.budget.ceilings == SLOW_REVIEW
    assert scope.mode_result is None and scope.invoked is None
    assert 'unproven mode acknowledgement was ignored' in str(reply.get('warning_card'))
    compact = review_reply.compact(reply, 'review-two', None)
    assert route(compact) == route(reply)
    assert 'unproven mode acknowledgement was ignored' in str(compact.get('warning_card'))


@pytest.mark.parametrize('door', ['python', 'mcp'])
@pytest.mark.parametrize('unavailable', [False, True], ids=['cell', 'no-cell'])
@pytest.mark.parametrize('second', ['foreign_competence', 'legacy_missing_competence'])
def test_second_decision_in_same_invocation_is_not_ignored(disk, monkeypatch, door, unavailable, second):
    """A second decision still belongs to this invocation if its competence link is wrong.

    Both decisions are durably appended through the production record. The
    legacy case uses the record's supported untyped envelope, so it exercises
    one valid decision plus one incomplete decision in a readable store.
    """
    disk.host.path.write_bytes(b'null')
    if unavailable:
        monkeypatch.setattr(control, 'cell_inputs', lambda *args: None)
    append = disk.held.append
    extra = []

    # Use append_typed's completed call as the injection point, so the real
    # writer lock is no longer held when the second typed event is appended.
    def write(*args, **kwargs):
        result = REAL_APPEND(*args, **kwargs)
        if args[3] == 'mode_selected':
            event = next(e for e in disk.events() if e.event_id == result.event_id)
            # First event is already present: inject just the second one.
            original_append = append
            payload = dict(event.data, mode='slow' if event.data['mode'] == 'fast' else 'fast')
            if second == 'foreign_competence':
                payload['competence_event'] = 'f' * 64
                other = REAL_APPEND(*args, **dict(kwargs, data={
                    **kwargs['data'], 'mode': payload['mode'], 'competence_event': 'f' * 64}))
                assert other.status == 'written'
                extra.append(other.event_id)
            else:
                payload.pop('w_version')
                payload.pop('competence_event')
                payload['seq'] += 1000
                bad = replace(event, event_id='f' * 64, data=payload)
                assert typed_schema.validate('mode_selected', bad.data)
                assert original_append(bad)
                extra.append(bad.event_id)
        return result

    monkeypatch.setattr(typed_writer, 'append_typed', write)
    reply = disk.invoke(door)
    decisions = [e for e in disk.events() if e.kind == 'mode_selected']
    assert len(decisions) == 2 and len(extra) == 1
    assert len({e.data['invocation_id'] for e in decisions}) == 1
    assert len({e.data['session_id'] for e in decisions}) == 1
    invoked = [e for e in disk.events() if e.kind == 'review_invoked']
    assert not invoked, ('ambiguous invocation linked a mode decision', route(reply),
                         disk.host.observations[-1].mode)
    safe(reply, disk)


@pytest.mark.parametrize('door', ['python', 'mcp'])
def test_trained_readback_rejects_two_conflicting_decisions(disk, monkeypatch, door):
    """Two schema-valid trained decisions share the exact invocation and competence."""
    disk.host.mount('fast')
    written = []

    def write(*args, **kwargs):
        result = REAL_APPEND(*args, **kwargs)
        if args[3] == 'mode_selected':
            assert kwargs['data']['router_kind'] == 'trained'
            data = dict(kwargs['data'], mode='fast' if kwargs['data']['mode'] == 'slow' else 'slow')
            extra = REAL_APPEND(*args, **dict(kwargs, data=data))
            assert result.status == extra.status == 'written'
            written.extend((result.event_id, extra.event_id))
        return result

    monkeypatch.setattr(typed_writer, 'append_typed', write)
    reply = disk.invoke(door)
    decisions = [e for e in disk.events() if e.kind == 'mode_selected']
    assert len(decisions) == 2 and {e.event_id for e in decisions} == set(written)
    for key in ('session_id', 'invocation_id', 'competence_event', 'policy_sha256'):
        assert len({e.data[key] for e in decisions}) == 1
    assert {e.data['mode'] for e in decisions} == {'fast', 'slow'}
    assert not [e for e in disk.events() if e.kind == 'review_invoked'], (
        'conflicting trained decisions were linked', route(reply))
    safe(reply, disk)


@pytest.mark.parametrize('door', ['python', 'mcp'])
@pytest.mark.parametrize('stop', [KeyboardInterrupt, asyncio.CancelledError, GeneratorExit],
                         ids=['interrupt', 'cancel', 'generator'])
@pytest.mark.parametrize('stage', ['control', 'select', 'cold', 'judge', 'take'])
def test_lazy_import_stop_escapes(disk, monkeypatch, door, stop, stage):
    if stage in ('select', 'cold', 'judge') and not hasattr(trained_route, 'cold_select'):
        pytest.skip('This revision predates lazy imports in select/cold_select')
    if stage != 'judge':
        disk.host.path.write_bytes(b'null')
    real_import = importlib.import_module
    seen = []
    control_calls = []

    def stopped(name, *args, **kwargs):
        if name == 'g6.harness.control_data':
            control_calls.append(name)
            if (stage == 'control' or (stage == 'select' and len(control_calls) == 2)
                    or (stage in ('cold', 'judge') and len(control_calls) == 3)):
                seen.append(stage)
                raise stop('requested stop')
        if name == 'g6.harness.trained_route' and stage == 'take':
            # After the mode is persisted, Review reads back its reply route.
            if any(e.kind == 'mode_selected' for e in disk.events()):
                seen.append(stage)
                raise stop('requested stop')
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(importlib, 'import_module', stopped)
    monkeypatch.setattr(trained_route, 'import_module', stopped, raising=False)
    with pytest.raises(stop):
        disk.invoke(door)
    assert seen == [stage]
    assert not disk.host.observations
    assert not [e for e in disk.events() if e.kind in ('review_invoked', 'budget_snapshot')]
    assert session_frame._REVIEW.get() is None and session_frame._INVOCATION.get() is None
    if stage != 'take':
        assert trained_route._ROUTE.get() is None
        return

    # A later optional import failure must not publish the stopped call's
    # route. Continue through the same public door with production scope and
    # reply; the following review's actual allowance is the slow fallback.
    def missing(name, *args, **kwargs):
        if name == 'g6.harness.control_data':
            raise ImportError('control data temporarily unavailable')
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(importlib, 'import_module', missing)
    monkeypatch.setattr(trained_route, 'import_module', missing, raising=False)
    reply = disk.invoke(door)
    scope = disk.host.observations[-1]
    assert scope.mode == 'slow' and scope.budget.ceilings == SLOW_REVIEW
    assert scope.mode_result is None and scope.invoked is None
    assert route(reply) is None or route(reply)['mode'] == scope.mode, (
        'stopped review leaked its fast route into a later slow reply', route(reply))


