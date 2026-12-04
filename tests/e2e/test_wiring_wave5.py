"""Wave 5 through Stop and MCP. No provider transport or model request is allowed."""
# ruff: noqa: F811
from __future__ import annotations

import asyncio
import json

import pytest

from g6.harness import completion_hook as hook, outcome_history, session_frame
from tests.e2e.test_stop_hook_learning_intent import rig, session_events  # noqa: F401
from tests.e2e.test_stop_hook_review_wiring import BASE, PATCH, TASK, git

pytestmark = pytest.mark.usefixtures("declared_mcp_grants")


def literal_probe(rig):
    """An unchanged base docstring supplies a literal even when existing tests ran."""
    doc = '    """Example.\n\n    >>> normalise("a  b")\n    \'a b\'\n    """\n'
    def source(body):
        return body.replace("def normalise(value):\n", "def normalise(value):\n" + doc)
    path = rig.repo / "words" / "__init__.py"
    path.write_text(source(BASE), encoding="utf-8")
    git(rig.repo, "add", ".")
    git(rig.repo, "commit", "-qm", "literal example")
    rig.patch = lambda: path.write_text(source(PATCH), encoding="utf-8")


@pytest.fixture(autouse=True)
def no_models(monkeypatch):
    from g6.core import model_calls
    monkeypatch.setenv("G6_DISABLE_LLM", "1")
    monkeypatch.delenv("G6_W1_MODEL_FREE_PROBES", raising=False)
    monkeypatch.delenv("G6_W1_REVIEW", raising=False)
    def forbidden(*args, **kwargs):
        pytest.fail("wave 5 sent a model request")
    monkeypatch.setattr(model_calls, "note_model_call", forbidden)


@pytest.mark.parametrize("off", [False, True])
def test_stop_default_probes_and_person_report(rig, monkeypatch, off):
    from g6.harness import model_free_probes
    stage, seen = model_free_probes.stage, []
    def observe(*args, **kwargs):
        result = stage(*args, **kwargs)
        seen.append((kwargs.get("session_folder"), result))
        return result
    monkeypatch.setattr(model_free_probes, "stage", observe)
    literal_probe(rig)
    if off:
        monkeypatch.setenv("G6_W1_MODEL_FREE_PROBES", "off")
    rig.prompt()
    rig.patch()
    _, assessment = rig.stop()
    notes = assessment.get("completion", {}).get("probe_notes")
    if off:
        assert not notes
    else:
        assert notes is not None, assessment
        assert isinstance(notes["count"], int)
        session = hook.current(rig.event["session_id"], hook._task(hook.folder(rig.event["session_id"])))
        assert seen and seen[-1][0] == session, seen
        assert list(session.glob("model_free_probes/*/report.md")), json.dumps({
            "not_reached": seen[-1][1].not_reached, "decisions": seen[-1][1].decisions})


def review_call(repo, requirements):
    from fastmcp import Client
    from g6.mcp import build_server
    from tests.core.test_mcp_mission import data, finished
    async def run():
        async with Client(build_server()) as client:
            job = data(await client.call_tool("g6_review_patch", {
                "repo": str(repo), "task": TASK, "requirements": requirements, "search": {"propose": False}}))
            short = await finished(client, job)
            full = await finished(client, job, detail="full")
            return short, full
    return asyncio.run(run())


def test_mcp_follow_up_reaches_compact_reply_and_report_without_deciding(rig, monkeypatch):
    from g6.harness import resolution
    monkeypatch.setenv("G6_MCP_SENSITIVE", "patch_review.review")
    rig.prompt()
    rig.patch()
    requirements = [{"id": "R", "text": "All whitespace inputs are normalised", "checks": []}]
    short, full = review_call(rig.repo, requirements)
    assessment = full["assessment"]
    calls = assessment["completion"].get("follow_up", [])
    assert calls and calls[0]["cheapest_check"]["tool"] == "g6_review_patch"
    assert {"action": "Inspect the full follow-up call before running it.", "tool": "g6_review_patch",
            "requirement": "R", "follow_up_index": 0} in short["assessment"]["next_actions"]
    # LEAD NOTE 2026-12-05 (ruling C3 of review 1): the entries wave 5 adds carry no repository or caller text. The
    # older "<id>: <reason>; suggested: <test>" action (patch_review._reply, present at a6cb3dfd) still quotes the
    # requirement; that is a known limit of 0.4.0, not this wave's, so only the follow-up entries are checked here.
    added = [a for a in short["assessment"]["next_actions"] if isinstance(a, dict) and "follow_up_index" in a]
    assert added and requirements[0]["text"] not in json.dumps(added)
    assert calls[0]["cheapest_check"]["arguments"]["requirements"][0]["text"] == requirements[0]["text"]
    assert "g6_review_patch" in assessment["report"]
    monkeypatch.setattr(resolution, "build", lambda *a, **k: [])
    _, without = review_call(rig.repo, requirements)
    assert assessment["outcome"] == without["assessment"]["outcome"]


@pytest.mark.parametrize("bound", [True, False])
def test_derived_quote_is_recorded_only_in_bound_stop(rig, monkeypatch, bound):
    literal_probe(rig)
    rig.prompt()
    rig.patch()
    if not bound:
        monkeypatch.setattr(session_frame, "current", lambda: None)
    rig.stop()
    quotes = [e for e in session_events(rig) if e.kind == "source_checked"]
    assert bool(quotes) is bound
    assert all(e.data["match"] is True for e in quotes)


def test_mcp_probe_count_and_recovered_review_frame(rig, monkeypatch):
    literal_probe(rig)
    rig.prompt()
    rig.patch()
    monkeypatch.setenv("G6_MCP_SENSITIVE", "patch_review.review")
    short, full = review_call(rig.repo, [])
    assert "count" in short["assessment"]["completion"]["probe_notes"]
    assert full["assessment"]["completion"]["probe_notes"]["held_for_person"] is True
    assert not list(hook.folder(rig.event["session_id"]).glob("**/model_free_probes/*/report.md"))
    assert any(e.kind == "review_invoked" and e.data["trigger"] == "mcp" for e in session_events(rig))


def test_stop_opens_slow_review_and_preserves_decided_fields(rig, monkeypatch):
    rig.prompt()
    rig.patch()
    _, assessment = rig.stop()
    events = session_events(rig)
    assert any(e.kind == "mode_selected" and e.data["mode"] == "slow" for e in events)
    assert any(e.kind == "review_invoked" for e in events)
    assert len([e for e in events if e.kind == "budget_snapshot"]) >= 2
    monkeypatch.setattr(session_frame, "current", lambda: None)
    _, absent = rig.stop()
    for key in ("outcome", "requirements", "reasons"):
        assert assessment[key] == absent[key]


def history_call(repo, action="list", handler=None):
    from fastmcp import Client
    from g6.mcp import build_server
    async def run():
        async with Client(build_server(), elicitation_handler=handler) as client:
            reply = await client.call_tool("g6_learning_history", {"repo": str(repo), "action": action})
            result = reply.data if isinstance(reply.data, dict) else reply.structured_content
            from g6.invariants import check_envelope
            assert check_envelope(result) == []
            return result
    return asyncio.run(run())


@pytest.mark.parametrize("answer", ["accept", "decline", "cancel", "unavailable", "changed"])
def test_history_list_and_dialog_bound_forget_after_stop(rig, answer, monkeypatch):
    # LEAD NOTE 2026-12-04 (0.4.0 wave 5): a source checkout is a linked install, so G6 holds learning there
    # (owner ruling 2026-11-30: learning hold on linked or hard-linked installs). This test is about the history
    # a person can list and erase after learning recorded something, not the hold, so learning is allowed here
    # as in tests/harness/test_learning_history.py; every other assertion stays as written.
    monkeypatch.setattr(outcome_history, "learning_reason", lambda **kw: "")
    rig.prompt()
    rig.patch()
    _, assessment = rig.stop()
    # LEAD NOTE 2026-12-04: history rows come only from checks G6 ran confined. Where no operating-system
    # boundary can confine this run (Windows, outside a granted folder), nothing runs and nothing is recorded;
    # skip with the boundary's reason, as the sibling Stop e2e files do. Linux CI runs it under bubblewrap.
    from g6.harness import verification_proposer as proposer
    if why := proposer.boundary(rig.repo):
        pytest.skip(why)
    listed = history_call(rig.repo)
    repository = outcome_history.repository_id(rig.repo)
    assert listed["row_count"] > 0, json.dumps({"listed": listed, "expected_repository": repository,
        "expected_store_exists": bool(repository and outcome_history.store_path(repository).is_file()),
        "learning": assessment.get("completion", {}).get("learning"),
        "activities": assessment.get("completion", {}).get("activities"),
        "runs": assessment.get("scope", {}).get("checks_run"),
        "skipped": assessment.get("scope", {}).get("checks_skipped")}, default=str)
    assert not {"source", "check", "rows", "retained"} & listed.keys()
    # LEAD NOTE 2026-12-04: G6_LEARNING=off is a setting only the person may use, so the agent-facing reply
    # withholds it (core.agent_guidance.WITHHELD_STEP), as every MCP reply does for person-only commands.
    from g6.core.agent_guidance import WITHHELD_STEP
    assert listed["off_switch"] == WITHHELD_STEP
    before = outcome_history.fingerprint(repository)
    async def respond(message, response_type, params, context):
        assert str(listed["row_count"]) in message
        if answer == "changed":
            # A real extra ledger entry during the dialog must invalidate the erase.
            from g6.core.ledger import ChainLedger, digest
            row = {"dialog_race": True}
            ChainLedger(outcome_history.store_path(repository)).append(outcome_history.KIND, digest(row), row)
        if answer in ("accept", "changed"):
            return {"value": "Fixture"}
        from fastmcp.client.elicitation import ElicitResult
        return ElicitResult(action=answer)
    result = history_call(rig.repo, "forget", None if answer == "unavailable" else respond)
    after = history_call(rig.repo)
    if answer == "accept":
        assert result["status"] == "forgotten" and after["row_count"] == 0
        rig.prompt()
        (rig.repo / "words" / "__init__.py").write_text(PATCH + "\n# next review\n", encoding="utf-8")
        reply, assessment = rig.stop()
        # Learning needs its checked frame on the next record, just as Stop supplies.
        assert outcome_history.store_path(repository).exists()
        assert "g6_learning_history" in str(reply) + str(assessment)
    else:
        assert result["ok"] is False
        assert after["row_count"] == listed["row_count"] + (answer == "changed")
        if answer != "changed":
            assert outcome_history.fingerprint(repository) == before
