# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Completion regressions through the existing Python and MCP review doors."""
import importlib
import inspect
import sys
from types import SimpleNamespace

import pytest

from g6.harness import control, patch_review, session_frame, trained_route
from g6.harness.shared_budget import FAST_REVIEW, SLOW_REVIEW
from g6.mcp import review_reply
from tests._review_w2bp2r4.test_adversarial import rig, route  # noqa: F401
from tests.repair_question6 import review_entry_68ca0eb
from tests.repair_question6.test_reply_inventory import frozen


def invoke(rig, door):
    with session_frame.use(rig.frame):
        if door == "python":
            with control.reviewing("stop", rig.root, "HEAD", "Review routing"):
                return rig.evaluate(rig.root)
        return rig.invoke()


@pytest.mark.parametrize("door", ["python", "mcp"])
def test_unavailable_cell_records_fallback(rig, monkeypatch, door):
    monkeypatch.setattr(control, "cell_inputs", lambda *args: None)
    reply = invoke(rig, door)
    selected, = [e for e in rig.stored if e.kind == "mode_selected"]
    assert selected.data["choice_reason"] == "fallback"
    assert selected.data["mode"] == "slow"
    scope = rig.observations[-1]
    assert scope.mode == "slow" and scope.budget.ceilings == SLOW_REVIEW
    assert scope.invoked is not None
    assert route(reply)["mode"] == "slow"


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("kind, expected", [("ordinary", "fast"), ("high", "slow"), ("novel", "slow")])
def test_unattributed_cold_route_has_no_link(rig, monkeypatch, door, kind, expected):
    monkeypatch.setattr(trained_route, "source", lambda: None)
    if kind == "high":
        monkeypatch.setattr(control, "cell_inputs", lambda *args: dict(
            language="python", ast_kind="function", test_loading="unknown", risk="high", oracle_mask=0))
    elif kind == "novel":
        rig.registry["cells"].clear()

    def events(**filters):
        return [SimpleNamespace(kind=e.kind, event_id=e.event_id, data=dict(e.data))
                if e.kind == "mode_selected" else e for e in rig.stored]

    monkeypatch.setattr(rig.frame.boundary.record, "events", events)
    reply = invoke(rig, door)
    scope = rig.observations[-1]
    assert scope.mode == expected
    assert scope.budget.ceilings == (FAST_REVIEW if expected == "fast" else SLOW_REVIEW)
    assert scope.mode_result is None and scope.invoked is None
    assert not [e for e in rig.stored if e.kind == "review_invoked"]
    assert route(reply) == dict(router="cold_rule", mode=expected, reason="not_recorded")
    assert "unproven mode acknowledgement was ignored" in str(reply["warning_card"])
    compact = review_reply.compact(reply, "completion", None)
    assert route(compact) == route(reply)
    assert "unproven mode acknowledgement was ignored" in str(compact["warning_card"])


@pytest.mark.parametrize("door", ["python", "mcp"])
def test_missing_control_data_review_still_opens(rig, monkeypatch, door):
    try:
        with monkeypatch.context() as missing:
            missing.setitem(sys.modules, "g6.harness.control_data", None)
            missing.delattr(sys.modules["g6.harness"], "control_data", raising=False)
            importlib.reload(trained_route)
            reply = invoke(rig, door)
            assert reply["ok"] is True
            assert rig.observations[-1].mode == "slow"
    finally:
        importlib.reload(trained_route)


@pytest.mark.parametrize("door", ["python", "mcp"])
def test_reply_inventory_replays_without_typeerror(rig, monkeypatch, door):
    original = patch_review._reply
    captured = []

    def capture(*args, **kwargs):
        bound = inspect.signature(original).bind(*args, **kwargs)
        bound.apply_defaults()
        captured.append(bound)
        return original(*args, **kwargs)

    monkeypatch.setattr(patch_review, "_reply", capture)
    assert invoke(rig, door)["ok"] is True
    historical = dict(captured[-1].arguments)
    for key in ("neighbourhood", "task", "probe_notes"):
        historical.pop(key, None)
    assert frozen(review_entry_68ca0eb._reply, patch_review)(**historical)["ok"] is True
