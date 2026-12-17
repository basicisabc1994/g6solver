# SPDX-License-Identifier: Apache-2.0
"""Host execution signals escape optional routing and admission fallbacks."""
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from g6.core import storage
from g6.core.component_process import ContainmentFailure, ExecutionInterrupted
from g6.harness import control, session_frame, trained_route as route


SEAMS = ["admission", "initial_clock", "fallback_clock", "policy_read", "decode", "validation",
         "record_ids", "recorded", "cold_events", "cold_recorded", "source", "policy_write",
         "mode_write", "cold_write", "reply"]


@pytest.mark.parametrize("error_type", [ExecutionInterrupted, ContainmentFailure, RuntimeError])
@pytest.mark.parametrize("seam", SEAMS)
def test_execution_signals_escape_route_fallbacks(monkeypatch, seam, error_type):
    error = error_type("synthetic host signal or ordinary advisory failure")

    def fail(*args, **kwargs):
        raise error

    boundary = SimpleNamespace(record=SimpleNamespace(events=lambda **kw: ()), task="task", run="run",
                               session_id="session", phase="review", invocation_id="invocation", write=fail)
    result = SimpleNamespace(status="written", event_id="a" * 64, seq=1)
    expected = None
    route_token = route._ROUTE.set(None)
    try:
        if seam == "admission":
            monkeypatch.setattr(control, "admission", fail)
            def invoke():
                return control._admission_record(boundary, "mode_policy", "b" * 64, "codex")
            expected = (None, None)
        elif seam == "initial_clock":
            def invoke():
                return route.read("policy.json", clock=fail)
            expected = (None, None, "unreadable")
        elif seam == "fallback_clock":
            monkeypatch.setattr(route, "Path", Mock(side_effect=OSError("synthetic bad path")))
            # The first clock establishes the window; the fallback's clock raises.
            def window_clock():
                if not window_clock.started:
                    window_clock.started = True
                    return 0
                return fail()

            window_clock.started = False
            def invoke():
                return route.read("policy.json", clock=window_clock)
            expected = (None, None, "unreadable")
        elif seam in {"policy_read", "decode"}:
            if seam == "policy_read":
                monkeypatch.setattr(storage, "contained", fail)
            else:
                target = Mock()
                target.absolute.return_value = target
                target.anchor = "synthetic"
                target.exists.return_value = True
                target.open.return_value = nullcontext(SimpleNamespace(read=lambda size: b"{}"))
                monkeypatch.setattr(route, "Path", lambda path: target)
                monkeypatch.setattr(storage, "contained", lambda *a, **kw: target)
                monkeypatch.setattr(storage, "plain_file", lambda path: None)
                monkeypatch.setattr(route, "json_value", fail)
            def invoke():
                return route.read("policy.json", clock=lambda: 0)
            expected = (route.sha256(b"{}") if seam == "decode" else None, None, "unreadable")
        elif seam == "validation":
            policy = dict(version=route.VERSION, objective=route.OBJECTIVE, family="codex", schema_sha256="a" * 64,
                          candidate_sha256="b" * 64, dataset_sha256="c" * 64, policy_version=1, trials=1, cells=[])
            monkeypatch.setattr(route, "accepts", fail)
            def invoke():
                return route.valid(policy)
            expected = False
        elif seam in {"record_ids", "recorded", "cold_events", "cold_recorded"}:
            boundary.record.events = fail
            if seam == "record_ids":
                def invoke():
                    return route._record_ids(boundary)
            elif seam == "recorded":
                def invoke():
                    return route._recorded(boundary, result, "mode_selected", {}, frozenset())
            elif seam == "cold_events":
                def invoke():
                    return route._cold_events(boundary)
            else:
                # The audit reader is a separate boundary from acknowledgement validation.
                monkeypatch.setattr(route, "_cold_events", fail)
                def invoke():
                    return route._cold_recorded(boundary, result, {}, ())
        elif seam == "source":
            monkeypatch.setattr(route, "source", fail)
            def invoke():
                return route.select(boundary, ("cell", "schema"), "low", {}, competence_event="event")
        elif seam in {"policy_write", "mode_write", "cold_write"}:
            monkeypatch.setattr(route, "_record_ids", lambda boundary: frozenset())
            monkeypatch.setattr(route, "_cold_events", lambda boundary: ())
            monkeypatch.setattr(route, "_cold_recorded", lambda *a: None)
            monkeypatch.setattr(control.control_data, "novelty", lambda known: "seen")
            monkeypatch.setattr(control.control_data, "cold_mode", lambda *a: ("slow", "fallback"))
            monkeypatch.setattr(control.control_data, "write_mode", lambda *a, **kw: None)
            if seam == "cold_write":
                def invoke():
                    return route.cold_select(boundary, "low", {}, competence_event="event",
                                                                  reason="not_recorded", unavailable=True)
            else:
                monkeypatch.setattr(route, "source", lambda: "policy.json")
                from g6.harness import precoding
                monkeypatch.setattr(precoding, "switched_off", lambda name: False)
                monkeypatch.setattr(route, "read", lambda path: ("a" * 64, {
                    "dataset_sha256": "b" * 64, "policy_version": 1, "trials": 1}, "read"))
                monkeypatch.setattr(route, "_judge", lambda *a: ({"mode": "fast"}, "measured_cost"))
                monkeypatch.setattr(route, "_recorded", lambda boundary, result, *a: object() if result else None)
                if seam == "mode_write":
                    boundary.write = lambda kind, data: result if kind == "routing_policy" else fail()
                def invoke():
                    return route.select(boundary, ("cell", "schema"), "low", {}, competence_event="event")
            expected = ("slow", None)
        else:
            monkeypatch.setattr(session_frame, "_REVIEW", SimpleNamespace(get=fail))
            invoke = route.reply_fields
            expected = {}

        if error_type is RuntimeError:
            assert invoke() == expected
        else:
            with pytest.raises(error_type) as caught:
                invoke()
            assert caught.value is error
    finally:
        route._ROUTE.reset(route_token)
