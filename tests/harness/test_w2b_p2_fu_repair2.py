# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""MCP regressions for exception deadlines and the final mode's stored identity.

Evaluation and persistence use the existing memory rig; policy/calibration reads,
MCP scopes, record validation, allowances and reply compaction are production code.
These checks establish consumer behavior, not on-disk durability.
"""
from dataclasses import asdict, replace
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.harness import control, control_data, trained_route
from g6.harness.shared_budget import FAST_REVIEW, SLOW_REVIEW
from g6.harness.workflow import typed_writer
from tests.harness.test_w2b_p2_fu_repair1 import mounted, rig  # noqa: F401


def allowance_bytes(ceilings):
    return json.dumps(asdict(ceilings), sort_keys=True, separators=(",", ":")).encode("utf-8")


@pytest.mark.parametrize("bound", [False, True], ids=["mcp", "bound_mcp"])
@pytest.mark.parametrize("stage", ["read", "missing_read", "decode", "validation"])
@pytest.mark.parametrize("end,reason", [(10.5, "unreadable"), (11., "deadline"),
                                        (12., "deadline"), (9., "deadline")],
                         ids=["before", "exact", "late", "backward"])
def test_exception_deadline_precedes_unreadable(rig, monkeypatch, bound, stage, end, reason):
    ticks, wall = [10.], [1000.]
    read = trained_route.read
    monkeypatch.setattr(trained_route, "read", lambda path: read(path, clock=lambda: ticks[0]))
    monkeypatch.setattr(trained_route.time, "time", lambda: wall[0])

    def fail(*args, **kwargs):
        ticks[0], wall[0] = end, -1000.
        if stage == "missing_read":
            raise FileNotFoundError("policy disappeared during the read")
        if stage == "decode":
            # Exercise the actual strict JSON decoder's exception.
            return decode(b'{"version":', **kwargs)
        raise TimeoutError("scripted operation failed")

    if stage in ("read", "missing_read"):
        original_open = Path.open

        class Stream:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            read = staticmethod(fail)

        monkeypatch.setattr(Path, "open", lambda self, *args, **kwargs:
                            Stream() if self == rig.host.path and args == ("rb",)
                            else original_open(self, *args, **kwargs))
    elif stage == "decode":
        decode = trained_route.json_value
        monkeypatch.setattr(trained_route, "json_value", fail)
    else:
        monkeypatch.setattr(trained_route, "valid", fail)

    assert rig.invoke(bound) == dict(router="cold_rule", mode="fast", reason=reason)
    assert not [e for e in rig.host.stored if e.kind in ("signal_calibration", "routing_policy")]


def configure(rig, monkeypatch, risk, mode):
    inputs = dict(language="python", ast_kind="function", test_loading="unknown", risk=risk, oracle_mask=0)
    cell = control_data.feature_cell(**inputs)
    monkeypatch.setattr(control, "cell_inputs", lambda *args: dict(inputs))
    registry = dict(version=1, schema_sha256=cell[1], cells=[dict(
        scope_id=cell[0], schema_sha256=cell[1], n=20, correct=18)])
    monkeypatch.setattr(control_data, "read_registry", lambda path=None: registry)
    policy = json.loads(rig.host.path.read_bytes())
    policy["cells"][0]["scope_id"] = cell[0]
    policy["cells"][0]["variants"][0]["mode"] = mode
    raw = json.dumps(policy).encode()
    rig.host.path.write_bytes(raw)
    rig.host.digest = hashlib.sha256(raw).hexdigest()
    rig.mount()


@pytest.mark.parametrize("bound", [False, True], ids=["mcp", "bound_mcp"])
@pytest.mark.parametrize("risk,mode", [("medium", "slow"), ("high", "fast")])
@pytest.mark.parametrize("fault", ["unstored", "empty", "foreign", "identity_free"])
def test_unrecorded_mode_ack_preserves_allowance_bytes(rig, monkeypatch, bound, risk, mode, fault):
    configure(rig, monkeypatch, risk, mode)
    prior = []
    old = None
    if fault == "foreign":
        rig.invoke(bound)
        prior = [e for e in rig.host.stored if e.kind == "mode_selected"]
        previous, = prior
        old = typed_writer.WriteResult("duplicate", event_id=previous.event_id, seq=previous.data["seq"])

    def append(*args, **kwargs):
        if args[3] == "mode_selected":
            return {"unstored": typed_writer.WriteResult("written", event_id="e" * 64, seq=1000),
                    "empty": typed_writer.WriteResult("written"), "foreign": old,
                    "identity_free": SimpleNamespace(status="written")}[fault]
        return rig.append(*args, **kwargs)

    monkeypatch.setattr(typed_writer, "append_typed", append)
    # Review starts slow. An unverified final mode must leave that allowance intact,
    # regardless of the trained choice, risk, or what the cold rule would select.
    before = allowance_bytes(SLOW_REVIEW)
    assert rig.invoke(bound) == dict(router="cold_rule", mode="slow", reason="not_recorded")
    assert allowance_bytes(rig.observed[-1].budget.ceilings) == before
    assert [e for e in rig.host.stored if e.kind == "mode_selected"] == prior
    assert rig.observed[-1].invoked is None


@pytest.mark.parametrize("bound", [False, True], ids=["mcp", "bound_mcp"])
@pytest.mark.parametrize("fault", ["payload", "schema", "invocation", "duplicate", "unreadable"])
def test_final_mode_is_read_back_and_validated(rig, monkeypatch, bound, fault):
    def append(*args, **kwargs):
        result = rig.append(*args, **kwargs)
        if args[3] == "mode_selected":
            event = rig.host.stored[-1]
            if fault == "payload":
                event.data["mode"] = "fast"
            elif fault == "schema":
                event.data["router_kind"] = "invented"
            elif fault == "invocation":
                event.data["invocation_id"] = "9" * 64
            elif fault == "duplicate":
                rig.host.stored.append(SimpleNamespace(**vars(event)))
            else:
                def broken(**kwargs):
                    raise OSError("mode read-back failed")
                monkeypatch.setattr(rig.host.frame.boundary.record, "events", broken)
        return result

    monkeypatch.setattr(typed_writer, "append_typed", append)
    before = allowance_bytes(SLOW_REVIEW)
    assert rig.invoke(bound) == dict(router="cold_rule", mode="slow", reason="not_recorded")
    assert allowance_bytes(rig.observed[-1].budget.ceilings) == before


@pytest.mark.parametrize("bound", [False, True], ids=["mcp", "bound_mcp"])
@pytest.mark.parametrize("mode", ["fast", "slow"])
@pytest.mark.parametrize("status", ["written", "duplicate"])
def test_stored_read_back_mode_ack_trains(rig, monkeypatch, bound, mode, status):
    configure(rig, monkeypatch, "high", mode)

    def append(*args, **kwargs):
        result = rig.append(*args, **kwargs)
        return replace(result, status=status) if args[3] == "mode_selected" else result

    monkeypatch.setattr(typed_writer, "append_typed", append)
    assert rig.invoke(bound) == dict(router="trained", mode=mode, reason="measured_cost",
                                    policy_sha256=rig.host.digest)
    assert allowance_bytes(rig.observed[-1].budget.ceilings) == allowance_bytes(
        FAST_REVIEW if mode == "fast" else SLOW_REVIEW)
    assert rig.observed[-1].invoked is not None
