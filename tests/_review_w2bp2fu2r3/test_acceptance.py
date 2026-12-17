"""Independent disk-backed acceptance checks for decision and route ownership."""
import asyncio
import importlib
from dataclasses import replace

import pytest

from g6.core import component_process
from g6.harness import control, patch_review, session_frame, trained_route
from g6.harness.shared_budget import SLOW_REVIEW
from g6.harness.workflow import typed_writer
from g6.mcp import review_reply
from tests._review_w2bp2r4.test_adversarial import rig, route  # noqa: F401
from tests._review_w2bp2fu4.test_adversarial import disk, REAL_APPEND  # noqa: F401
from tests._review_w2bp2fu2r2.test_adversarial import safe


@pytest.mark.parametrize('door', ['python', 'mcp'])
@pytest.mark.parametrize('trained', [False, True, None], ids=['cold', 'trained', 'no-cell'])
@pytest.mark.parametrize('extra', ['same-mode', 'partial'])
def test_second_decision_after_write_is_unknown(disk, monkeypatch, door, trained, extra):
    if trained:
        disk.host.mount('fast')
    else:
        disk.host.path.write_bytes(b'null')
    if trained is None:
        monkeypatch.setattr(control, 'cell_inputs', lambda *args: None)

    def append(*args, **kwargs):
        result = REAL_APPEND(*args, **kwargs)
        if args[3] == 'mode_selected':
            if extra == 'same-mode':
                assert REAL_APPEND(*args, **kwargs).status == 'written'
            else:
                event, = [event for event in disk.events() if event.event_id == result.event_id]
                data = dict(event.data, seq=event.data['seq'] + 1000)
                data.pop('w_version')
                data.pop('mode')
                assert disk.held.append(replace(event, event_id='f' * 64, data=data))
        return result

    monkeypatch.setattr(typed_writer, 'append_typed', append)
    reply = disk.invoke(door)
    assert len([event for event in disk.events() if event.kind == 'mode_selected']) == 2
    assert not [event for event in disk.events() if event.kind == 'review_invoked']
    safe(reply, disk)


class HostStop(BaseException):
    pass


@pytest.mark.parametrize('door', ['python', 'mcp'])
@pytest.mark.parametrize('stop', [KeyboardInterrupt, asyncio.CancelledError, GeneratorExit, HostStop])
@pytest.mark.parametrize('stage', ['take', 'budget', 'invoked', 'evaluate', 'reply'])
def test_stop_at_decision_to_reply_boundary_discards_route(disk, monkeypatch, door, stop, stage):
    disk.host.mount('fast')
    raised = []
    fault = stop('requested stop')

    def halt():
        raised.append(stage)
        raise fault

    with monkeypatch.context() as stopping:
        if stage == 'take':
            stopping.setattr(trained_route, 'taken', halt)
        elif stage in ('budget', 'invoked'):
            target = 'budget_snapshot' if stage == 'budget' else 'review_invoked'

            def append(*args, **kwargs):
                if args[3] == target and not raised:
                    halt()
                return REAL_APPEND(*args, **kwargs)

            stopping.setattr(typed_writer, 'append_typed', append)
        elif stage == 'evaluate':
            stopping.setattr(patch_review, 'review_patch', lambda *a, **kw: halt())
            stopping.setattr(disk.host, 'evaluate', lambda *a, **kw: halt())
        else:
            stopping.setattr(trained_route, 'reply_fields', halt)
        with pytest.raises(stop) as caught:
            disk.invoke(door)
        assert caught.value is fault
    assert raised == [stage]
    assert trained_route._ROUTE.get() is None
    assert session_frame._REVIEW.get() is None and session_frame._INVOCATION.get() is None

    # No route helper runs on the next review. Its reply and actual allowance
    # must still agree and cannot consume the stopped call's fast route.
    real_import = importlib.import_module

    def missing(name, *args, **kwargs):
        if name == 'g6.harness.control_data':
            raise ImportError('optional module unavailable')
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(importlib, 'import_module', missing)
    reply = disk.invoke(door)
    scope = disk.host.observations[-1]
    assert scope.mode == 'slow' and scope.budget.ceilings == SLOW_REVIEW
    assert scope.mode_result is None and scope.invoked is None
    assert route(reply) is None or route(reply)['mode'] == scope.mode


@pytest.mark.parametrize('door', ['python', 'mcp'])
@pytest.mark.parametrize('fault', ['exception', 'timeout', 'deadline', 'host-stop'])
def test_failed_evaluation_does_not_leak_into_later_reply(disk, monkeypatch, door, fault):
    disk.host.mount('fast')
    error = {'exception': RuntimeError('evaluation failed'), 'timeout': TimeoutError('evaluation timed out'),
             'deadline': component_process.ExecutionInterrupted('allowance ended'),
             'host-stop': component_process.ExecutionInterrupted('operator stopped', stopped=True)}[fault]

    def failed(*args, **kwargs):
        raise error

    with monkeypatch.context() as failing:
        failing.setattr(patch_review, 'review_patch', failed)
        failing.setattr(disk.host, 'evaluate', failed)
        if door == 'mcp' and fault in ('deadline', 'host-stop'):
            reply = disk.invoke(door)
            assert reply['ok'] is False and 'assessment' not in reply
        else:
            with pytest.raises(type(error)):
                disk.invoke(door)
    assert trained_route._ROUTE.get() is None and session_frame._REVIEW.get() is None
    digest, _ = disk.host.mount('slow')
    reply = disk.invoke(door)
    scope = disk.host.observations[-1]
    assert route(reply) == dict(router='trained', mode='slow', reason='measured_cost', policy_sha256=digest)
    assert scope.mode == 'slow' and scope.budget.ceilings == SLOW_REVIEW
    event, = [event for event in disk.events() if event.event_id == scope.mode_result.event_id]
    assert event.data['mode'] == route(reply)['mode']
    assert scope.invoked is not None
    assert route(review_reply.compact(reply, 'review-three', None)) == route(reply)
