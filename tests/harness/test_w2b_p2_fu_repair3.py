# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Policy failures preserve state; stop requests escape and finish their entry.

Both doors use real session records, routing, budgets and reply construction.
Only evaluation and the injected failing operation are scripted.
"""
import asyncio
from dataclasses import asdict
import json
from pathlib import Path

import pytest

from g6.harness import control, session_frame, trained_route
from g6.harness.shared_budget import FAST_REVIEW, SLOW_REVIEW
from g6.harness.workflow import typed_writer
from tests._review_w2bp2fu2.test_adversarial import disk  # noqa: F401
from tests._review_w2bp2r4.test_adversarial import rig, route  # noqa: F401


@pytest.fixture(autouse=True)
def storage_home(monkeypatch, tmp_path):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "state"))


def allowance_bytes(ceilings):
    return json.dumps(asdict(ceilings), sort_keys=True, separators=(",", ":")).encode()


def snapshot(disk):
    root = disk.host.root
    chain = disk.held.run_chain(disk.frame.boundary.task, disk.frame.boundary.run).path
    workflow = chain.parents[3]
    outside = {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*")
               if p.is_file() and not p.is_relative_to(workflow)}
    return outside, chain.read_bytes()


def inject(disk, monkeypatch, fault, end):
    ticks = [10.]
    original = trained_route.read
    monkeypatch.setattr(trained_route, "read", lambda path: original(path, clock=lambda: ticks[0]))

    def fail(*args, **kwargs):
        ticks[0] = end
        raise {"oserror": OSError, "memory": MemoryError, "exception": RuntimeError,
               "interrupt": KeyboardInterrupt}[fault]("scripted policy failure")

    if fault == "oversized":
        disk.host.path.write_bytes(b" " * (trained_route.MAX_POLICY_BYTES + 1))
    elif fault == "unreadable":
        original_open = Path.open

        def unreadable(path, *args, **kwargs):
            if path == disk.host.path and args == ("rb",):
                ticks[0] = end
                raise OSError("policy cannot be opened")
            return original_open(path, *args, **kwargs)

        monkeypatch.setattr(Path, "open", unreadable)
    else:
        monkeypatch.setattr(trained_route, "sha256", fail)


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("fault", ["oserror", "memory", "exception", "oversized", "unreadable"])
@pytest.mark.parametrize("end,reason", [(10.5, "unreadable"), (11., "deadline")], ids=["before", "exact"])
def test_policy_failure_is_unrecorded_without_state_changes(disk, monkeypatch, door, fault, end, reason):
    inject(disk, monkeypatch, fault, end)
    # Oversize rejection happens before any injected operation advances the clock.
    if fault == "oversized":
        reason = "unreadable"
    before, _ = snapshot(disk)
    prior = {e.event_id for e in disk.events()}
    reply = disk.invoke(door)
    # R2-F2's four unrestated nodes freeze these read-failure reason codes.
    assert route(reply) == dict(router="cold_rule", mode="fast", reason=reason)
    scope = disk.host.observations[-1]
    assert allowance_bytes(scope.budget.ceilings) == allowance_bytes(FAST_REVIEW)
    added = [e for e in disk.events() if e.event_id not in prior
             and e.kind in ("signal_calibration", "routing_policy", "mode_selected", "review_invoked")]
    # LEAD NOTE 2026-12-10 (w2b-p2-fu step 3): the cold fallback records exactly one mode ack.
    # LEAD NOTE 2026-12-10 (w2b-p2-fu step 4): a policy-hash failure also records exactly one cold mode ack.
    selected, invoked = added
    assert selected.kind == "mode_selected" and invoked.kind == "review_invoked"
    assert selected.data["router_kind"] == "cold_rule"
    assert selected.data["mode"] == "fast" and selected.data["choice_reason"] == "fallback"
    assert "policy_sha256" not in selected.data
    assert scope.mode_result.event_id == selected.event_id == invoked.data["mode_event"]
    assert scope.invoked.event_id == invoked.event_id
    assert snapshot(disk)[0] == before


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("fallback,reason", [
    ("unmounted", None), ("unreadable", "unreadable"), ("oversized", "unreadable"),
    ("hashing", "unreadable"), ("decode", "unreadable"), ("validation", "invalid"),
    ("deadline", "deadline"), ("stale", "stale"), ("unadmitted", "not_admitted"),
    ("unproven_ack", "not_recorded"),
])
def test_fallback_reply_and_allowance_agree(disk, monkeypatch, door, fallback, reason):
    if fallback == "unmounted":
        monkeypatch.setattr(trained_route, "source", lambda: None)
    elif fallback in ("unreadable", "oversized", "hashing", "deadline"):
        fault = "memory" if fallback in ("hashing", "deadline") else fallback
        inject(disk, monkeypatch, fault, 11. if fallback == "deadline" else 10.5)
    elif fallback in ("decode", "validation"):
        disk.host.path.write_bytes(b"{" if fallback == "decode" else b"{}")
    elif fallback == "stale":
        disk.host.policy["schema_sha256"] = "9" * 64
        disk.host.mount()
    elif fallback == "unadmitted":
        monkeypatch.setattr(control, "admission", lambda signal: None)
    else:
        disk.host.mount("fast")
        append = typed_writer.append_typed

        def unproven(*args, **kwargs):
            if args[3] == "mode_selected":
                return typed_writer.WriteResult("written")
            return append(*args, **kwargs)

        monkeypatch.setattr(typed_writer, "append_typed", unproven)
    before, _ = snapshot(disk)
    prior = {e.event_id for e in disk.events()}
    reply = disk.invoke(door)
    scope = disk.host.observations[-1]
    expected_mode = "slow" if fallback == "unproven_ack" else "fast"
    applied = FAST_REVIEW if expected_mode == "fast" else SLOW_REVIEW
    added = [e for e in disk.events() if e.event_id not in prior]
    if fallback == "unmounted":
        # The documented unmounted reply omits mode_route; its recorded cold mode
        # and the scope must still agree with the applied allowance.
        assert route(reply) is None
        selected, = [e for e in added if e.kind == "mode_selected"]
        assert selected.data["router_kind"] == "cold_rule"
        reported_mode = selected.data["mode"]
    else:
        assert route(reply) == dict(router="cold_rule", mode=expected_mode, reason=reason)
        reported_mode = route(reply)["mode"]
    assert reported_mode == scope.mode == expected_mode
    assert allowance_bytes(scope.budget.ceilings) == allowance_bytes(applied)
    assert not [e for e in added if e.kind == "mode_selected" and e.data["router_kind"] == "trained"]
    assert snapshot(disk)[0] == before


@pytest.mark.parametrize("door", ["python", "mcp"])
def test_digest_interrupt_reraises_without_partial_state(disk, monkeypatch, door):
    before, chain_before = snapshot(disk)
    prior = {e.event_id for e in disk.events()}
    inject(disk, monkeypatch, "interrupt", 11.)
    with pytest.raises(KeyboardInterrupt):
        disk.invoke(door)
    added = [e for e in disk.events() if e.event_id not in prior]
    assert not [e for e in added if e.kind in ("signal_calibration", "routing_policy", "mode_selected")]
    assert not disk.host.observations
    assert trained_route._ROUTE.get() is None
    assert session_frame._INVOCATION.get() is None and session_frame._REVIEW.get() is None
    started = {e.event_id for e in added if e.kind == "entry_started"}
    assert started and started == {e.data["start_event"] for e in added if e.kind == "entry_finished"}
    outside, chain_after = snapshot(disk)
    assert outside == before
    assert chain_after.startswith(chain_before) and chain_after.endswith(b"\n")
    for line in chain_after.splitlines():
        json.loads(line)
    index = typed_writer.session_path(disk.held, disk.frame.session_id)
    document = json.loads(index.read_bytes())
    assert document["schema"] == "workflow_session_state_v1"
    assert document["version"] == 1
    assert document["index"]["session_id"] == disk.frame.session_id
    assert document["accounting"]["session_id"] == disk.frame.session_id
    assert document["index"]["next_seq"] == document["accounting"]["event_count"]
    assert not list(index.parent.glob("*.part"))


@pytest.mark.parametrize("stop", [asyncio.CancelledError, KeyboardInterrupt, SystemExit, GeneratorExit])
def test_entry_stop_is_cancelled_with_stable_reason(disk, stop):
    with session_frame.use(disk.frame), pytest.raises(stop):
        with disk.frame.entry("tool_review_patch", "d" * 64, "e" * 64):
            raise stop("requested stop")
    finished, = [e for e in disk.events() if e.kind == "entry_finished"]
    assert finished.data["status"] == "cancelled"
    assert finished.data["code"] == "stopped"
    assert session_frame._INVOCATION.get() is None
    assert not disk.frame._entries
