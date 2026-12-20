"""Offline Stop-hook regressions: real hooks/loop, scripted hosts and confined-run results."""
import asyncio
import json
import re
from types import SimpleNamespace

import pytest

from g6.core import cloud_consent as cloud, keys
from g6.core.llm import LLMError
from g6.harness import completion_hook as hook, completion_loop as loop
from g6.harness import completion_defaults as defaults
from g6.harness.verification_proposer import _INTENT_SYSTEM as INTENT
from g6.mcp.cloud_consent import request_grant
from tests.host_stand_in import stand_in_hosts
from tests.harness.test_completion_loop import FIXED, TASK, TREE, PROBE, Runs as RecordedRuns, CASES, PASSING
from tests.harness.test_completion_loop import world as _repo_world

world = _repo_world  # shared offline repository fixture, also discovered by pytest


# restated (lead ruling, 0.5.1): owner decision P1 lets the prompt hook make its one intent model call while scouts
# are off and nothing is granted, so a review call is told apart from that request as well as from scout requests.
def intent(system):
    """The prompt's intent request (its system text, then the structured-output instructions)."""
    return system.startswith(INTENT)


def reviews(calls):
    """The calls that are neither a scout request nor the prompt's intent request: the critic's reviews."""
    return [system for system, _ in calls if "G6_SCOUT_JSON" not in system and not intent(system)]


def only_intent(calls):
    """Exactly one model call so far, and it is the prompt's intent request."""
    return len(calls) == 1 and intent(calls[0][0])


class Runs(RecordedRuns):
    def __call__(self, change, *args, **kwargs):
        value = super().__call__(change, *args, **kwargs)
        # The scripted observation represents this synthetic repository's test result.
        return cloud.bind_output(value, (cloud.Source.text(cloud.repository_source(change.repo),
                                                          "scripted-repo-test", json.dumps(value)),))


@pytest.fixture
def stop_world(world, monkeypatch):
    calls = []
    world.critic_mode = "none"

    def answer(system, user):
        calls.append((system, user))
        if "G6_SCOUT_JSON" in system:
            return json.dumps({"tree": json.loads(TREE), "probes": {"test_p.py": PROBE}})
        proof = re.search(r"review [0-9a-f]+", user)[0]
        if world.critic_mode == "defect":
            return f"READ: {proof}\nRULE: doubling\nVERDICT: defect\nWHY: double fails\n```python\n{PROBE}\n```"
        return f"READ: {proof}\nRULE: doubling\nVERDICT: none\nWHY: no defect"

    stand_in_hosts(monkeypatch, answer)
    monkeypatch.setenv("G6_CLAUDE", r"C:\nonexistent\g6-no-host.exe")
    monkeypatch.setenv("G6_CODEX", r"C:\nonexistent\g6-no-host.exe")
    monkeypatch.delenv("G6_LLM_PROVIDER", raising=False)
    monkeypatch.delenv("G6_DISABLE_LLM", raising=False)
    settings = {}
    monkeypatch.setattr(keys, "read", lambda: settings.copy())
    event = {"session_id": "defaults", "cwd": str(world.repo), "prompt": TASK}
    world.calls, world.settings, world.event = calls, settings, event
    world.dialogs = []
    world.prompt = lambda **kw: hook.on_prompt(event, **kw)
    world.stop = lambda **kw: hook.on_stop(event, **kw)
    world.grant = lambda provider, action="accept": grant(world, provider, action)
    return world


def grant(world, provider, action):
    """Only the existing client's elicitation adapter supplies an answer; no agent grant."""
    class Session:
        async def elicit_form(self, **kwargs):
            world.dialogs.append(kwargs["message"])
            # The first dialog itself must precede every cross-provider send.
            if len(world.dialogs) == 1:
                assert not any(row["provider"] == provider for row in cloud.disclosures())
            return SimpleNamespace(action=action, content={"value": "Offline Person"})

    ctx = SimpleNamespace(session=Session(), request_id="offline")
    scope = "review:" + cloud.repository_source(world.repo).split(":", 1)[1]
    return [asyncio.run(request_grant(ctx, scope, provider))]


def test_claude_enrolled_scouts_use_own_sign_in_without_dialog(stop_world, monkeypatch):
    stop_world.settings["G6_LLM_PROVIDER"] = "claude_code"
    Runs(monkeypatch)
    stop_world.prompt()
    stop_world.edit()
    result = stop_world.stop()
    assert sum("G6_SCOUT_JSON" in system for system, _ in stop_world.calls) == 3
    assert result.get("decision") != "block"
    assert any(row["provider"] == "anthropic:claude_code" for row in cloud.disclosures())
    assert stop_world.dialogs == []


def test_unenrolled_scouts_stay_off_while_critic_needs_one_dialog(stop_world, monkeypatch):
    Runs(monkeypatch)
    assert stop_world.settings == {}
    hint = json.dumps(stop_world.prompt())
    assert "g6_cloud_grant" in hint and "openai:codex" in hint
    stop_world.edit()
    before = json.dumps(stop_world.stop())
    assert "Scouts are off" in before and "G6_LLM_PROVIDER=claude_code" in before
    # restated (lead ruling, 0.5.1): before the grant the only model call is the prompt's one intent request.
    assert "one-time" in before and only_intent(stop_world.calls) and stop_world.dialogs == []
    assert stop_world.grant("openai:codex")[0]["status"] == "granted"
    # Resume this same scout-off run before testing fresh sessions below.
    assert stop_world.stop().get("decision") != "block"
    assert reviews(stop_world.calls)
    for n in range(2):
        stop_world.event.update(session_id=f"unenrolled-{n}", prompt=f"{TASK}\nCritic only {n}")
        stop_world.prompt()
        start = len(stop_world.calls)
        stop_world.edit(FIXED + f"# critic only {n}\n")
        assert stop_world.stop().get("decision") != "block"
        assert reviews(stop_world.calls[start:])
        assert stop_world.grant("openai:codex")[0]["status"] == "granted"
    assert not any("G6_SCOUT_JSON" in system for system, _ in stop_world.calls)
    # restated (lead ruling, 0.5.1): the prompts' intent requests go to the calling client's own provider; with no
    # scout call above, the only other disclosure is the granted critic's.
    assert {row["provider"] for row in cloud.disclosures()} == {"openai:codex", "anthropic:claude_code"}
    assert len(stop_world.dialogs) == 1 and stop_world.settings == {}


def test_other_provider_waits_for_dialog_grant_and_no_withdraws(stop_world, monkeypatch):
    Runs(monkeypatch)
    hint = json.dumps(stop_world.prompt())
    assert "g6_cloud_grant" in hint and "openai:codex" in hint
    assert "g6_cloud_grant" not in json.dumps(stop_world.prompt())
    stop_world.edit()
    before = stop_world.stop()
    assert "one-time" in json.dumps(before)
    assert not any("VERDICT" in system for system, _ in stop_world.calls)
    assert all(row["status"] == "granted" for row in stop_world.grant("openai:codex"))
    assert len(stop_world.dialogs) == 1
    question = stop_world.dialogs[0]
    for named in ("Codex", "openai:codex", "reviews of this repository's changes", "files",
                  "task", "future", "model inputs", cloud.repository_source(stop_world.repo)):
        assert named in question
    stop_world.edit(FIXED + "# granted\n")
    stop_world.stop()
    assert reviews(stop_world.calls)
    # A no for ANY source withdraws the continuing-review grant too.
    class No:
        async def elicit_form(self, **kwargs):
            stop_world.dialogs.append(kwargs["message"])
            return SimpleNamespace(action="decline", content=None)

    asyncio.run(request_grant(SimpleNamespace(session=No(), request_id="no"), "component_data", "openai:codex"))
    before = len(stop_world.calls)
    stop_world.edit(FIXED + "# declined\n")
    result = stop_world.stop()
    assert all("G6_SCOUT_JSON" in s for s, _ in stop_world.calls[before:])
    assert '"no"' in json.dumps(result).replace('\\"', '"') or "declined" in json.dumps(result)
    assert "Independent review is off" in json.dumps(result) and "g6_cloud_grant" in json.dumps(result)
    assert not cloud.is_granted("review:" + cloud.repository_source(stop_world.repo).split(":", 1)[1], "openai:codex")
    for n in range(3):
        stop_world.event.update(session_id=f"after-no-{n}", prompt=f"{TASK}\nNo review {n}")
        stop_world.prompt()
        stop_world.edit(FIXED + f"# after no {n}\n")
        stop_world.stop()
    # restated (lead ruling, 0.5.1): each new prompt may make its one intent request; no review call follows the no.
    assert all("G6_SCOUT_JSON" in s or intent(s) for s, _ in stop_world.calls[before:])
    assert not reviews(stop_world.calls[before:])
    assert sum(intent(s) for s, _ in stop_world.calls[before:]) <= 3
    assert len(stop_world.dialogs) == 2


@pytest.mark.parametrize("new_session", [False, True])
def test_one_dialog_covers_next_three_tasks_in_same_repository(stop_world, monkeypatch, new_session):
    Runs(monkeypatch)
    stop_world.prompt()
    assert stop_world.grant("openai:codex")[0]["status"] == "granted"
    stop_world.edit()
    stop_world.stop()
    for n in range(3):
        # Cover both retained tasks in one session and later client sessions.
        if new_session:
            stop_world.event["session_id"] = f"later-session-{n}"
        stop_world.event["prompt"] = f"{TASK}\nAlso handle task {n}"
        stop_world.prompt()
        before = len(stop_world.calls)
        stop_world.edit(FIXED + f"# task {n}\n")
        stop_world.stop()
        assert any("G6_SCOUT_JSON" not in s for s, _ in stop_world.calls[before:])
        # Even an unnecessary repeat of the grant tool must not open a dialog.
        assert stop_world.grant("openai:codex")[0]["status"] == "granted"
    assert len(stop_world.dialogs) == 1


def test_second_repository_needs_its_own_dialog(stop_world, monkeypatch, tmp_path):
    import shutil

    Runs(monkeypatch)
    stop_world.prompt()
    stop_world.grant("openai:codex")
    stop_world.edit()
    stop_world.stop()
    second = tmp_path / "second-repo"
    shutil.copytree(stop_world.repo, second)
    stop_world.repo = second
    stop_world.event.update(cwd=str(second), session_id="second-repo", prompt=TASK)
    stop_world.prompt()
    (second / "mod.py").write_text(FIXED + "# second\n", encoding="utf-8")
    before = len(stop_world.calls)
    stop_world.stop()
    assert all("G6_SCOUT_JSON" in s for s, _ in stop_world.calls[before:])
    stop_world.grant("openai:codex")
    stop_world.stop()
    assert any("G6_SCOUT_JSON" not in s for s, _ in stop_world.calls[before:])
    assert len(stop_world.dialogs) == 2


@pytest.mark.parametrize("source", [cloud.UNKNOWN, cloud.Source.text("component_data", "unshared", "private"),
                                   cloud.Source.text(cloud.input_source("foreign task"), "task", "foreign task")])
def test_review_grant_never_covers_unknown_or_unshared_carried_sources(stop_world, monkeypatch, source):
    Runs(monkeypatch)
    stop_world.prompt()
    stop_world.grant("openai:codex")
    stop_world.edit()
    with cloud.request_sources((source,)):
        stop_world.stop()
    assert not any(row["provider"] == "openai:codex" for row in cloud.disclosures())


def test_review_grant_is_not_authority_outside_repository_review(stop_world):
    stop_world.grant("openai:codex")
    with defaults.client_scope("anthropic:claude_code", str(stop_world.repo), TASK):
        cloud.refuse_unshared("openai:codex", (cloud.Source.text("model_inputs", "pack", "review"),),
                              calling_client=True)
        with pytest.raises(LLMError, match=cloud.REQUIRED):
            cloud.refuse_unshared("openai:codex", (cloud.Source.text("model_inputs", "pack", "tool-session"),))
    with pytest.raises(LLMError, match=cloud.REQUIRED):
        cloud.refuse_unshared("openai:codex", (cloud.Source.text("model_inputs", "pack", "unrelated"),),
                              calling_client=True)
    with defaults.client_scope("cloud:unknown", str(stop_world.repo), TASK):
        with pytest.raises(LLMError, match=cloud.REQUIRED):
            cloud.refuse_unshared("openai:codex", (cloud.Source.text("model_inputs", "pack", "unknown-client"),),
                                  calling_client=True)


def test_scout_defect_blocks_repairs_and_reviews_again(stop_world, monkeypatch):
    stop_world.settings["G6_LLM_PROVIDER"] = "claude_code"
    runs = Runs(monkeypatch, now=dict(CASES))
    stop_world.prompt()
    stop_world.edit()
    result = stop_world.stop()
    assert result.get("decision") == "block"
    assert "test_cross" in result["reason"] and "Reproduce:" in result["reason"]
    runs.now = dict(PASSING)
    stop_world.edit(FIXED + "# repaired\n")
    assert stop_world.stop().get("decision") != "block"
    assert runs.on_patch() >= 6
    assert stop_world.dialogs == []


def test_critic_defect_blocks_and_repair_is_reviewed(stop_world, monkeypatch):
    runs = Runs(monkeypatch, now=dict(CASES))
    stop_world.prompt()
    assert all(row["status"] == "granted" for row in stop_world.grant("openai:codex"))
    stop_world.critic_mode = "defect"
    stop_world.edit()
    result = stop_world.stop()
    assert result.get("decision") == "block" and "double fails" in result["reason"]
    runs.now = dict(PASSING)
    stop_world.critic_mode = "none"
    stop_world.edit(FIXED + "# reviewer repair\n")
    assert stop_world.stop().get("decision") != "block"


def test_critic_defect_blocks_after_unenrolled_stop_and_grant(stop_world, monkeypatch):
    Runs(monkeypatch, now=dict(CASES))
    stop_world.prompt()
    stop_world.edit()
    assert stop_world.stop().get("decision") != "block"
    # restated (lead ruling, 0.5.1): before the grant the only model call is the prompt's one intent request.
    assert only_intent(stop_world.calls) and stop_world.settings == {}
    assert stop_world.grant("openai:codex")[0]["status"] == "granted"
    stop_world.critic_mode = "defect"
    stop_world.edit(FIXED + "# granted critic defect\n")
    result = stop_world.stop()
    assert result.get("decision") == "block" and "double fails" in result["reason"]
    assert reviews(stop_world.calls)
    assert not any("G6_SCOUT_JSON" in system for system, _ in stop_world.calls)
    assert len(stop_world.dialogs) == 1 and stop_world.settings == {}


def defect(code="derived_test_regressed"):
    return {"outcome": "defect_detected", "report": "Existing check failed: test_mod.py::test_double",
            "completion": {"defects_reproduced": {"stated_and_repository_checks": [
                {"code": code, "check": "test_mod.py::test_double", "requirements": ["task"],
                 "reproduction": {"node": "python -m pytest test_mod.py::test_double"}}]}}}


@pytest.mark.parametrize("code", ["derived_test_regressed", "check_failed", "confirmed_expectation_failed"])
def test_model_free_defect_blocks(stop_world, monkeypatch, code):
    monkeypatch.setattr(loop, "scout_host", lambda: None)
    monkeypatch.setattr(loop, "critic_host", lambda: None)
    assessment = defect(code)
    monkeypatch.setattr(loop, "review_patch", lambda *a, **kw: {"assessment": assessment})
    stop_world.prompt()
    stop_world.edit()
    result = stop_world.stop()
    assert result.get("decision") == "block"
    assert "Reproduce: python -m pytest test_mod.py::test_double" in result["reason"]
    assessment.clear()
    assessment.update(outcome="insufficient_evidence", report="No reproduced defect")
    stop_world.edit(FIXED + "# repaired\n")
    assert stop_world.stop().get("decision") != "block"


@pytest.mark.parametrize("assessment", [
    {"outcome": "insufficient_evidence", "report": "not established", "completion": {"not_established": ["task"]}},
    {"outcome": "insufficient_evidence", "report": "question?", "completion": {"open_questions": ["question?"]}},
    {"outcome": "defect_detected", "report": "model proposal", "completion": {"defects_reproduced": {
        "proposed_checks": [{"code": "proposed_check_failed", "result": "counterexample"}]}}},
    {"outcome": "insufficient_evidence", "report": "note", "notes": ["reviewer note"]},
])
def test_unestablished_or_unauthorized_findings_never_block(stop_world, monkeypatch, assessment):
    monkeypatch.setattr(loop, "scout_host", lambda: None)
    monkeypatch.setattr(loop, "critic_host", lambda: None)
    monkeypatch.setattr(loop, "review_patch", lambda *a, **kw: {"assessment": assessment})
    stop_world.prompt()
    stop_world.edit()
    assert stop_world.stop().get("decision") != "block"


def test_off_switch_reports_blocking_off(stop_world, monkeypatch):
    Runs(monkeypatch, now=dict(CASES))
    stop_world.settings["G6_LOOP_BLOCK"] = "off"
    stop_world.prompt()
    stop_world.edit()
    result = stop_world.stop()
    assert result.get("decision") != "block"
    assert "G6_LOOP_BLOCK=off" in result["systemMessage"]


def test_blocking_limit_holds(stop_world, monkeypatch):
    stop_world.settings["G6_LLM_PROVIDER"] = "claude_code"
    Runs(monkeypatch, now=dict(CASES))
    stop_world.prompt()
    for n in range(loop.MAX_REPAIRS):
        stop_world.edit(FIXED + f"# attempt {n}\n")
        assert stop_world.stop().get("decision") == "block"
    stop_world.edit(FIXED + "# exhausted\n")
    assert stop_world.stop().get("decision") != "block"


def test_model_free_blocking_limit_holds(stop_world, monkeypatch):
    monkeypatch.setattr(loop, "scout_host", lambda: None)
    monkeypatch.setattr(loop, "critic_host", lambda: None)
    monkeypatch.setattr(loop, "review_patch", lambda *a, **kw: {"assessment": defect()})
    stop_world.prompt()
    for n in range(loop.MAX_REPAIRS):
        stop_world.edit(FIXED + f"# check attempt {n}\n")
        assert stop_world.stop().get("decision") == "block"
    stop_world.edit(FIXED + "# checks exhausted\n")
    result = stop_world.stop()
    assert result.get("decision") != "block" and "repair limit" in result["systemMessage"]


def test_codex_enrolled_scouts_use_own_sign_in_and_report_claude_consent(stop_world, monkeypatch):
    stop_world.settings["G6_LLM_PROVIDER"] = "codex"
    Runs(monkeypatch)
    stop_world.prompt(client="codex")
    stop_world.edit()
    result = stop_world.stop(client="codex", provider="openai:codex")
    assert sum("G6_SCOUT_JSON" in system for system, _ in stop_world.calls) == 3
    assert "anthropic:claude_code" in json.dumps(result)
    assert {r["provider"] for r in cloud.disclosures()} == {"openai:codex"}
    assert stop_world.dialogs == []
