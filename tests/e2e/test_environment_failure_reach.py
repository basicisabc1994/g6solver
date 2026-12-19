"""An environment failure reaches a person through g6_review_patch and the plugin's Stop hook.

A real throwaway repository and real confined pytest runs. The only stand-in is the computer itself: the tests'
environment gets an empty search path, so the operating system finds no git inside the confinement, for the
repository's test and for G6's own control alike. G6's own git (outside the confinement) is untouched. No host,
model or network. Cases needing confinement skip with the product probe's reason.
"""
from __future__ import annotations

import asyncio
import json

import pytest

from g6.core.llm import NoModel
from g6.harness import completion_hook as hook, completion_loop as loop, patch_report
from g6.harness import verification_proposer as proposer
from g6.workforce import repo_tests
from tests.e2e.test_stop_hook_review_wiring import git
from tests.harness.test_w1_preserve import recorded as recorded  # noqa: F401  (fixture)

pytestmark = pytest.mark.usefixtures("declared_mcp_grants")
TASK = "Keep add correct and document it."
NODE = "test_calc.py::test_add_in_a_fresh_repository"
BASE = "def add(a, b):\n    return a + b\n"
PATCH = 'def add(a, b):\n    """The sum of a and b."""\n    return a + b\n'
TEST = ("import subprocess\n\nfrom calc import add\n\n\n"
        "def test_add_in_a_fresh_repository(tmp_path):\n"
        "    subprocess.run(['git', 'init', '-q', str(tmp_path / 'fresh')], check=True)\n"
        "    assert add(2, 3) == 5\n")


@pytest.fixture
def machine(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "off")
    monkeypatch.setenv("G6_DISABLE_LLM", "1")
    monkeypatch.setenv("G6_CLAUDE", r"C:\nonexistent\g6-no-host.exe")
    monkeypatch.setenv("G6_CODEX", r"C:\nonexistent\g6-no-host.exe")
    monkeypatch.setattr(loop, "critic_host", lambda: None)
    monkeypatch.setattr(loop, "scout_host", lambda: None)
    monkeypatch.setattr(loop, "prepare", lambda *a: "")
    monkeypatch.setattr(proposer, "default_caller", lambda: NoModel())
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "calc.py").write_text(BASE, encoding="utf-8")
    (repo / "test_calc.py").write_text(TEST, encoding="utf-8")
    git(repo, "init", "-q")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "base")
    if why := proposer.boundary(repo):
        pytest.skip(why)
    tests_env = repo_tests.child_env

    def no_git(scratch, *, network):   # this computer: no git on the tests' search path
        return {**tests_env(scratch, network=network), "PATH": ""}

    monkeypatch.setattr(repo_tests, "child_env", no_git)
    return repo


def environment(reasons):
    return [r for r in reasons if r["code"] == "environment" and r["stage"] == "evidence"]


def test_mcp_review_reports_the_computer_not_the_patch(machine):
    from fastmcp import Client
    from g6.mcp import build_server
    from tests.core.test_mcp_mission import data, finished

    (machine / "calc.py").write_text(PATCH, encoding="utf-8")

    async def run():
        async with Client(build_server()) as client:
            job = data(await client.call_tool("g6_review_patch", {
                "repo": str(machine), "task": TASK, "search": {"propose": False},
                "requirements": [{"id": "R1", "text": "add still sums", "checks": [NODE]}]}))
            return await finished(client, job, detail="full")

    reply = asyncio.run(run())
    assessment = reply["assessment"]
    assert assessment["outcome"] == "insufficient_evidence", json.dumps(assessment["reasons"])[:2000]
    assert environment(assessment["reasons"]), assessment["reasons"]
    assert not any(r["stage"] in ("tier_1", "tier_2") for r in assessment["reasons"]), assessment["reasons"]
    assert "the computer stopped the check, not the patch" in assessment["report"]
    assert "g6 doctor" in " ".join(str(a) for a in assessment["next_actions"])
    assert reply.get("completion_state") != "verified"


def test_stop_hook_reports_the_computer_not_the_patch(machine):
    event = {"session_id": "envfail", "cwd": str(machine)}
    hook.on_prompt({**event, "hook_event_name": "UserPromptSubmit", "prompt": TASK})
    (machine / "calc.py").write_text(PATCH, encoding="utf-8")
    reply = hook.on_stop({**event, "hook_event_name": "Stop", "stop_hook_active": False})
    text = reply.get("systemMessage", "")
    state = json.loads((hook.folder("envfail") / "state.json").read_text(encoding="utf-8"))
    assessment = state["final_assessment"]
    assert assessment["outcome"] == "insufficient_evidence", json.dumps(assessment["reasons"])[:2000]
    assert environment(assessment["reasons"]), assessment["reasons"]
    assert "the computer stopped the check, not the patch" in text
    assert "g6 doctor" in "\n".join(patch_report.card_lines(assessment["card"]))


# --- The same two entry points with recorded runs, for computers where the confinement probe refuses --------------
# The recorded run is G6's own report of a git launch that failed and of its control that found no git (the shape
# `repo_tests.run` returns); everything from the MCP tool or the Stop hook to the reply is G6's real code.

def test_mcp_tool_carries_an_environment_failure_to_the_reply(recorded, tmp_path, monkeypatch):  # noqa: F811
    from fastmcp import Client
    from g6.mcp import build_server
    from tests.core.test_mcp_mission import data, finished
    from tests.harness.test_environment_failure import blocked
    from tests.harness.test_w1_preserve import NODE as RECORDED

    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_MCP_SENSITIVE", "patch_review.review")   # the person allows the review tool
    root, state = recorded
    state.update(patch=blocked(), selected=[])

    async def run():
        async with Client(build_server()) as client:
            job = data(await client.call_tool("g6_review_patch", {
                "repo": str(root), "task": TASK, "search": {"propose": False},
                "requirements": [{"id": "R1", "text": "add still sums", "checks": [RECORDED]}]}))
            return await finished(client, job, detail="full")

    reply = asyncio.run(run())
    assert "assessment" in reply, reply
    assessment = reply["assessment"]
    assert assessment["outcome"] == "insufficient_evidence", assessment["reasons"]
    assert environment(assessment["reasons"]), assessment["reasons"]
    assert "the computer stopped the check, not the patch" in assessment["report"]
    assert "g6 doctor" in " ".join(str(a) for a in assessment["next_actions"])


def test_stop_hook_carries_an_environment_failure_to_the_person(recorded, tmp_path, monkeypatch):  # noqa: F811
    from tests.harness.test_environment_failure import blocked

    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "off")
    monkeypatch.setattr(loop, "critic_host", lambda: None)
    monkeypatch.setattr(loop, "scout_host", lambda: None)
    monkeypatch.setattr(loop, "prepare", lambda *a: "")
    monkeypatch.setattr(proposer, "default_caller", lambda: NoModel())
    root, state = recorded
    state["patch"] = blocked()   # the selected unchanged test, stopped by the computer
    event = {"session_id": "envfail-recorded", "cwd": str(root)}
    hook.on_prompt({**event, "hook_event_name": "UserPromptSubmit", "prompt": TASK})
    reply = hook.on_stop({**event, "hook_event_name": "Stop", "stop_hook_active": False})
    state_file = json.loads((hook.folder("envfail-recorded") / "state.json").read_text(encoding="utf-8"))
    assessment = state_file["final_assessment"]
    assert assessment["outcome"] == "insufficient_evidence", assessment["reasons"]
    assert environment(assessment["reasons"]), assessment["reasons"]
    assert "the computer stopped the check, not the patch" in reply.get("systemMessage", "")
    assert "g6 doctor" in "\n".join(patch_report.card_lines(assessment["card"]))
