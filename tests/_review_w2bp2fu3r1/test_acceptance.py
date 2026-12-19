"""Independent positive checks for legacy windows and inherited review owners."""
import asyncio
from contextlib import nullcontext

import pytest

from g6.harness import control, patch_review, session_frame, trained_route
from g6.harness.shared_budget import FAST_REVIEW, SLOW_REVIEW
from g6.harness.workflow import typed_writer
from g6.metaharness.jobs import Jobs
from g6.mcp import review_reply
from tests._review_w2bp2r2.test_adversarial import rig as legacy_rig, evaluate, make_policy  # noqa: F401
from tests._review_w2bp2r4.test_adversarial import rig, route  # noqa: F401
from tests._review_w2bp2fu4.test_adversarial import disk, REAL_APPEND  # noqa: F401
from tests._review_w2bp2fu2r3.test_adversarial import invoke


@pytest.mark.parametrize('door', ['python', 'mcp'])
@pytest.mark.parametrize('trained', [False, True, None], ids=['cold', 'trained', 'no-cell'])
@pytest.mark.parametrize('other_mode', ['fast', 'slow'])
def test_decision_after_baseline_before_competence_is_rejected(disk, monkeypatch, door, trained, other_mode):
    if trained:
        disk.host.mount('fast')
    else:
        monkeypatch.setattr(trained_route, 'source', lambda: None)
    if trained is None:
        monkeypatch.setattr(control, 'cell_inputs', lambda *args: None)
    injected = []

    def append(*args, **kwargs):
        if args[3] == 'competence_assessed' and not injected:
            data = dict(mode=other_mode, router_kind='cold_rule', risk='medium', novelty='seen',
                        competence_event='f' * 64, choice_reason='fallback')
            result = REAL_APPEND(*(*args[:3], 'mode_selected'), **dict(kwargs, data=data))
            assert result.status == 'written'
            injected.append(result.event_id)
        return REAL_APPEND(*args, **kwargs)

    monkeypatch.setattr(typed_writer, 'append_typed', append)
    reply = disk.invoke(door)
    scope = disk.host.observations[-1]
    events = disk.events()
    decisions = [e for e in events if e.kind == 'mode_selected']
    competence, = [e for e in events if e.kind == 'competence_assessed']
    assert len(decisions) == 2 and decisions[0].event_id == injected[0]
    assert decisions[0].data['seq'] < competence.data['seq'] < decisions[1].data['seq']
    assert scope.mode_result is None and scope.invoked is None
    assert scope.mode == 'slow' and scope.budget.ceilings == SLOW_REVIEW
    assert route(reply) == dict(router='cold_rule', mode='slow', reason='not_recorded')
    assert 'unproven mode acknowledgement was ignored' in str(reply.get('warning_card'))


@pytest.mark.parametrize('door', ['python', 'mcp'])
@pytest.mark.parametrize('trained', [False, True], ids=['cold', 'trained'])
@pytest.mark.parametrize('stage', ['competence', 'mode', 'budget'])
@pytest.mark.parametrize('link', ['own', 'foreign', 'absent'])
def test_legacy_window_attribution_at_three_stages(legacy_rig, monkeypatch, door, trained, stage, link):
    host = legacy_rig
    if trained:
        host.mount(make_policy('fast'))
    else:
        monkeypatch.setattr(trained_route, 'source', lambda: None)
    observed, injected, own = [], [], []

    def append(*args, **kwargs):
        result = host.append(*args, **kwargs)
        if args[3] == 'competence_assessed':
            own.append(result.event_id)
        target = dict(competence='competence_assessed', mode='mode_selected', budget='budget_snapshot')[stage]
        if args[3] == target and not injected:
            data = dict(mode='slow', router_kind='cold_rule', risk='medium', novelty='seen',
                        competence_event=own[0] if link == 'own' else 'f' * 64, choice_reason='fallback')
            extra = host.append(*(*args[:3], 'mode_selected'), **dict(kwargs, data=data))
            injected.append(extra.event_id)
            if link == 'absent':
                event = next(e for e in host.stored if e.event_id == extra.event_id)
                event.data.pop('competence_event')
                event.data.pop('w_version')
        return result

    def evaluated(root, **kwargs):
        observed.append(session_frame._REVIEW.get())
        return evaluate(root, **kwargs)

    monkeypatch.setattr(typed_writer, 'append_typed', append)
    monkeypatch.setattr(patch_review, 'review_patch', evaluated)
    with session_frame.use(host.frame):
        if door == 'python':
            with control.reviewing('stop', host.root, 'HEAD', 'Review routing'):
                reply = evaluated(host.root)
        else:
            reply = review_reply.review(host.root, base='HEAD', task='Review routing', requirements=[])
    scope, = observed
    assert len([e for e in host.stored if e.kind == 'mode_selected']) == 2
    assert all('invocation_id' not in e.data for e in host.stored)
    if link == 'own':
        assert scope.mode_result is None and scope.invoked is None
        assert scope.mode == 'slow' and scope.budget.ceilings == SLOW_REVIEW
        assert route(reply) == dict(router='cold_rule', mode='slow', reason='not_recorded')
        assert 'unproven mode acknowledgement was ignored' in str(reply.get('warning_card'))
    else:
        assert scope.mode_result is not None and scope.invoked is not None
        assert scope.mode == 'fast' and scope.budget.ceilings == FAST_REVIEW
        assert route(reply)['mode'] == 'fast' if trained else route(reply) is None
        assert 'unproven mode acknowledgement was ignored' not in str(reply.get('warning_card'))
    assert route(review_reply.compact(reply, 'legacy-window', None)) == route(reply)


@pytest.mark.parametrize('door', ['python', 'mcp'])
@pytest.mark.parametrize('host_kind', ['job', 'asyncio'])
def test_new_invocation_in_inherited_host_restores_parent(disk, door, host_kind):
    disk.host.mount('fast')
    with session_frame.use(disk.frame), disk.frame.entry('tool_review_patch', 'd' * 64, 'e' * 64):
        with control.reviewing('stop', disk.host.root, 'HEAD', 'Review routing') as parent:
            disk.host.mount('slow')
            if host_kind == 'job':
                jobs = Jobs()
                try:
                    started = jobs.start(lambda: invoke(disk, door))
                    result = jobs._jobs[started['job_id']].result(timeout=20).read()
                    assert result['status'] == 'completed', result
                finally:
                    jobs.close()
            else:
                async def child():
                    await asyncio.sleep(0)
                    return invoke(disk, door)

                async def run():
                    return await asyncio.create_task(child())

                asyncio.run(run())
            scope = disk.host.observations[-1]
            assert scope is not parent and scope.mode == 'slow' and scope.invoked is not None
            assert scope.boundary.invocation_id != parent.boundary.invocation_id
            assert session_frame._REVIEW.get() is parent and parent._depth == 1
            assert parent.mode == 'fast' and parent.budget.ceilings == FAST_REVIEW
            # A true nested review after the child must still reuse the parent.
            invoke(disk, door, entry=False)
            assert disk.host.observations[-1] is parent
    assert session_frame._REVIEW.get() is None
    assert session_frame._INVOCATION.get() is None
    assert len([e for e in disk.events() if e.kind == 'review_invoked']) == 2


@pytest.mark.parametrize('door', ['python', 'mcp'])
@pytest.mark.parametrize('trained', [False, True], ids=['cold', 'trained'])
@pytest.mark.parametrize('link', ['copied-past-competence', 'absent'])
def test_legacy_wrong_acknowledged_competence_cannot_link(legacy_rig, monkeypatch, door, trained, link):
    host = legacy_rig
    observed = []
    if trained:
        host.mount(make_policy('fast'))
    else:
        monkeypatch.setattr(trained_route, 'source', lambda: None)

    def evaluated(root, **kwargs):
        observed.append(session_frame._REVIEW.get())
        return evaluate(root, **kwargs)

    monkeypatch.setattr(patch_review, 'review_patch', evaluated)

    def review():
        with session_frame.use(host.frame):
            if door == 'python':
                with control.reviewing('stop', host.root, 'HEAD', 'Review routing'):
                    return evaluated(host.root)
            return review_reply.review(host.root, base='HEAD', task='Review routing', requirements=[])

    review()
    past = observed[-1].competence.event_id
    assert observed[-1].invoked is not None

    def append(*args, **kwargs):
        if args[3] == 'mode_selected':
            # A fresh receipt acknowledges a stored event with the wrong link.
            kwargs = dict(kwargs, data=dict(kwargs['data'], competence_event=past))
        result = host.append(*args, **kwargs)
        if args[3] == 'mode_selected' and link == 'absent':
            event = next(e for e in host.stored if e.event_id == result.event_id)
            event.data.pop('competence_event')
            event.data.pop('w_version')
        return result

    monkeypatch.setattr(typed_writer, 'append_typed', append)
    reply = review()
    scope = observed[-1]
    assert scope.competence.event_id != past
    assert scope.mode_result is None and scope.invoked is None
    assert scope.mode == 'slow' and scope.budget.ceilings == SLOW_REVIEW
    assert route(reply) == dict(router='cold_rule', mode='slow', reason='not_recorded')
    assert 'unproven mode acknowledgement was ignored' in str(reply.get('warning_card'))


@pytest.mark.parametrize('door', ['python', 'mcp'])
@pytest.mark.parametrize('entry', [False, True], ids=['entryless', 'entry'])
def test_past_window_mode_is_not_a_fresh_conflict(disk, monkeypatch, door, entry):
    disk.host.mount('fast')
    with session_frame.use(disk.frame), (
        disk.frame.entry('tool_review_patch', 'd' * 64, 'e' * 64) if entry else nullcontext()
    ):
        first = invoke(disk, door, entry=False)
        old_scope = disk.host.observations[-1]
        baseline = {e.event_id for e in disk.events()}
        disk.host.mount('slow')
        second = invoke(disk, door, entry=False)
        new_scope = disk.host.observations[-1]
        assert new_scope is not old_scope
        assert old_scope.mode_result.event_id in baseline
        assert new_scope.mode_result.event_id not in baseline
        assert old_scope.invoked and new_scope.invoked
        assert route(first)['mode'] == 'fast' and route(second)['mode'] == 'slow'
        assert new_scope.budget.ceilings == SLOW_REVIEW
    with pytest.raises(ValueError, match='only once'):
        new_scope.__enter__()
