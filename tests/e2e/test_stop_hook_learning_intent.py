"""Wave 4 through real hooks and MCP tools; only scripted providers, never a host program."""
from __future__ import annotations

import asyncio
import hashlib
from types import SimpleNamespace

import pytest

from g6.core.llm import NoModel
from g6.harness import completion_hook as hook, completion_loop as loop
from g6.harness import outcome_history, self_view, session_frame, verification_proposer as proposer
from tests.e2e.test_stop_hook_review_wiring import BASE, PATCH, TASK, git
from tests.harness.test_verification_proposer import Model

pytestmark = pytest.mark.usefixtures("declared_mcp_grants")
CRITERION = "Normalise tab-separated words."
INTENT = {"goal": TASK, "success_criteria": [CRITERION]}
CHECK = {"requirement_id": "intent.success_criteria.0", "intent": "change", "file": "test_tab.py",
         "test": "test_tab", "source": "from words import normalise\n\ndef test_tab():\n    assert normalise('a\\tb') == 'a b'\n"}


def tool(name, **arguments):
    from fastmcp import Client
    from g6.mcp import build_server

    async def flow():
        async with Client(build_server()) as client:
            reply = await client.call_tool(name, arguments)
            return reply.data if isinstance(reply.data, dict) else reply.structured_content
    return asyncio.run(flow())


@pytest.fixture
def rig(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    monkeypatch.setenv("G6_LEARNING", "on")
    monkeypatch.delenv("G6_DISABLE_LLM", raising=False)
    monkeypatch.setenv("G6_CLAUDE", r"C:\nonexistent\g6-no-host.exe")
    monkeypatch.setenv("G6_CODEX", r"C:\nonexistent\g6-no-host.exe")
    monkeypatch.setattr(loop, "critic_host", lambda: None)
    monkeypatch.setattr(loop, "scout_host", lambda: None)
    monkeypatch.setattr(loop, "prepare", lambda *a: "")
    monkeypatch.setattr(proposer, "default_caller", lambda: NoModel())
    from g6.core import keys
    monkeypatch.setattr(keys, "read", lambda: {})
    repo = tmp_path / "repo"
    (repo / "words").mkdir(parents=True)
    (repo / "words" / "__init__.py").write_text(BASE, encoding="utf-8")
    (repo / "test_words.py").write_text(
        "from words import normalise\n\ndef test_spaces():\n    assert normalise('a  b') == 'a b'\n", encoding="utf-8")
    git(repo, "init", "-q")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "base")
    event = {"session_id": "wave4", "cwd": str(repo)}
    def prompt(task=TASK):
        return hook.on_prompt({**event, "hook_event_name": "UserPromptSubmit", "prompt": task})
    def stop():
        reply = hook.on_stop({**event, "hook_event_name": "Stop", "stop_hook_active": False})
        asked = hook._task(hook.folder(event["session_id"]))
        state = loop._load(hook.current(event["session_id"], asked))
        return reply, state.get("final_assessment", {})
    def patch():
        (repo / "words" / "__init__.py").write_text(PATCH, encoding="utf-8")
    return SimpleNamespace(repo=repo, event=event, prompt=prompt, stop=stop, patch=patch, monkeypatch=monkeypatch)


@pytest.fixture(params=[True, False], ids=["models-disabled", "scripted-hosts"])
def summary_rig(rig, request):
    if request.param:
        rig.monkeypatch.setenv("G6_DISABLE_LLM", "1")
    else:
        rig.monkeypatch.delenv("G6_DISABLE_LLM", raising=False)
    return rig


def session_events(rig):
    from g6.harness.workflow.record import ProjectRecord, project_id

    session_id = hashlib.sha256(rig.event["session_id"].encode("utf-8")).hexdigest()
    return sorted([e for e in ProjectRecord(project_id(rig.repo)).events()
                   if e.data.get("w_version") == 1 and e.data.get("session_id") == session_id],
                  key=lambda e: e.data["seq"])


def observed_patch(rig):
    # Deliver the native Write event and perform the write it describes. No typed
    # events, reducer outputs, frames or Stop decisions are supplied by the test.
    assert hook.on_pretool({**rig.event, "hook_event_name": "PreToolUse", "tool_use_id": "write-patch",
                           "tool_name": "Write", "tool_input": {
                               "file_path": str(rig.repo / "words" / "__init__.py"), "content": PATCH}}) == {}
    rig.patch()


def grant_premortem(provider, **arguments):
    """The person shares a premortem call's input with the reviewing provider, through the accepting dialog."""
    import json

    from g6.core import cloud_consent as cloud
    from g6.mcp.cloud_consent import request_grant
    from tests.conftest import accepted_cloud_name

    class Accepting:
        async def elicit_form(self, **kwargs):
            return SimpleNamespace(action="accept", content={"value": accepted_cloud_name(kwargs["message"])})

    source = cloud.input_source(json.dumps(arguments, sort_keys=True, default=str))
    answer = asyncio.run(request_grant(SimpleNamespace(session=Accepting(), request_id="person-dialog"),
                                       source, provider))
    assert answer["status"] == "granted", answer


def test_premortem_reaches_stop_as_proposals_and_failing_check_is_only_a_question(rig):
    got = tool("g6_premortem", repo=str(rig.repo), task=TASK, intent=INTENT)
    assert got["ok"] and got["model_calls"] == 0
    # LEAD NOTE (rc040 tipfix): 7e024ed0 (lead ruling 2026-12-05) sends a saved premortem to the Stop review only
    # when its source is shared with the reviewing provider (here the hook's client, Claude Code); unshared, it is
    # omitted and the reply names this grant (paired in tests/core/test_premortem_consent.py). The person grants it.
    grant_premortem("anthropic:claude_code", repo=str(rig.repo), task=TASK, intent=INTENT)
    rig.prompt()
    rig.patch()
    model = Model({"free_form": {"checks": [CHECK]}})
    rig.monkeypatch.setattr(proposer, "default_caller", lambda: model.llm)
    reply, assessment = rig.stop()
    assert any(p["text"] == CRITERION for p in assessment["proposals"]), assessment
    assert all(p.get("status") is None for p in assessment["proposals"])
    if why := proposer.boundary(rig.repo):
        pytest.skip(why)
    checks = assessment["completion"]["defects_reproduced"]["proposed_checks"]
    assert any(c["check"].endswith("test_tab") or "test_tab" in str(c) for c in checks)
    assert assessment["outcome"] == "insufficient_evidence" and "decision" not in reply
    assert "proposal" in reply["systemMessage"].lower()


def test_premortem_task_text_is_exact_and_mcp_review_does_not_load_it(rig):
    tool("g6_premortem", repo=str(rig.repo), task=TASK, intent=INTENT)
    rig.prompt("A different task")
    rig.patch()
    _, assessment = rig.stop()
    assert not any(p["text"] == CRITERION for p in assessment["proposals"])
    # The MCP entry has no automatic premortem or learning opt-in.
    from fastmcp import Client
    from g6.mcp import build_server
    from tests.core.test_mcp_mission import data, finished

    # Permission exists only in this synthetic server, as in the other MCP tests.
    rig.monkeypatch.setenv("G6_MCP_SENSITIVE", "patch_review.review")
    async def review():
        async with Client(build_server()) as client:
            return await finished(client, data(await client.call_tool("g6_review_patch", {
                "repo": str(rig.repo), "task": TASK, "requirements": [], "search": {"propose": False}})), detail="full")
    direct = asyncio.run(review())
    assert not any(p["text"] == CRITERION for p in direct["assessment"]["proposals"])
    assert "learning" not in direct["assessment"]["completion"]


def test_a_confirmed_premortem_case_is_enforced_through_the_mcp_dialog(rig):
    from fastmcp import Client
    from g6.mcp import build_server
    tool("g6_premortem", repo=str(rig.repo), task=TASK, intent=INTENT)
    candidate = {"requirement_id": "intent.success_criteria.0", "function": "words.normalise", "args": ["a\tb"],
                 "outcomes": {"A": {"returns": "a b"}, "B": {"returns": "a\tb"}},
                 "cited": TASK, "evidence": ["words/__init__.py: normalise"]}
    async def answer(message, response_type, params, context):
        return {"choice": "A", "name": "Fixture"}
    async def confirm():
        async with Client(build_server(), elicitation_handler=answer) as client:
            return await client.call_tool("g6_confirm_behaviour", {
                "repo": str(rig.repo), "task": TASK, "candidates": [candidate]})
    result = asyncio.run(confirm())
    assert (result.data if isinstance(result.data, dict) else result.structured_content)["status"] == "confirmed"
    rig.prompt()
    rig.patch()
    reply, assessment = rig.stop()
    if why := proposer.boundary(rig.repo):
        pytest.skip(why)
    assert any(r["code"] == "confirmed_expectation_failed" for r in assessment["reasons"])
    assert assessment["outcome"] == "defect_detected"
    assert reply["decision"] == "block"


def test_retained_reproduction_runs_first_on_a_later_change_and_discloses_once(rig):
    (rig.repo / "test_words.py").write_text(
        "from words import normalise\n\ndef test_tab():\n    assert normalise('a\\tb') == 'a b'\n", encoding="utf-8")
    git(rig.repo, "add", ".")
    git(rig.repo, "commit", "-qm", "baseline regression check")
    rig.prompt()
    rig.patch()
    first, assessment = rig.stop()
    if why := proposer.boundary(rig.repo):
        pytest.skip(why)
    assert outcome_history.read(rig.repo).retained
    assert "G6_LEARNING=off" in (first.get("systemMessage") or first["reason"])
    git(rig.repo, "add", ".")
    git(rig.repo, "commit", "-qm", "first patch")
    rig.prompt()
    (rig.repo / "words" / "__init__.py").write_text(PATCH + "\n# another change\n", encoding="utf-8")
    from g6.harness import verification_search

    searched = []
    original = verification_search.search
    def observe(change, checks, *args, **kwargs):
        searched.append([(one.id, one.file) for one in checks])
        return original(change, checks, *args, **kwargs)
    rig.monkeypatch.setattr(verification_search, "search", observe)
    fresh = {**CHECK, "requirement_id": assessment["requirements"][0]["id"], "intent": "preserve",
             "file": "test_fresh.py", "source": "from words import normalise\n\ndef test_tab():\n    assert normalise('a  b') == 'a b'\n"}
    model = Model({"free_form": {"checks": [fresh]}})
    rig.monkeypatch.setattr(proposer, "default_caller", lambda: model.llm)
    reply, assessment = rig.stop()
    assert searched and all(ident.startswith("retained-") for ident, _ in searched[0])
    # PROPOSED LEAD NOTE 2026-12-06: 34390b25 (the proposer) G6 names and places every proposed check itself
    # (test_g6_proposed_<n>.py, its id g6p-check-<n>), never under the file the model asked for; f19d45da's builder
    # could not run this confined case, so the model's file name was never what the search saw.
    assert any(ident.startswith("g6p-check-") and file.startswith("test_g6_proposed_")
               for batch in searched[1:] for ident, file in batch)
    retained = [a for a in assessment["completion"]["activities"] if a.get("origin") == "retained"]
    assert retained and any(r["on"] == "patch" for r in retained[0]["runs"])
    assert "retained" in assessment["report"].lower()
    assert all(r["status"] != "passed_on_stated_checks" for r in assessment["requirements"])
    assert outcome_history.NOTICE not in (reply.get("systemMessage") or reply["reason"])


@pytest.mark.parametrize("held", ["off", "linked"])
def test_learning_hold_records_and_reuses_nothing_and_is_reported(rig, held):
    if held == "off":
        rig.monkeypatch.setenv("G6_LEARNING", "off")
    else:
        # The protection subsystem's checked hold; no junction or link is created.
        rig.monkeypatch.setattr(session_frame.Frame, "learning_allowed", lambda self: False)
    rig.prompt()
    rig.patch()
    reply, _ = rig.stop()
    assert not outcome_history.read(rig.repo).rows
    assert "learning" in reply["systemMessage"].lower() and "held" in reply["systemMessage"].lower()


def test_two_prompts_with_nothing_observed_deliver_and_record_no_summary(summary_rig):
    rig = summary_rig
    first, second = rig.prompt(), rig.prompt()
    assert "G6's record of this session." not in str(first)
    assert "G6's record of this session." not in str(second)
    events = session_events(rig)
    assert any(e.kind == "turn_open" for e in events), events
    assert set(self_view.self_view(events, clock=lambda: 0.0).not_observed) == set(self_view.INVENTORIES)
    assert not any(e.kind == "self_view" for e in events)


def test_review_checks_reach_the_next_prompt_and_blocking_stop(summary_rig):
    rig = summary_rig
    if why := proposer.boundary(rig.repo):
        pytest.skip(why)  # The premise is a real confined review run, including on Windows.
    rig.prompt()
    rig.patch()
    reply, assessment = rig.stop()
    assert assessment.get("scope", {}).get("checks_run"), assessment
    assert "decision" not in reply, reply
    events = session_events(rig)
    checks = [e for e in events if e.kind == "check_recorded"]
    assert checks, events
    assert any(e.kind == "hook_observed" and e.data["event"] == "stop" for e in events), events
    view = self_view.self_view(events, clock=lambda: 0.0)
    # PROPOSED LEAD NOTE 2026-12-06: 2a0d73ab (open bound Stop and MCP review frames) the Stop's review frame records
    # its competence (unknown, zero samples, without cell inputs) and the slow mode it chose, so control is observed.
    assert any(e.kind == "mode_selected" for e in events), events
    assert set(view.not_observed) == set(self_view.INVENTORIES) - {"checks", "control"}
    prompt_summary = self_view.summary(view)
    result = rig.prompt()
    # PROPOSED LEAD NOTE 2026-12-06: 9258b7af (the task-start hint) a prompt that starts a task carries the hint of
    # which G6 calls may fit, then the session summary (completion_hook._context); f19d45da never ran this confined case.
    assert result.get("hookSpecificOutput", {}).get("additionalContext", "") == hook._hint(TASK) + "\n\n" + prompt_summary

    # Confirm the actual current task through MCP, then let the real Stop policy block.
    task = hook._task(hook.folder(rig.event["session_id"]))["task"]
    from fastmcp import Client
    from g6.mcp import build_server

    candidate = {"requirement_id": loop.REQUIREMENT, "function": "words.normalise", "args": ["a\tb"],
                 "outcomes": {"A": {"returns": "a b"}, "B": {"returns": "a\tb"}},
                 "cited": task, "evidence": ["words/__init__.py: normalise"]}
    async def answer(message, response_type, params, context):
        return {"choice": "A", "name": "Fixture"}
    async def confirm():
        async with Client(build_server(), elicitation_handler=answer) as client:
            return await client.call_tool("g6_confirm_behaviour", {
                "repo": str(rig.repo), "task": task, "candidates": [candidate]})
    confirmed = asyncio.run(confirm())
    assert (confirmed.data if isinstance(confirmed.data, dict) else confirmed.structured_content)["status"] == "confirmed"
    # PROPOSED LEAD NOTE 2026-12-06: 5abdab33 (a new prompt arms a new loop) a Stop spends no review on a patch a review
    # of this session already read (completion_loop.ALREADY_READ), so the agent changes the patch again before it.
    (rig.repo / "words" / "__init__.py").write_text(PATCH + "\n# after the confirmation\n", encoding="utf-8")
    reply, assessment = rig.stop()
    assert any(r["code"] == "confirmed_expectation_failed" for r in assessment["reasons"]), assessment
    assert reply["decision"] == "block"
    events = session_events(rig)
    view = self_view.self_view(events, clock=lambda: 0.0)
    # PROPOSED LEAD NOTE 2026-12-06: 2a0d73ab, as above: each Stop's review frame records its mode, so control is observed.
    assert set(view.not_observed) == set(self_view.INVENTORIES) - {"checks", "control"}
    stop_summary = self_view.summary(view)
    assert reply["reason"].endswith(stop_summary)
    delivered = [e for e in events if e.kind == "self_view" and e.data["delivered"] != "none"]
    assert [(e.data["point"], e.data["delivered"], e.data["summary_chars"]) for e in delivered] == [
        ("prompt", "prompt_context", len(prompt_summary)), ("stop", "stop_reason", len(stop_summary))]
    assert max(len(prompt_summary), len(stop_summary)) <= 600


def test_second_prompt_and_block_deliver_and_record_the_fixed_self_view(summary_rig):
    rig = summary_rig
    rig.prompt()
    observed_patch(rig)
    events = session_events(rig)
    assert any(e.kind == "protected_tool" and e.data["status"] == "observed" for e in events), events
    view = self_view.self_view(events, clock=lambda: 0.0)
    assert set(view.not_observed) == set(self_view.INVENTORIES) - {"tool_use"}
    expected = self_view.summary(view)
    result = rig.prompt()
    text = result.get("hookSpecificOutput", {}).get("additionalContext", "")
    assert text == expected and len(text) <= 600
    # The second prompt may extend the task. Confirm against the actual hook task,
    # through the real MCP dialog, so the real Stop policy has a reproduced defect.
    if why := proposer.boundary(rig.repo):
        pytest.skip(why)  # Only the executable confirmation/Stop needs confinement.
    task = hook._task(hook.folder(rig.event["session_id"]))["task"]
    from fastmcp import Client
    from g6.mcp import build_server

    candidate = {"requirement_id": loop.REQUIREMENT, "function": "words.normalise", "args": ["a\tb"],
                 "outcomes": {"A": {"returns": "a b"}, "B": {"returns": "a\tb"}},
                 "cited": task, "evidence": ["words/__init__.py: normalise"]}
    async def answer(message, response_type, params, context):
        return {"choice": "A", "name": "Fixture"}
    async def confirm():
        async with Client(build_server(), elicitation_handler=answer) as client:
            return await client.call_tool("g6_confirm_behaviour", {
                "repo": str(rig.repo), "task": task, "candidates": [candidate]})
    confirmed = asyncio.run(confirm())
    assert (confirmed.data if isinstance(confirmed.data, dict) else confirmed.structured_content)["status"] == "confirmed"
    reply, assessment = rig.stop()
    assert any(r["code"] == "confirmed_expectation_failed" for r in assessment["reasons"]), assessment
    assert reply["decision"] == "block"
    events = session_events(rig)
    stop_expected = self_view.summary(self_view.self_view(events, clock=lambda: 0.0))
    assert reply["reason"].endswith(stop_expected)
    delivered = [e for e in events if e.kind == "self_view" and e.data["delivered"] != "none"]
    assert len(delivered) == 2
    assert {e.data["delivered"] for e in delivered} == {"prompt_context", "stop_reason"}
    assert {e.data["point"] for e in delivered} == {"prompt", "stop"}
    assert [e.data["summary_chars"] for e in delivered] == [len(expected), len(stop_expected)]
    assert max(len(expected), len(stop_expected)) <= 600


@pytest.mark.parametrize("switch", ["G6_HINTS", "G6_WORKFLOW_RECORD"])
def test_self_view_obeys_prompt_and_record_switches(summary_rig, switch):
    rig = summary_rig
    rig.prompt()
    observed_patch(rig)
    view = self_view.self_view(session_events(rig), clock=lambda: 0.0)
    assert "tool_use" not in view.not_observed
    if switch == "G6_HINTS":
        from g6.core import keys
        rig.monkeypatch.setattr(keys, "read", lambda: {"G6_HINTS": "off"})
    else:
        rig.monkeypatch.setenv(switch, "off")
    assert "G6's record" not in str(rig.prompt())
    assert "G6's record" not in str(rig.prompt())
    assert not any(e.kind == "self_view" for e in session_events(rig))
