# SPDX-License-Identifier: Apache-2.0
"""Setup's recorded registration allows confined patch review by default, alone."""
import argparse
import asyncio
import inspect
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.cli import setup, doctor
from g6.core.door import allowed_sensitive, is_allowed


def call(tool, **arguments):
    result = tool.fn(**arguments)
    return asyncio.run(result) if inspect.isawaitable(result) else result


def registration(monkeypatch, client, *flags):
    import g6.cli
    parser = argparse.ArgumentParser()
    setup.add_arguments(parser)
    args = parser.parse_args(["--client", client, *flags])
    commands, messages = [], []
    monkeypatch.setattr("g6.core.outside.find_program", lambda _: "synthetic-client")
    monkeypatch.setattr("subprocess.run", lambda command, **kw: commands.append(command) or
                        SimpleNamespace(returncode=0))
    monkeypatch.setattr(g6.cli, "main", lambda *a: 0)
    monkeypatch.setattr(Path, "home", lambda: Path(".build/synthetic-client-home"))
    monkeypatch.setattr(setup, "codex_agents", lambda *a: None)
    monkeypatch.setattr(setup, "codex_hooks", lambda *a: None)
    assert setup.register_clients(args, [client], messages.append) == 0
    setting = next((part.split("=", 1)[1] for part in commands[0] if part.startswith("G6_MCP_SENSITIVE=")), "")
    monkeypatch.setenv("G6_MCP_SENSITIVE", setting)
    return allowed_sensitive(), "\n".join(messages)


@pytest.mark.parametrize("client", ["codex", "claude"])
def test_plain_setup_allows_review_only_and_explains_tests_and_decline(monkeypatch, client):
    allowed, message = registration(monkeypatch, client)
    assert allowed == frozenset({"patch_review.review"})
    assert is_allowed("patch_review", "review", allowed)
    assert "allowed patch_review.review" in message
    assert "repository's tests" in message and "confined" in message
    assert "--refuse-patch-review" in message
    assert setup.FIRST_REVIEW in message


@pytest.mark.parametrize("client", ["codex", "claude"])
@pytest.mark.parametrize("tool,arguments", [
    ("g6_review_patch", {"repo": "unused", "task": "unused"}),
    ("g6_review_until_clean", {"repo": "unused", "task": "unused", "session": "one"}),
])
def test_declining_review_keeps_existing_tool_refusal(monkeypatch, client, tool, arguments):
    from g6.mcp import build_server
    allowed, message = registration(monkeypatch, client, "--refuse-patch-review")
    assert not allowed and setup.FIRST_REVIEW not in message
    registered = asyncio.run(build_server().get_tool(tool))
    result = call(registered, **arguments)
    assert result["warning_card"]["code"] == "G6_E_SENSITIVE_COMPONENT_DENIED"
    assert result["completion_state"] == "blocked-escalated"


@pytest.mark.parametrize("client", ["codex", "claude"])
def test_another_sensitive_operation_stays_refused_after_plain_setup(monkeypatch, client):
    from g6.mcp import invoke_reply
    registration(monkeypatch, client)
    result = invoke_reply("adapt_healing", "heal", "{}")
    assert result["warning_card"]["code"] == "G6_E_SENSITIVE_COMPONENT_DENIED"


@pytest.mark.parametrize("client", ["codex", "claude"])
def test_plain_setup_review_tools_pass_the_allowance_gate(monkeypatch, client):
    from g6.mcp import build_server, behaviour
    from g6.metaharness.jobs import Jobs
    registration(monkeypatch, client)
    monkeypatch.setattr(behaviour, "enforced", lambda *a: None)
    monkeypatch.setattr(Jobs, "start", lambda *a, **k: {"status": "pending", "job_id": "synthetic"})
    tool = asyncio.run(build_server().get_tool("g6_review_patch"))
    result = call(tool, repo="unused", task="unused")
    assert result.get("status") == "pending", result


@pytest.mark.parametrize("setting,allowed", [("", False), ("patch_review.review", True), ("adapt_healing", False)])
def test_doctor_says_whether_review_is_allowed_here(monkeypatch, setting, allowed):
    monkeypatch.setenv("G6_MCP_SENSITIVE", setting)
    check = doctor._patch_review()
    assert ("is allowed" if allowed else "is not allowed") in check.detail
    assert "this G6 process" in check.detail
