# SPDX-License-Identifier: Apache-2.0
"""The merged route observers preserve host signals and restore call context."""
from types import SimpleNamespace
import time

import pytest

from g6.core.component_process import ContainmentFailure, ExecutionInterrupted
from g6.harness import control, patch_review, session_frame as sf, trained_route


@pytest.fixture(params=[ExecutionInterrupted, ContainmentFailure])
def signal(request):
    return request.param("synthetic host signal")


def raising(error):
    def fail(*args, **kwargs):
        raise error
    return fail


def test_route_control_signal_escapes_and_restores_context(monkeypatch, signal):
    boundary = SimpleNamespace(invocation_id="a" * 64)
    monkeypatch.setattr(trained_route, "_cold_events", lambda boundary: ())
    monkeypatch.setattr(sf, "_control", raising(signal))
    route, window = object(), object()
    route_token = trained_route._ROUTE.set(route)
    window_token = trained_route._WINDOW.set(window)
    try:
        with pytest.raises(type(signal)) as caught:
            sf.Review(boundary, "stop", "b" * 64)
        assert caught.value is signal
        assert trained_route._ROUTE.get() is route
        assert trained_route._WINDOW.get() is window
    finally:
        trained_route._WINDOW.reset(window_token)
        trained_route._ROUTE.reset(route_token)


@pytest.mark.parametrize("observer", ["history", "meters", "annotation", "freshness"])
def test_route_observer_signal_escapes(monkeypatch, signal, observer):
    boundary = SimpleNamespace(invocation_id="a" * 64)
    review = object.__new__(sf.Review)
    review.boundary = boundary
    if observer == "history":
        monkeypatch.setattr(trained_route, "_cold_events", raising(signal))
        def observe():
            return sf.Review.__new__(sf.Review, boundary)
    elif observer == "meters":
        held = SimpleNamespace(events=raising(signal))
        def observe():
            return sf.effective_review_meters(held, "task", "run")
    elif observer == "annotation":
        boundary.record = SimpleNamespace(project="d" * 64, annotate=raising(signal))
        boundary.task, boundary.run = "e" * 64, "f" * 32
        review.checkpoint_sha256 = "b" * 64
        def observe():
            return review._annotate_meter("c" * 64, "PROVISIONAL")
    else:
        monkeypatch.setattr(trained_route, "_cold_events", raising(signal))
        observe = review._mode_is_current
    with pytest.raises(type(signal)) as caught:
        observe()
    assert caught.value is signal


def test_reply_context_keeps_selection_audit_and_questions(tmp_path, monkeypatch):
    questions = (object(),)
    audit = [{"kind": "selected", "line": "synthetic selection"}]
    seen = []

    def observed(assessment, claim, artifact, **kwargs):
        seen.append(kwargs["question_instances"])
        return {}

    monkeypatch.setattr(control, "review_observed", observed)
    monkeypatch.setattr(trained_route, "reply_fields", lambda: {})
    change = SimpleNamespace(repo=tmp_path, base_commit="a" * 40, files=["app.py"])

    def reply():
        return patch_review._reply(change, [], [], [], [], [], [], {}, {}, [], "b" * 64, "", {},
                                   time.monotonic(), config={"propose": False})

    question_token = patch_review._QUESTION_INSTANCES.set(questions)
    selection_token = patch_review._SELECTION_AUDIT.set(audit)
    try:
        assert reply()["assessment"]["scope"]["selection_audit"] == audit
        assert seen == [questions]
    finally:
        patch_review._SELECTION_AUDIT.reset(selection_token)
        patch_review._QUESTION_INSTANCES.reset(question_token)
    assert "selection_audit" not in reply()["assessment"]["scope"]
    assert seen[-1] == ()
