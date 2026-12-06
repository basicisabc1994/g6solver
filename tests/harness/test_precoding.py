# SPDX-License-Identifier: Apache-2.0
"""The pre-coding requirement inventory, reached through the prompt hook (W2 tests 1 to 3). The model is a scripted
caller; the record, the session frame, the hook and the repository are real."""
from __future__ import annotations

import ast
import hashlib
import inspect
import json
from pathlib import Path

import pytest

from g6.core.llm import FakeLLM
from g6.harness import completion_hook as hook, completion_loop as loop, precoding, premortem_store
from g6.harness import session_frame, verification_proposer
from g6.mcp import mission
from tests.harness.test_completion_hook import git, prompt

TASK = "Make parse accept an empty string"
MOD = '''def parse(text):
    return text.split()


def _private(text):
    return text


limit = 1
limit = 2

if limit:
    def conditional():
        return 1
'''
FIRST = {"requirements": [
    {"text": "parse returns an empty list for an empty string", "module": "pkg.mod", "symbol": "parse",
     "predicate": "parse('') == []", "literals": [""], "quotes": ["empty string"],
     "alternatives": ["parse returns None for an empty string"], "defeaters": ["parse('') raises"]},
    {"text": "parse keeps splitting on whitespace", "kind": "preserve", "module": "pkg.mod", "symbol": "limit"}],
    "hypotheses": [{"failure_mode": "example_only", "text": "only the empty string is handled", "requirement": 0},
                   {"failure_mode": "regression", "text": "splitting changes"}],
    "questions": ["Should None be accepted too?"]}


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "g6"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    root = tmp_path / "repo"
    (root / "pkg").mkdir(parents=True)
    (root / "pkg" / "__init__.py").write_text("", encoding="utf-8")
    (root / "pkg" / "mod.py").write_text(MOD, encoding="utf-8", newline="\n")
    git(root, "init", "-q")
    git(root, "add", ".")
    git(root, "commit", "-qm", "base")
    monkeypatch.setattr(loop, "prepare", lambda *args: "")       # no scout runs at these prompts
    return root


def direct(repo, task=TASK, *, starting=True, session="s1"):
    """``at_prompt`` as the hook calls it, under the session's frame, without the rest of the hook."""
    asked = {"repo": str(repo), "task": task, "base": git(repo, "rev-parse", "HEAD")}
    frame = session_frame.bind(session, repo, task, asked["base"], client="claude_code", phase="precoding")
    assert frame is not None
    with session_frame.use(frame):
        return precoding.at_prompt(asked, task, starting=starting), sorted(frame._events(), key=lambda e: e.data["seq"])


def scripted(monkeypatch, *replies):
    """The model the prompt asks: each request gets the next reply; a request past the last one fails the test."""
    left = list(replies)
    model = FakeLLM(lambda system, user: json.dumps(left.pop(0)) if not isinstance(left[0], Exception)
                    else (_ for _ in ()).throw(left.pop(0)))
    monkeypatch.setattr(verification_proposer, "default_caller", lambda: model)
    return model


def session_events(session="s1"):
    asked = hook._task(hook.folder(session))
    frame = hook._frame({"session_id": session, "cwd": asked["repo"]}, asked, phase="precoding")
    assert frame is not None
    return sorted(frame._events(), key=lambda e: e.data["seq"])


def of(events, kind):
    return [e for e in events if e.kind == kind]


def context(reply: dict) -> str:
    return reply.get("hookSpecificOutput", {}).get("additionalContext", "")


def test_a_bare_task_gets_a_typed_proposed_criterion_before_the_context_and_before_any_edit(repo, monkeypatch):
    # The fail-first condition: the premortem's own reading of a bare task holds no success criterion at all.
    assert mission.premortem_body(repo, TASK)["contract"].success_criteria == []
    model = scripted(monkeypatch, FIRST)
    said = context(hook.on_prompt(prompt(repo, TASK)))
    assert "parse returns an empty list for an empty string" in said and "proposed goal" in said
    assert "not an oracle" in said and len(said) < 6_000
    # One request, about the task's text alone: nothing of the repository is in it.
    assert len(model.calls) == 1 and TASK in model.calls[0][1] and "return text.split()" not in model.calls[0][1]
    events = session_events()
    (head,) = of(events, "requirement_inventory")
    assert head.data["status"] == "complete" and head.data["count"] == 2
    assert head.data["first_edit_observed"] is False and "first_edit_index" not in head.data
    assert not of(events, "edit_observed")
    sent = [e for e in of(events, "request_observed") if e.data["purpose"] == "intent" and e.data["stage"] == "sent"]
    assert len(sent) == 1 and head.data["model_receipt_event"] == sent[0].event_id
    rows = of(events, "intent_requirement")
    assert [r.data["source"] for r in rows] == ["inferred", "inferred"] and all(r.data["valid"] for r in rows)
    assert all(r.data["inventory_event"] == head.event_id and r.data["seq"] > head.data["seq"] for r in rows)
    assert rows[0].data["alternatives"] == 1 and rows[0].data["defeaters"] == 1
    risks = of(events, "plan_risk")
    assert [(r.data["failure_mode"], r.data["status"]) for r in risks] == [("example_only", "predicted"),
                                                                           ("regression", "unbound")]
    assert risks[0].data["requirement_sha256"] == rows[0].data["requirement_sha256"]
    assert precoding.precoding_count(events) == 2
    # The typed criterion is an immutable artifact named by its own digest, and a proposal for the Stop review.
    kept = hook.folder("s1") / "precoding" / (head.data["inventory_sha256"] + ".json")
    assert hashlib.sha256(kept.read_bytes()).hexdigest() == head.data["inventory_sha256"]
    body = json.loads(kept.read_bytes())
    assert body["requirements"][0]["text"] == "parse returns an empty list for an empty string"
    assert body["requirements"][0]["source"] == "inferred" and body["requirements"][0]["quotes"] == ["empty string"]
    proposal = premortem_store.load(repo, TASK)
    assert isinstance(proposal, premortem_store.ProposalIntent)
    assert proposal.success_criteria == ["parse returns an empty list for an empty string"]
    assert proposal.non_goals == ["parse keeps splitting on whitespace"]
    # No event carries the requirement's words: digests and counts only.
    assert "empty list" not in json.dumps([e.data for e in events])


def test_the_stop_review_admits_the_saved_proposal_for_the_calling_clients_own_provider(repo, monkeypatch):
    from g6.harness.completion_defaults import client_scope

    scripted(monkeypatch, FIRST)
    direct(repo)
    omitted: list[dict] = []
    with client_scope("anthropic:claude_code", str(repo), TASK):      # as the Stop hook loads it
        found = premortem_store.load(repo, TASK, provider="anthropic:claude_code", disclosures=omitted)
    assert omitted == [] and isinstance(found, premortem_store.ProposalIntent)
    assert found.success_criteria == ["parse returns an empty list for an empty string"]


def test_switched_off_no_model_is_asked_and_nothing_is_listed(repo, monkeypatch):
    monkeypatch.setenv("G6_PRECODING", "off")
    model = scripted(monkeypatch, FIRST)
    said, events = direct(repo)
    assert said == "" and model.calls == [] and not of(events, "requirement_inventory")
    assert premortem_store.load(repo, TASK) is None


def test_hints_off_keeps_the_inventory_and_delivers_nothing(repo, monkeypatch, tmp_path):
    (tmp_path / "g6").mkdir(exist_ok=True)
    (tmp_path / "g6" / ".env").write_text("G6_HINTS=off\n", encoding="utf-8")
    scripted(monkeypatch, FIRST)
    assert hook.on_prompt(prompt(repo, TASK)) == {}
    assert of(session_events(), "requirement_inventory")[0].data["count"] == 2


def test_no_reply_leaves_the_prompt_as_it_was(repo, monkeypatch):
    model = scripted(monkeypatch, RuntimeError("the model is down"))
    said, events = direct(repo)
    assert said == "" and len(model.calls) == 1        # no second request, no retry
    (head,) = of(events, "requirement_inventory")
    assert head.data["status"] == "unavailable" and head.data["count"] == 0
    # A replayed prompt of the same task asks nothing again.
    assert direct(repo)[0] == "" and len(model.calls) == 1


def test_a_reply_past_the_caps_is_cut_and_says_partial(repo, monkeypatch):
    many = {"requirements": [{"text": f"requirement number {n}", "alternatives": list("abcde")} for n in range(15)],
            "hypotheses": [{"failure_mode": "other", "text": f"way {n}"} for n in range(9)]}
    scripted(monkeypatch, many)
    said, events = direct(repo)
    (head,) = of(events, "requirement_inventory")
    assert head.data["status"] == "partial" and head.data["count"] == precoding.MAX_REQUIREMENTS == 12
    assert len(of(events, "plan_risk")) == precoding.MAX_HYPOTHESES == 6
    assert all(r.data["alternatives"] == precoding.MAX_ALTERNATIVES for r in of(events, "intent_requirement"))
    assert "This list is partial" in said and len(said) <= precoding.MAX_CONTEXT_CHARS
    kept = hook.folder("s1") / "precoding" / (head.data["inventory_sha256"] + ".json")
    assert kept.stat().st_size <= precoding.MAX_INVENTORY_BYTES


def test_repeated_prompts_keep_the_earliest_versions_and_post_edit_additions_are_not_precoding(repo, monkeypatch):
    second = {"requirements": [
        {"text": "Parse returns an empty list for an empty string.", "defeaters": ["a later wording"]},
        {"text": "parse accepts None and returns an empty list"}], "hypotheses": [], "questions": []}
    model = scripted(monkeypatch, FIRST, second)
    hook.on_prompt(prompt(repo, TASK))
    first_events = session_events()
    (first,) = of(first_events, "requirement_inventory")
    folder = hook.folder("s1") / "precoding"
    first_file = folder / (first.data["inventory_sha256"] + ".json")
    first_bytes = first_file.read_bytes()
    # The agent edits, then the person adds to the task before the loop has begun.
    (repo / "pkg" / "mod.py").write_text(MOD + "\n\ndef added():\n    return 0\n", encoding="utf-8", newline="\n")
    said = context(hook.on_prompt(prompt(repo, "Also accept None")))
    assert len(model.calls) == 2 and "Also accept None" in model.calls[1][1]
    events = session_events()
    heads = of(events, "requirement_inventory")
    assert len(heads) == 2 and heads[0].event_id == first.event_id
    later = heads[1]
    # The earliest inventory is never rewritten; the later one supersedes it and repeats its items exactly.
    assert first_file.read_bytes() == first_bytes
    body = json.loads((folder / (later.data["inventory_sha256"] + ".json")).read_bytes())
    assert body["supersedes"] == first.data["inventory_sha256"]
    assert body["requirements"][:2] == json.loads(first_bytes)["requirements"]
    assert [row["text"] for row in body["requirements"]][2:] == ["parse accepts None and returns an empty list"]
    assert body["requirements"][0]["defeaters"] == ["parse('') raises"]          # not the later wording's
    assert "parse accepts None" in said and "parse returns an empty list for an empty string" in said
    # Post-edit: recorded as such, and its addition is no pre-coding requirement.
    assert later.data["first_edit_observed"] is True and later.data["first_edit_index"] == 1
    rows = [r for r in of(events, "intent_requirement") if r.data["inventory_event"] == later.event_id]
    earliest = [r.event_id for r in of(first_events, "intent_requirement")]
    assert [r.data.get("duplicate_of_event") for r in rows] == [*earliest, None]
    assert precoding.precoding_count(events) == 2 == precoding.precoding_count(first_events)
    # Overwriting fails: a kept file is opened only to create it, and changed bytes are not read back as an inventory.
    assert precoding.store(hook.folder("s1"), first_bytes) == first.data["inventory_sha256"]
    assert first_file.read_bytes() == first_bytes
    first_file.write_bytes(first_bytes.replace(b"empty list", b"EMPTY LIST"))
    assert precoding.read(hook.folder("s1"), first.data["inventory_sha256"]) is None


def test_a_malicious_predicate_stays_parsed_data_and_unresolved_or_shadowed_names_never_link(repo, monkeypatch,
                                                                                            tmp_path):
    mark = tmp_path / "ran.txt"
    attack = f"open({str(mark)!r}, 'w').write('ran') or __import__('os').system('echo ran')"
    reply = {"requirements": [
        {"text": "the attack predicate is only parsed", "predicate": attack, "module": "pkg.mod", "symbol": "parse"},
        {"text": "a statement is no predicate", "predicate": "import os", "module": "pkg.mod", "symbol": "limit"},
        {"text": "a private name", "module": "pkg.mod", "symbol": "_private"},
        {"text": "a conditional name", "module": "pkg.mod", "symbol": "conditional"},
        {"text": "a name the base does not have", "module": "pkg.mod", "symbol": "added"},
        {"text": "a module outside the repository", "module": "os", "symbol": "system"},
        {"text": "a bare name with no module", "symbol": "parse"}]}
    (repo / "pkg" / "mod.py").write_text(MOD + "\n\ndef added():\n    return 0\n", encoding="utf-8", newline="\n")
    scripted(monkeypatch, reply)
    said, events = direct(repo)
    assert not mark.exists() and "the attack predicate is only parsed" in said
    rows = of(events, "intent_requirement")
    assert len(rows) == 7
    tree = ast.parse(attack, mode="eval")
    assert rows[0].data["predicate_ast_sha256"] == hashlib.sha256(ast.dump(tree).encode("utf-8")).hexdigest()
    assert rows[0].data["valid"] is True and "binding_sha256" in rows[0].data       # pkg.mod.parse: one public def
    assert rows[1].data["valid"] is False and "predicate_ast_sha256" not in rows[1].data
    # Shadowed (bound twice), private, conditional, absent at the base, outside the repository, name only: unknown.
    assert all("binding_sha256" not in row.data for row in rows[1:])
    body = precoding.read(hook.folder("s1"), of(events, "requirement_inventory")[0].data["inventory_sha256"])
    assert [row["binding"] for row in body["requirements"]] == ["linked", *["unknown"] * 6]
    assert body["requirements"][0]["predicate"] == attack           # kept as text, in the artifact only
    # The module that reads replies never evaluates, executes or compiles anything.
    called = {node.func.id for node in ast.walk(ast.parse(inspect.getsource(precoding)))
              if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)}
    assert not called & {"eval", "exec", "compile", "__import__"}
    assert precoding.predicate_digest("x" * 2_000) is None and precoding.predicate_digest("f(") is None


def test_the_same_requirement_in_other_words_of_case_and_spacing_is_one_identity():
    one = precoding.requirement_id("requirement", "Parse returns   an empty list.")
    assert one == precoding.requirement_id("requirement", "parse returns an empty list")
    assert one != precoding.requirement_id("preserve", "parse returns an empty list")


def test_the_intent_request_is_refused_a_second_send(monkeypatch):
    """One request for a prompt: the stage's own meter refuses another, whatever the caller does."""
    model = FakeLLM(lambda system, user: "not json")
    data, activity = verification_proposer.Proposer.intent(TASK, llm=model, seconds=45.0)
    assert data is None and len(model.calls) == 1 and activity["result"] == "failed"
    assert activity["model_calls"] == 1


@pytest.mark.usefixtures("declared_mcp_grants")
def test_premortem_tool_reply_is_unchanged_by_the_shared_body(repo):
    """``g6_premortem`` over MCP: the body the hook shares gives the tool the reply it always gave."""
    import asyncio

    from fastmcp import Client

    from g6.mcp import build_server
    from tests.core.test_mcp_mission import data

    async def call():
        async with Client(build_server()) as client:
            return data(await client.call_tool("g6_premortem", {"repo": str(repo), "task": TASK}))

    reply = asyncio.run(call())
    assert reply["ok"], reply
    assert reply["completion_state"] == "qualified-draft" and reply["model_calls"] == 0
    found = mission.premortem_body(Path(repo), TASK)
    # PROPOSED LEAD NOTE 2026-12-06: 5b53f70a (intent lane) puts candidate behaviours after the intent's own items and
    # the behaviour question first; the body's own part of the tool's reply is unchanged, and stated here exactly.
    from g6.harness.verification_search import MAX_QUESTIONS

    question = [reply["question"]["text"]] if reply["question"] else []
    assert reply["intent_standard"] == found["standard"] == reply["standard"][:len(found["standard"])]
    assert reply["questions"] == list(dict.fromkeys([*question, *found["questions"]]))[:MAX_QUESTIONS]
    assert reply["hypotheses"] == found["hypotheses"] and reply["intent"]["success_criteria"] == []
