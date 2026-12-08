# SPDX-License-Identifier: Apache-2.0
"""The single-use gate-token ops of the action_gating block (0.5.0, owner 2026-12-09): thin adapters over
``native_ops.issue_gate_token`` and ``native_ops.execute_backend_op``.

``issue_gate_token`` gates a backend action and records a single-use token, valid for ten minutes, in the durable
ledger under ``$G6_HOME``. ``consume_gate_token`` checks that token against the same action, the durable policy
record and the caller's two declarations, and consumes it exactly once. Nothing is executed: the executor is
simulated, and the caller's ``global_safety_approved`` and ``audit_available`` are their own statements, never an
authenticated approval. Both ops write to the ledger, so both are sensitive: they run from Python, or over MCP only
when the person running the server allows them.
"""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from g6.action_gating import native_ops
from g6.core.reliability_envelope import envelope_fields, warning_card
from g6.core.result import Result

TOKEN_OPS: dict[str, str] = {
    "issue_gate_token": "issue_gate_token(token={backend_id, op_name, args}): gate the action and record a "
                        "single-use, ten-minute gate token in the durable ledger; nothing is executed; sensitive",
    "consume_gate_token": "consume_gate_token(token={backend_id, op_name, args, gate_token, global_safety_approved, "
                          "audit_available}): check the token against the same action and consume it once, for a "
                          "simulated executor; nothing is executed; sensitive",
}
_TOKEN_REQUIRED = "G6_E_ACTION_GATING_ACTION_REQUIRED"
_ISSUED = "G6_E_GATE_OK"
_DENIED = "G6_E_DURABLE_POLICY_DENIED"


class GateTokenInput(BaseModel):
    """The backend action a token is for (``op_name`` on ``backend_id`` with ``args``), and, to consume it, the
    token and the caller's own two declarations."""

    model_config = ConfigDict(extra="forbid")

    backend_id: str = Field("local", min_length=1, max_length=100)
    op_name: str = Field(min_length=1, max_length=100)
    args: dict[str, Any] = Field(default_factory=dict, max_length=100)
    gate_token: str = Field("", max_length=200)
    global_safety_approved: bool = False
    audit_available: bool = False


def _carded(out: dict[str, Any], code: str, message: str, action: str) -> dict[str, Any]:
    """``out`` with the library envelope's card and fields, keeping its own state and evidence."""
    state = out.get("completion_state") or "blocked-escalated"
    fields = envelope_fields(reliability_label=state, warning_card=warning_card(code, message, action),
                             evidence=list(out.get("evidence") or []), request_id=str(out.get("request_id") or ""),
                             run_id=str(out.get("run_id") or ""), degradation_reason=message)
    return {**out, **fields}


def _issue(token: GateTokenInput) -> dict[str, Any]:
    reserved = native_ops._reserved_in(token.args)
    if reserved:
        out = native_ops._envelope("blocked-escalated", error_code="G6_E_RESERVED_ARGUMENT",
                                   message=f"Arguments may not set the operation identity: {', '.join(reserved)}.")
        return _carded(out, out["error"]["code"], out["error"]["message"], "Remove those arguments and ask again.")
    gate = native_ops.issue_gate_token(native_ops._backend_action(token.backend_id, token.op_name, dict(token.args)))
    durable = native_ops._get_store().load_gate_authorization(gate.token) or {}
    authorized = bool(durable.get("authorized"))
    state = "qualified-draft" if authorized else "blocked-escalated"
    out = native_ops._envelope(state, evidence=[{"kind": "durable_policy", "audit_id": durable.get("audit_id"),
                                                 "decision": durable.get("decision"), "executed": False}])
    out.update({"gate_token": gate.token, "action_capsule_hash": gate.action_capsule_hash,
                "expires_at": gate.expires_at, "authorized": authorized, "decision": durable.get("decision"),
                "reason_codes": list(durable.get("reason_codes") or []), "audit_id": durable.get("audit_id"),
                "executed": False})
    if authorized:
        return _carded(out, _ISSUED, "The gate allowed the action and recorded a single-use token, valid for ten "
                                     "minutes. Nothing was executed.", "Consume it once, for this same action.")
    return _carded(out, _DENIED, f"The gate did not allow the action ({durable.get('decision')}); the token is "
                                 "recorded but cannot be consumed.", "Change the action or ask a person.")


def _consume(token: GateTokenInput) -> dict[str, Any]:
    out = native_ops.execute_backend_op(token.backend_id, token.op_name, dict(token.args), token.gate_token,
                                        global_safety_approved=token.global_safety_approved,
                                        audit_available=token.audit_available)
    error = out.get("error")
    if isinstance(error, dict):
        return _carded(out, str(error.get("code")), str(error.get("message") or ""),
                       "The token was not consumed unless it says so; fix what it names and ask again.")
    return _carded(out, _ISSUED, "The token was consumed once. Nothing was executed: the executor is simulated and "
                                 "the safety approval was the caller's own statement.", "Do not reuse the token.")


def token_infer(component: str, op: str, token: GateTokenInput | None) -> Result[dict]:
    """Run ``issue_gate_token`` or ``consume_gate_token`` for the block named ``component``."""
    if token is None:
        out = native_ops._envelope("blocked-escalated", error_code=_TOKEN_REQUIRED,
                                   message="token is required: {backend_id, op_name, args}")
    else:
        try:
            out = _issue(token) if op == "issue_gate_token" else _consume(token)
        except (ValueError, TypeError) as exc:
            out = native_ops._envelope("blocked-escalated", error_code="G6_E_ACTION_GATING_ACTION_INVALID",
                                       message=f"{op}: {exc}")
        except Exception as exc:  # noqa: BLE001 - fail closed without disclosing the ledger's error text
            out = native_ops._ledger_refusal(exc)
    if "error" in out:
        error = out["error"]
        out = _carded(out, error["code"], error["message"], "Follow the refusal before trying again.")
    return Result.ok({"component": component, "op": op, **out})


__all__ = ["TOKEN_OPS", "GateTokenInput", "token_infer"]
