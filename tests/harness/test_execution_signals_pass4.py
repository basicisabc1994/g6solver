"""Optional observations propagate host signals and still close their scopes."""
from contextlib import contextmanager, nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.core.component_process import ContainmentFailure, ExecutionInterrupted
from g6.harness import model_free_probes, session_frame


@pytest.mark.parametrize("error", [ExecutionInterrupted("budget spent"), ContainmentFailure("cleanup unknown")])
def test_an_optional_observation_never_turns_a_host_signal_into_missing(monkeypatch, error):
    def checkpoint():
        raise error
    monkeypatch.setattr(session_frame.component_process, "checkpoint", checkpoint)
    with pytest.raises(type(error)) as got:
        session_frame._observation_allowed()
    assert got.value is error


def test_quote_recording_propagates_a_budget_interruption_even_without_an_operator_stop(monkeypatch):
    error = ExecutionInterrupted("budget spent", stopped=False)
    def checkpoint():
        raise error
    monkeypatch.setattr(session_frame, "current", lambda: object())
    monkeypatch.setattr(model_free_probes.component_process, "checkpoint", checkpoint)
    with pytest.raises(ExecutionInterrupted) as got:
        model_free_probes._record_quotes(None, SimpleNamespace(quotes={"q": [{}]}), "a" * 64)
    assert got.value is error


@pytest.mark.parametrize("error", [ExecutionInterrupted("stop", stopped=True), ContainmentFailure("cleanup unknown")])
def test_observing_entry_closes_its_scope_and_rethrows_the_same_signal(monkeypatch, error):
    closed = []
    @contextmanager
    def entry(*args):
        try:
            yield "state"
        finally:
            closed.append(True)
    monkeypatch.setattr(session_frame, "_observation_allowed", lambda: True)
    with pytest.raises(type(error)) as got:
        with session_frame.observing_entry(SimpleNamespace(entry=entry), "tool", "o", "a") as state:
            assert state == "state"
            raise error
    assert got.value is error and closed == [True]


def test_successful_observing_entry_does_not_forward_an_enclosing_handled_exception(monkeypatch):
    closed = []
    scope = SimpleNamespace(__enter__=lambda: "state", __exit__=lambda *exc: closed.append(exc))
    monkeypatch.setattr(session_frame, "_observation_allowed", lambda: True)
    try:
        raise ValueError("already handled")
    except ValueError:
        with session_frame.observing_entry(SimpleNamespace(entry=lambda *args: scope), "tool", "o", "a"):
            pass
    assert closed == [(None, None, None)]


@pytest.mark.parametrize("stage", ["lock", "read"])
@pytest.mark.parametrize("error", [ExecutionInterrupted("budget spent"), ContainmentFailure("cleanup unknown"),
                                 OSError("session unavailable"),
                                 session_frame.typed_writer.RecordUnreadable("session unavailable")])
def test_bound_session_skips_unreadable_state_but_propagates_host_signals(monkeypatch, stage, error):
    task, session = "a" * 64, "d" * 64
    event = SimpleNamespace(kind="state_bound", data={"w_version": 1, "session_id": session})
    held = SimpleNamespace(events=lambda **kwargs: [event])
    monkeypatch.setattr(session_frame.policy, "enabled", lambda: (True, ""))
    monkeypatch.setattr(session_frame.adapters, "identities", lambda *args: ("b" * 64, task))
    monkeypatch.setattr(session_frame.record, "ProjectRecord", lambda *args: held)
    monkeypatch.setattr(session_frame.typed_writer, "session_path", lambda *args: Path("synthetic") / "state")
    monkeypatch.setattr(session_frame.typed_writer, "held", lambda *args: nullcontext())

    def unavailable(*args):
        raise error

    monkeypatch.setattr(session_frame.typed_writer, "_locked",
                        unavailable if stage == "lock" else lambda *args: nullcontext())
    monkeypatch.setattr(session_frame.typed_writer, "load_session", unavailable)
    if isinstance(error, session_frame.LETS_THROUGH):
        with pytest.raises(type(error)) as got:
            session_frame.bound("synthetic", "task")
        assert got.value is error
    else:
        assert session_frame.bound("synthetic", "task") is None
