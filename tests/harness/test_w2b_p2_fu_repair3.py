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

from g6.harness import session_frame, trained_route
from g6.harness.shared_budget import SLOW_REVIEW
from g6.harness.workflow import policy, typed_writer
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
    assert allowance_bytes(scope.budget.ceilings) == allowance_bytes(SLOW_REVIEW)
    assert scope.mode_result is None and scope.invoked is None
    assert not [e for e in disk.events() if e.event_id not in prior
                and e.kind in ("signal_calibration", "routing_policy", "mode_selected", "review_invoked")]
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
    usage = index.with_name(disk.frame.session_id + policy.SESSION_ACCOUNTING)
    for path in (index, usage):
        json.loads(path.read_bytes())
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
