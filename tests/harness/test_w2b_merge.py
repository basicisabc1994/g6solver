# SPDX-License-Identifier: Apache-2.0
"""The Stop recovery adapter preserves the completion and host-stop contracts."""
from contextlib import nullcontext

import pytest

from g6.core.component_process import ContainmentFailure, ExecutionInterrupted
from g6.harness import completion_loop as loop, control
from g6.workspace._envelope import BUSY, INPUT_INVALID, WorkspaceRefused


@pytest.fixture
def recovery_adapter(monkeypatch):
    monkeypatch.setattr(loop, 'settle', lambda: None)
    monkeypatch.setattr(loop, '_held', lambda session: nullcontext())
    monkeypatch.setattr(control, 'gate', lambda session: '')
    monkeypatch.setattr(loop, '_advance', lambda *args: loop.Step(loop.STOP, 'review'))
    monkeypatch.setattr(control, 'stop_or_ask', lambda session, step: step)


@pytest.mark.parametrize('site', ['settle', '_held', 'gate', '_advance', 'stop_or_ask'])
@pytest.mark.parametrize('signal', [ExecutionInterrupted('stop'), ContainmentFailure('cleanup'),
                                   KeyboardInterrupt(), SystemExit(7)])
def test_host_stops_propagate_unchanged(tmp_path, monkeypatch, recovery_adapter, site, signal):
    def fail(*args, **kwargs):
        raise signal

    owner = control if site in ('gate', 'stop_or_ask') else loop
    monkeypatch.setattr(owner, site, fail)
    with pytest.raises(type(signal)) as caught:
        loop.advance(tmp_path, 'task', 'HEAD', tmp_path)
    assert caught.value is signal
    assert not (tmp_path / control.STATE).exists()


def test_completion_reply_keeps_its_existing_schema():
    step = loop.Step(loop.STOP, 'review', gate='retry recovery', completion_digest='a' * 64)
    assert loop._reply_fields(step) == dict(action=loop.STOP, text='review', code='', note='', ending='')
    assert step.gate == 'retry recovery'


def test_reason_only_workspace_refusal_uses_real_busy_code():
    refused = loop.WorkspaceRefused('busy')
    assert refused.code == BUSY
    assert refused.reason == 'busy'


def test_native_nonbusy_workspace_refusal_propagates(tmp_path, monkeypatch, recovery_adapter):
    refused = WorkspaceRefused(INPUT_INVALID, 'invalid workspace')

    def fail():
        raise refused

    monkeypatch.setattr(loop, 'settle', fail)
    with pytest.raises(WorkspaceRefused) as caught:
        loop.advance(tmp_path, 'task', 'HEAD', tmp_path)
    assert caught.value is refused
