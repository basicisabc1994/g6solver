"""Completion step 2: approve failures stay inside the MCP wire envelope."""
import asyncio
import os
from types import SimpleNamespace

import pytest

from g6.core.ledger import LedgerError, canonical
from g6.core.reliability_envelope import ReliabilityEnvelope
from g6.invariants import check_envelope
from g6.metaharness import surface as surface_module
from g6.metaharness.surface import Surface, wire_tool
from tests.metaharness import _rig as rig
from tests._review_wimprover2.test_malformed import request, server_for


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_MCP_SENSITIVE", "metaharness")
    monkeypatch.setenv("G6_DISABLE_LLM", "1")
    monkeypatch.setenv("FASTMCP_CHECK_FOR_UPDATES", "off")
    monkeypatch.setenv("FASTMCP_ENV_FILE", os.devnull)
    monkeypatch.delenv("G6_METAHARNESS", raising=False)


@pytest.fixture
def pending(tmp_path, monkeypatch):
    workflow, _ = rig.build(7)
    surface = Surface({"arith": {"workflow": workflow, "workspace": tmp_path / "runs", "clock": rig.Clock()}},
                      workflow_root=tmp_path / "workflows")
    mh = surface.harness("arith")
    assert mh.confirm("Fixture person")["code"] == "G6_E_META_CONFIRMED"
    proposal = mh.candidate({"routing": {"answer": "local"},
                             "prompt": "CAREFUL: add the two numbers digit by digit."}, proposer="fixture")["proposal"]
    report = mh.evaluate(proposal)["report"]
    decision = mh.decide(report, proposal)["decision"]
    assert decision.verdict == "recommend"
    assert mh.ledger.get("decision", decision.digest())["candidate_digest"] == proposal.candidate_digest
    assert surface.approval_check("arith", decision.digest(), session="fixture")[0] is None
    from g6.mcp import consent

    async def accepted(ctx, question):
        return consent.Consent("accepted", "Fixture person")

    monkeypatch.setattr(consent, "request_consent", accepted)
    return surface, mh, decision.digest()


def refused(reply):
    assert check_envelope(reply) == []
    assert set(ReliabilityEnvelope.model_fields) <= reply.keys()
    assert reply["completion_state"] == "blocked-escalated"
    assert reply["code"] == reply["warning_card"]["code"] == "G6_E_META_WORKFLOW_INVALID"
    assert reply["request_id"] and reply["run_id"]
    assert reply["next_action"]
    assert reply["evidence"] == []
    assert "PRIVATE_EXCEPTION_DETAIL" not in canonical(reply)


def test_ledger_error_on_approve_returns_envelope_over_mcp(pending, monkeypatch):
    surface, mh, decision = pending
    append = mh.ledger.append

    def mismatched_candidate(kind, ident, body):
        if kind == "client_consent":
            # Exercise the real store validator at the consent append, not a fake LedgerError.
            body = {**body, "candidate_digest": "different-candidate"}
        return append(kind, ident, body)

    monkeypatch.setattr(mh.ledger, "append", mismatched_candidate)
    refused(request(surface, "metaharness_approve", {"workflow": "arith", "decision_digest": decision}))
    assert mh.ledger.rows("client_consent") == []
    assert len(mh.store.versions()) == 1


def test_arbitrary_exception_in_approve_consent_returns_envelope_over_mcp(pending, monkeypatch):
    surface, mh, decision = pending
    append = mh.ledger.append

    def failed_consent(kind, ident, body):
        if kind == "client_consent":
            raise Exception("PRIVATE_EXCEPTION_DETAIL")
        return append(kind, ident, body)

    monkeypatch.setattr(mh.ledger, "append", failed_consent)
    refused(request(surface, "metaharness_approve", {"workflow": "arith", "decision_digest": decision}))
    assert mh.ledger.rows("client_consent") == []
    assert len(mh.store.versions()) == 1


def registered_handlers(surface, monkeypatch):
    handlers = {}

    def observe(handler):
        guarded = wire_tool(handler)
        handlers[handler.__name__] = guarded
        return guarded

    monkeypatch.setattr(surface_module, "wire_tool", observe)
    server_for(surface)
    return handlers


@pytest.mark.parametrize("death", [KeyboardInterrupt, SystemExit, asyncio.CancelledError])
def test_base_exception_at_approve_consent_propagates(pending, monkeypatch, death):
    surface, mh, decision = pending
    append = mh.ledger.append

    def interrupted_consent(kind, ident, body):
        if kind == "client_consent":
            raise death("PRIVATE_EXCEPTION_DETAIL")
        return append(kind, ident, body)

    monkeypatch.setattr(mh.ledger, "append", interrupted_consent)
    handler = registered_handlers(surface, monkeypatch)["metaharness_approve"]

    async def invoke():
        # Catch within the task: KeyboardInterrupt must not terminate the test runner's event loop.
        with pytest.raises(death, match="PRIVATE_EXCEPTION_DETAIL"):
            await handler("arith", decision, SimpleNamespace(session_id="fixture"))

    asyncio.run(invoke())
    assert mh.ledger.rows("client_consent") == []
    assert len(mh.store.versions()) == 1


def test_registered_inventory_exercises_approve_consent_exception(pending, monkeypatch):
    # New coverage for repair2's inventory; the existing inventory test remains unchanged.
    surface, _, decision = pending
    handlers = registered_handlers(surface, monkeypatch)
    assert "metaharness_approve" in handlers
    from g6.mcp import consent

    async def unavailable(ctx, question):
        raise LedgerError("PRIVATE_EXCEPTION_DETAIL")

    monkeypatch.setattr(consent, "request_consent", unavailable)
    refused(request(surface, "metaharness_approve", {"workflow": "arith", "decision_digest": decision}))


@pytest.mark.parametrize("asynchronous", [False, True], ids=["sync", "async"])
@pytest.mark.parametrize("error", [LedgerError, Exception])
def test_wire_handler_exception_is_measured(asynchronous, error, monkeypatch):
    measured = []
    boundary = surface_module.wire_boundary

    def observe(value):
        if isinstance(value, dict) and value.get("completion_state") == "blocked-escalated":
            measured.append(value)
        return boundary(value)

    monkeypatch.setattr(surface_module, "wire_boundary", observe)

    def handler(value):
        raise error("PRIVATE_EXCEPTION_DETAIL")

    if asynchronous:
        async def async_handler(value):
            return handler(value)
        reply = asyncio.run(wire_tool(async_handler)("small"))
    else:
        reply = wire_tool(handler)("small")
    refused(reply)
    assert measured == [reply]
