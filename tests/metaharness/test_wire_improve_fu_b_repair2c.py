"""Repair 2 completion: measure reply additions before converting the full envelope."""
import os

import pytest

from g6.core.agent_guidance import GUIDANCE_FIELDS
from g6.core.ledger import canonical
from g6.core.reliability_envelope import ReliabilityEnvelope
from g6.invariants import check_envelope
from g6.metaharness import surface as surface_module
from g6.metaharness.api import _envelope
from g6.metaharness.surface import Surface
from tests.metaharness import _rig as rig
from tests._review_wimprover2.test_malformed import request


CAP = 1_048_576
MARKER = "WITHHELD_REPAIR2C_"
HUGE = MARKER * 70_000


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_MCP_SENSITIVE", "metaharness")
    monkeypatch.setenv("G6_DISABLE_LLM", "1")
    monkeypatch.setenv("FASTMCP_CHECK_FOR_UPDATES", "off")
    monkeypatch.setenv("FASTMCP_ENV_FILE", os.devnull)
    monkeypatch.delenv("G6_METAHARNESS", raising=False)


def surface_for(tmp_path):
    workflow, _ = rig.build(7)
    surface = Surface({"arith": {"workflow": workflow, "workspace": tmp_path / "runs"}},
                      workflow_root=tmp_path / "workflows")
    assert surface.harness("arith").confirm("Fixture person")["code"] == "G6_E_META_CONFIRMED"
    return surface


def bounded(reply):
    assert check_envelope(reply) == []
    assert reply["completion_state"] == "blocked-escalated"
    assert reply["code"] == reply["warning_card"]["code"] == "G6_E_META_WORKFLOW_INVALID"
    assert reply["measured_bytes"] > reply["cap_bytes"] == CAP
    assert MARKER not in canonical(reply)
    assert len(canonical(reply).encode("utf-8")) < CAP
    assert reply["evidence"] == []
    assert set(reply) <= set(GUIDANCE_FIELDS) | set(ReliabilityEnvelope.model_fields) | {
        "code", "message", "next_action", "measured_bytes", "cap_bytes"}


@pytest.mark.parametrize("field", ["strategy_choice", "method_diagnosis", "consent"])
@pytest.mark.parametrize("oversized", [False, True], ids=["success", "over-cap"])
def test_added_reply_field_is_inside_first_outbound_measure(tmp_path, monkeypatch, field, oversized):
    # The final MCP guard already catches oversized additions. The first outbound
    # measure must include them too, before as_json can replace the base reply.
    surface = surface_for(tmp_path)
    mh = surface.harness("arith")
    payload = HUGE if oversized else "synthetic reply detail"
    arguments = {"workflow": "arith"}
    if field == "strategy_choice":
        tool, code = "metaharness_propose", "G6_E_META_PROPOSED"

        class FixtureStrategy:
            name = "fixture"

            def propose(self, view, runner):
                return []

        surface._config["arith"]["strategies"] = [FixtureStrategy()]
        monkeypatch.setattr(surface_module.level2, "credit",
                            lambda harness: {"fixture": {"proposed": 0, "approved": payload}})
        monkeypatch.setattr(mh, "propose", lambda chosen: _envelope("qualified-draft", code, "proposed"))
    elif field == "method_diagnosis":
        tool, code = "metaharness_diagnose", "G6_E_META_DIAGNOSE"
        monkeypatch.setattr(mh, "diagnose", lambda: _envelope("qualified-draft", code, "diagnosed"))
        monkeypatch.setattr(surface_module, "method_diagnosis", lambda runs: {"detail": payload})
    else:
        tool, code = "metaharness_approve", "G6_E_META_ACTIVATED"
        # LEAD NOTE 2026-12-10 (wimp-fu-b completion step 2): real recorded decision, not stubs.
        monkeypatch.setattr(mh, "_clock", rig.Clock())
        proposal = mh.candidate({"routing": {"answer": "local"},
                                 "prompt": "CAREFUL: add the two numbers digit by digit."},
                                proposer="fixture")["proposal"]
        report = mh.evaluate(proposal)["report"]
        decision = mh.decide(report, proposal)["decision"]
        assert decision.verdict == "recommend"
        arguments["decision_digest"] = decision.digest()
        monkeypatch.setattr(mh, "activate", lambda *args, **kwargs: _envelope("qualified-draft", code, "activated"))
        from g6.mcp import consent

        async def accepted(ctx, question):
            # Leave room for approve's arguments; adding the full consent envelope crosses the outbound cap.
            return consent.Consent("accepted", payload[:CAP - 512] if oversized else payload)

        monkeypatch.setattr(consent, "request_consent", accepted)

    measured_keys = []
    boundary = surface_module.wire_boundary

    def observe(value):
        if isinstance(value, dict) and value.get("code") == code:
            measured_keys.append(set(value))
        return boundary(value)

    monkeypatch.setattr(surface_module, "wire_boundary", observe)
    reply = request(surface, tool, arguments)
    if oversized:
        bounded(reply)
    else:
        assert check_envelope(reply) == []
        assert reply["code"] == code
        assert payload in canonical(reply[field])
    assert measured_keys, "the outbound reply must be measured"
    assert field in measured_keys[0], "every added field must be in the first measured reply"


def test_strategy_exception_refusal_has_only_envelope_fields(tmp_path):
    class ErrorStrategy:
        name = "error"

        def propose(self, view, runner):
            raise ValueError(HUGE)

    surface = surface_for(tmp_path)
    surface._config["arith"]["strategy"] = ErrorStrategy()
    bounded(request(surface, "metaharness_propose", {"workflow": "arith"}))
