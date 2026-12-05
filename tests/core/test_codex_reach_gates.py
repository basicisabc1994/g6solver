# SPDX-License-Identifier: Apache-2.0
"""Pin today's gates; lifecycle installation changes none of these decisions."""
from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastmcp import Client
from mcp.types import Implementation

from g6.core import cloud_consent as cloud, keys
from g6.harness import completion_loop as loop
from g6.mcp import build_server, cloud_consent as egress
from g6.mcp.consent import request_consent


def data(reply):
    return reply.data if isinstance(reply.data, dict) else reply.structured_content


@pytest.mark.parametrize("tool,arguments", [
    ("g6_review_patch", {"repo": "unused", "task": "unused"}),
    ("g6_review_until_clean", {"repo": "unused", "task": "unused", "session": "one"}),
])
def test_registration_without_review_allowance_refuses_both_tools(monkeypatch, tool, arguments):
    # --refuse-patch-review keeps this registration; plain setup now records the allowance.
    monkeypatch.delenv("G6_MCP_SENSITIVE", raising=False)
    async def call():
        async with Client(build_server(), client_info=Implementation(name="codex", version="capture")) as client:
            return data(await client.call_tool(tool, arguments))
    result = asyncio.run(call())
    assert result["warning_card"]["code"] == "G6_E_SENSITIVE_COMPONENT_DENIED"
    assert result["completion_state"] == "blocked-escalated" and "outcome" not in result
    assert result["repair"]["by"] == "person"
    assert "person" in result["repair"]["step"].lower()


def test_first_catalogue_reply_needs_no_sharing_grant():
    async def call():
        async with Client(build_server(), client_info=Implementation(name="codex", version="capture")) as client:
            return data(await client.call_tool("g6_help", {}))
    result = asyncio.run(call())
    assert "cloud_consent_code" not in result and "g6_select" in str(result)


def test_allowed_review_first_reply_stays_withheld(tmp_path, monkeypatch):
    from g6.mcp import behaviour
    monkeypatch.setenv("G6_HOME", str(tmp_path / "g6"))
    monkeypatch.setenv("G6_MCP_SENSITIVE", "patch_review.review")
    monkeypatch.setattr(behaviour, "enforced", lambda *a: None)
    source = cloud.Source.text("fixture:review", "report", "UNSHARED_REVIEW")
    monkeypatch.setattr(behaviour, "reviewed", lambda *a, **k: cloud.bind_output(
        {"assessment": {"report": "UNSHARED_REVIEW", "outcome": "insufficient_evidence"}}, (source,)))
    async def call():
        async with Client(build_server(), client_info=Implementation(name="codex", version="capture")) as client:
            first = data(await client.call_tool("g6_review_patch", {"repo": str(tmp_path), "task": "fix parser"}))
            polled = first
            for _ in range(200):     # the review is a job: its first reply is a handle, the result comes at the poll
                polled = data(await client.call_tool("metaharness_job", {"job_id": first["job_id"]}))
                if polled.get("status") not in ("pending", "running"):
                    break
                await asyncio.sleep(0.05)
            return first, polled
    first, result = asyncio.run(call())
    assert first["status"] == "pending" and "UNSHARED_REVIEW" not in str(first)
    withheld = result["result"]     # the finished job holds the withheld reply; nothing of the review is in it
    assert result["status"] == "completed" and withheld["ok"] is False
    assert withheld["warning_card"]["code"] == "G6_E_CLOUD_CONSENT_REQUIRED"
    assert withheld["completion_state"] == "blocked-escalated" and "openai:codex" in withheld["error"]
    assert "UNSHARED_REVIEW" not in str(result) and "assessment" not in withheld


def test_withheld_first_reply_names_the_persons_dialog_and_never_source_text(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "g6"))
    source = cloud.Source.text("fixture:unshared", "report", "SOURCE_TEXT_MUST_NOT_ESCAPE")
    ctx = SimpleNamespace(session=SimpleNamespace(client_params=SimpleNamespace(
        clientInfo=SimpleNamespace(name="codex"))), request_id="one")
    result = egress.protect_reply(ctx, {"ok": True, "result": "SOURCE_TEXT_MUST_NOT_ESCAPE"}, (source,))
    assert result["warning_card"]["code"] == "G6_E_CLOUD_CONSENT_REQUIRED"
    assert "SOURCE_TEXT" not in str(result) and "g6_cloud_grant" in str(result)
    assert result["repair"]["by"] == "person"


def test_unavailable_elicitation_grants_nothing(monkeypatch):
    async def unavailable(**kwargs):
        raise RuntimeError("no interactive dialog")
    ctx = SimpleNamespace(session=SimpleNamespace(elicit_form=unavailable), request_id="one")
    consent = asyncio.run(request_consent(ctx, "Share this source?"))
    assert consent.status == "unavailable" and consent.answer is None
    monkeypatch.setattr(cloud, "preview", lambda *a: (False, "revision"))
    monkeypatch.setattr(cloud, "_grant", lambda *a: pytest.fail("no dialog must never grant"))
    result = asyncio.run(egress.request_grant(ctx, "fixture:unshared", "openai:codex"))
    assert result == {"status": "unavailable", "code": "G6_E_CLOUD_CONSENT_REQUIRED"}


def test_plain_setup_does_not_opt_in_to_a_reviewer_loop(monkeypatch):
    monkeypatch.setattr(keys, "read", lambda: {})
    monkeypatch.setenv(loop.CRITIC_LINE, "codex")
    monkeypatch.setenv("G6_LLM_PROVIDER", "claude_code")
    assert loop.critic_host() is None and loop.scout_host() is None


def test_model_free_review_keeps_empty_checks_outcome_and_budget(monkeypatch):
    calls = []
    assessment = {"report": "G6 ran the model-free review.", "outcome": "insufficient_evidence"}
    monkeypatch.setattr(loop, "review_patch", lambda root, **kw: calls.append(kw) or {"assessment": assessment})
    # LEAD NOTE (rc040 tipfix): 50c392ae adds the model-free old-vs-new step after the review; stubbed, as this
    # test pins only the review call.
    monkeypatch.setattr("g6.workforce.repo_tests.change", lambda root, base: None)
    monkeypatch.setattr("g6.workforce.patch_checks.review_change", lambda change, **kw: {"status": "not_run"})
    result = loop._final_review(Path("project"), "fix parser", "base")
    assert result.assessment is assessment and result.assessment["outcome"] == "insufficient_evidence"
    # LEAD NOTE (rc040 tipfix): W1b ruling W1B-R sends no requirement while default preservation is on (review_patch
    # adds it); wave 1 (50c392ae) passes the model, confirmed intent and reuse, and keeps a reserve for old-vs-new.
    from g6.harness.review_evidence import default_preservation_enabled

    [call] = calls
    assert (call["task"], call["base"]) == ("fix parser", "base")
    assert call["requirements"] == ([] if default_preservation_enabled() else
                                    [{"id": "task", "text": "fix parser", "checks": []}])
    assert all(requirement["checks"] == [] for requirement in call["requirements"])
    assert call["search"]["propose"] is False
    assert 0 < call["timeout_s"] <= loop.REVIEW_S - min(30, loop.REVIEW_S // 10)


def test_hook_keeps_boundary_refusal_code(tmp_path, monkeypatch):
    from g6.harness import verification_proposer as proposer
    from tests.core.test_mcp_review_loop import Rig
    rig = Rig(tmp_path, monkeypatch)
    rig.edit()
    monkeypatch.setattr(proposer, "boundary", lambda _: "no boundary")
    step = loop.advance(rig.repo, "fix parser", rig.base, tmp_path / "session")
    assert step.code == "G6_E_ISOLATION_UNAVAILABLE" and step.action == "stop"
    assert "boundary" in step.text and step.ending == "untested"
