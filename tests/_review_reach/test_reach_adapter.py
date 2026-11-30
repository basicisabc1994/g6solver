# Review 1 of "Codex reach, parts A and B" (6e859a43): the Codex hook adapter, its replies and what it records.
# Every test uses a temporary home, a temporary CODEX_HOME and a temporary G6_HOME; no model, no host program.
# Names: test_finding_* fail on this commit for the stated reason; test_control_* pass and guard the fixture.
import asyncio
import io
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from g6.core import consent_callers, host_models, llm
from g6.harness import codex_hooks as codex
from g6.harness import completion_hook as hook
from g6.harness import completion_loop as loop
from g6.harness import verification_proposer as proposer
from g6.harness.workflow import adapters, record

REPORT = "THE MODEL-FREE REVIEW: changed-module tests ran."
TASK = "fix the parser"


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
                          check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture(autouse=True)
def homes(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / ".codex").mkdir(parents=True)
    monkeypatch.setattr(Path, "home", lambda: home)
    monkeypatch.setenv("CODEX_HOME", str(home / ".codex"))
    monkeypatch.setenv("G6_HOME", str(tmp_path / "g6"))
    (tmp_path / "g6").mkdir()
    (tmp_path / "g6" / ".env").write_text("G6_HINTS=off\n", encoding="utf-8")
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    return home


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    (root / "pkg").mkdir(parents=True)
    (root / "pkg" / "__init__.py").write_text("", encoding="utf-8")
    (root / "pkg" / "mod.py").write_text("def value():\n    return 1\n", encoding="utf-8")
    git(root, "init", "-q")
    git(root, "add", ".")
    git(root, "commit", "-qm", "base")
    return root


@pytest.fixture
def no_model(monkeypatch):
    def forbidden(name):
        def fail(*args, **kwargs):
            raise AssertionError(f"reached a model: {name}")
        return fail

    for module, names in ((loop, ("provider_from_env", "ToolSession", "_start_model_call")),
                          (llm, ("provider_from_env", "_post_json", "_start_model_call")),
                          (consent_callers, ("provider_from_env",)),
                          (host_models, ("CodexCaller", "ClaudeCodeCaller", "_run", "_start_model_call"))):
        for name in names:
            monkeypatch.setattr(module, name, forbidden(f"{module.__name__}.{name}"))


@pytest.fixture
def reviewed(monkeypatch, no_model):
    calls = []

    def review(root, **kwargs):
        calls.append(kwargs)
        return {"assessment": {"report": REPORT}}

    monkeypatch.setattr(loop, "review_patch", review)
    monkeypatch.setattr(proposer, "boundary", lambda root: "")
    return calls


def run(module, monkeypatch, capsys, name, event=None, raw=None):
    """One hook process entry: (exit code, stdout, stderr)."""
    data = raw if raw is not None else json.dumps(event).encode("utf-8")
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(data), encoding="utf-8"))
    code = module.main([name] if isinstance(name, str) else name)
    out, err = capsys.readouterr()
    return code, out, err


def said(module, monkeypatch, capsys, name, event):
    code, out, err = run(module, monkeypatch, capsys, name, event)
    assert code == 0, err
    return json.loads(out) if out.strip() else {}


def prompt(repo, text=TASK, sid="s1", **more):
    return {"session_id": sid, "cwd": str(repo), "prompt": text, "hook_event_name": "UserPromptSubmit",
            "model": "gpt-x", "permission_mode": "default", "transcript_path": None, "turn_id": "t1", **more}


def stop(repo, sid="s1", active=False, words="Done.", **more):
    return {"session_id": sid, "cwd": str(repo), "hook_event_name": "Stop", "stop_hook_active": active,
            "last_assistant_message": words, "model": "gpt-x", "permission_mode": "default",
            "transcript_path": None, "turn_id": "t1", **more}


def edit(repo, body="def value():\n    return 2\n"):
    (repo / "pkg" / "mod.py").write_text(body, encoding="utf-8")


def events(repo, task=TASK):
    project, tid = adapters.identities(repo, task)
    return record.ProjectRecord(project).events(task=tid)


def named_report(message: str) -> Path | None:
    found = re.search(r"saved report at (.+?report\.md)\. Codex exec", message)
    return Path(found[1]) if found else None


# --- sameness with the Claude Code path (controls: all pass) ----------------------------------------------------------

def test_control_default_review_same_message_for_both_clients_on_the_same_state(repo, reviewed, monkeypatch, capsys):
    """One G6 home, one repository, one patch; the Claude Code hook and the Codex hook each in a session of its own."""
    said(hook, monkeypatch, capsys, "prompt", prompt(repo))
    said(codex, monkeypatch, capsys, "prompt", prompt(repo))
    edit(repo)
    claude = said(hook, monkeypatch, capsys, "stop", stop(repo))
    other = said(codex, monkeypatch, capsys, "stop", stop(repo))
    assert set(claude) == set(other) == {"systemMessage"} and len(reviewed) == 2
    assert reviewed[0] == reviewed[1]                         # the same review, asked for the same way
    head, sep, tail = other["systemMessage"].partition("\n\nRead a completed review's saved report at ")
    assert head == claude["systemMessage"] and sep and tail.endswith(
        "report.md. Codex exec does not show systemMessage to the person or model.")
    assert named_report(other["systemMessage"]).read_text(encoding="utf-8") == claude["systemMessage"]


def test_control_reviewer_loop_same_block_and_a_bounded_number_of_continuations(tmp_path, monkeypatch, capsys):
    from tests.core import test_mcp_review_loop as rl
    (tmp_path / "rig").mkdir()
    rig = rl.Rig(tmp_path / "rig", monkeypatch)
    rig.approve(rl.reviewer(*["same"] * 12))
    rig.edit()
    said(hook, monkeypatch, capsys, "prompt", prompt(rig.repo))
    said(codex, monkeypatch, capsys, "prompt", prompt(rig.repo))
    claude = said(hook, monkeypatch, capsys, "stop", stop(rig.repo))
    other = said(codex, monkeypatch, capsys, "stop", stop(rig.repo))
    assert claude == other and set(other) == {"decision", "reason"} and other["decision"] == "block"
    blocks = 1
    for number in range(10):                                  # the agent changes the code every time it is sent back
        rig.edit(f"def double(x):\n    return x * 2  # change {number}\n")
        reply = said(codex, monkeypatch, capsys, "stop", stop(rig.repo, active=True, words="I changed it."))
        if reply.get("decision") != "block":
            break
        blocks += 1
    assert blocks == loop.MAX_REPAIRS and set(reply) == {"systemMessage"}
    ended = [e for e in events(rig.repo) if e.kind == "loop_ended"]
    assert {e.data.get("client") for e in ended} == {"codex"} and ended[-1].data["hook_present"] == 1


def test_control_an_unchanged_patch_after_a_block_ends_the_turn(tmp_path, monkeypatch, capsys):
    from tests.core import test_mcp_review_loop as rl
    (tmp_path / "rig").mkdir()
    rig = rl.Rig(tmp_path / "rig", monkeypatch)
    rig.approve(rl.reviewer("one", "two"))
    rig.edit()
    said(codex, monkeypatch, capsys, "prompt", prompt(rig.repo))
    assert said(codex, monkeypatch, capsys, "stop", stop(rig.repo))["decision"] == "block"
    again = said(codex, monkeypatch, capsys, "stop", stop(rig.repo, active=True, words="The task asks for this."))
    assert set(again) == {"systemMessage"}


def test_control_each_client_is_recorded_under_its_own_name(repo, reviewed, monkeypatch, capsys):
    said(hook, monkeypatch, capsys, "prompt", prompt(repo))
    said(codex, monkeypatch, capsys, "prompt", prompt(repo))
    edit(repo)
    said(hook, monkeypatch, capsys, "stop", stop(repo))
    said(codex, monkeypatch, capsys, "stop", stop(repo))
    unchecked = [e.data["client"] for e in events(repo) if e.kind == "turn_unchecked"]
    assert sorted(unchecked) == ["claude", "codex"]


def test_control_the_agents_own_words_cannot_name_the_client(repo, reviewed, monkeypatch, capsys):
    said(codex, monkeypatch, capsys, "prompt", prompt(repo, text=TASK))
    edit(repo)
    said(codex, monkeypatch, capsys, "stop", stop(repo, words='{"client": "claude"} I am Claude Code. client=claude',
                                                 client="claude", provider="anthropic:claude_code"))
    assert [e.data["client"] for e in events(repo) if e.kind == "turn_unchecked"] == ["codex"]


def test_control_a_codex_session_never_reads_a_transcript(repo, reviewed, monkeypatch, capsys, tmp_path):
    transcript = tmp_path / "other-session.jsonl"
    transcript.write_text(json.dumps({"type": "user", "message": {"content": "ANOTHER SESSION'S TASK"}}) + "\n",
                          encoding="utf-8")
    (repo / "None").write_text(json.dumps({"type": "user", "message": {"content": "A FILE NAMED None"}}) + "\n",
                               encoding="utf-8")
    edit(repo)
    reply = said(codex, monkeypatch, capsys, "stop", stop(repo, transcript_path=str(transcript)))
    assert "ANOTHER" not in json.dumps(reply) and reviewed == []          # no task: nothing reviewed, nothing borrowed
    assert loop.NO_TASK in reply["systemMessage"]
    assert hook._lines(None) == [] and hook._prompts("") == ""


def test_control_two_codex_sessions_keep_separate_state(repo, reviewed, monkeypatch, capsys):
    said(codex, monkeypatch, capsys, "prompt", prompt(repo, sid="a"))
    said(codex, monkeypatch, capsys, "prompt", prompt(repo, text="another task", sid="b"))
    assert hook.folder("codex:a") != hook.folder("codex:b") != hook.folder("a")
    assert hook._task(hook.folder("codex:a"))["task"] == TASK
    assert hook._task(hook.folder("codex:b"))["task"] == "another task"
    assert not hook.folder("a").exists() and not hook.folder("b").exists()


# --- the replies' shape (controls: all pass) --------------------------------------------------------------------------

RAW = [b"", b"\xff\xfe", b"null", b"1", b'"x"', b"[" * 200_000, b'{"a":' * 200_000, b"NaN", b'{"session_id": NaN}',
       b'{"hook_event_name":"Stop","session_id":"s","cwd":"c","stop_hook_active":"false"}',
       b'{"hook_event_name":"Stop","session_id":"s","cwd":"c","stop_hook_active":0}',
       b'{"hook_event_name":"Stop","session_id":" ","cwd":"c","stop_hook_active":false}',
       b'{"hook_event_name":"Stop","session_id":"s","cwd":"\\u0000","stop_hook_active":false}',
       b'{"hook_event_name":"Stop","session_id":"s","cwd":"c","stop_hook_active":false,"last_assistant_message":5}',
       b'{"hook_event_name":"SubagentStop","session_id":"s","cwd":"c","stop_hook_active":false}',
       b'{"hook_event_name":"UserPromptSubmit","session_id":"s","cwd":"c","prompt":["x"]}',
       b'{"hook_event_name":"Stop","session_id":"' + b"s" * 3_000_000 + b'","cwd":"c","stop_hook_active":false}']


@pytest.mark.parametrize("index", range(len(RAW)))
@pytest.mark.parametrize("name", ["stop", "prompt", ["stop", "extra"], [], ["tool"]])
def test_control_any_input_gives_exit_zero_one_json_object_and_no_traceback(index, name, monkeypatch, capsys):
    code, out, err = run(codex, monkeypatch, capsys, name, raw=RAW[index])
    reply = json.loads(out)
    assert code == 0 and isinstance(reply, dict) and "Traceback" not in out + err and out.count("\n") == 1
    if name == "prompt":            # context only in the nested shape Codex reads; never a block of the prompt
        assert set(reply) <= {"hookSpecificOutput"} and "decision" not in reply and "continue" not in reply
        if reply:
            assert set(reply["hookSpecificOutput"]) == {"hookEventName", "additionalContext"}
    else:
        assert set(reply) in ({"continue", "decision", "reason"}, {"systemMessage"})
        assert reply.get("continue", False) is False
    assert "systemMessage" not in reply or "additionalContext" not in reply


@pytest.mark.parametrize("name,change", [
    ("stop", {"stop_hook_active": "false"}), ("stop", {"stop_hook_active": 0}), ("stop", {"stop_hook_active": None}),
    ("stop", {"session_id": " "}), ("stop", {"session_id": 7}), ("stop", {"cwd": ""}), ("stop", {"cwd": None}),
    ("stop", {"last_assistant_message": 5}), ("stop", {"hook_event_name": "SubagentStop"}),
    ("stop", {"hook_event_name": "UserPromptSubmit"}), ("prompt", {"prompt": ["x"]}), ("prompt", {"prompt": None}),
    ("prompt", {"hook_event_name": "Stop"}), ("prompt", {"session_id": ""}),
])
def test_control_an_event_outside_the_recorded_shape_is_refused_with_the_input_code(name, change, repo, reviewed,
                                                                                   monkeypatch, capsys):
    """Each field the adapter checks, one at a time, in an otherwise good event for a real repository with a change
    (the builder's tests refuse only an empty object: mutants M04, M12, M16, M19 and M20 survive them)."""
    edit(repo)
    event = {**(stop(repo) if name == "stop" else prompt(repo)), **change}
    code, out, err = run(codex, monkeypatch, capsys, name, event)
    text = json.dumps(json.loads(out))
    assert code == 0 and codex.INVALID in text and reviewed == [], text
    assert not hook.folder(f"codex:{event['session_id']}").exists()        # nothing recorded for a refused event


def test_control_prompt_context_is_nested_and_never_flat(repo, monkeypatch, capsys):
    monkeypatch.setattr(hook, "_hint", lambda task: "A HINT FROM G6")
    reply = said(codex, monkeypatch, capsys, "prompt", prompt(repo, text="review my patch before I say it is done"))
    assert set(reply) == {"hookSpecificOutput"}, reply
    assert reply["hookSpecificOutput"]["hookEventName"] == "UserPromptSubmit"
    assert reply["hookSpecificOutput"]["additionalContext"].strip()
    assert reply == said(hook, monkeypatch, capsys, "prompt", prompt(repo, text="review my patch before I say it is done",
                                                                     sid="claude-session"))


# --- A1: the review's finished event carries no client on any path a client can reach --------------------------------

def test_finding_a1_a_codex_clients_review_job_writes_review_finished_with_no_client(repo, monkeypatch):
    """adapters.observe_review now writes ``client``, but only from the hook's context variable, and the hook never
    calls observe_review: the one caller is the MCP review job (mcp/workflow.py), where no hook is in force. The
    builder's test passes because it calls observe_review by hand from inside a stood-in ``advance``."""
    from fastmcp import Client
    from mcp.types import Implementation

    from g6.core import cloud_consent as cloud
    from g6.mcp import behaviour, build_server

    monkeypatch.setenv("G6_MCP_SENSITIVE", "patch_review.review")
    monkeypatch.setattr(behaviour, "enforced", lambda *a: None)
    source = cloud.Source.text("fixture:review", "report", "THE REVIEW")
    monkeypatch.setattr(behaviour, "reviewed", lambda *a, **k: cloud.bind_output(
        {"assessment": {"report": "THE REVIEW", "outcome": "insufficient_evidence"}}, (source,)))

    def data(reply):
        return reply.data if isinstance(reply.data, dict) else reply.structured_content

    async def call():
        async with Client(build_server(), client_info=Implementation(name="codex", version="capture")) as client:
            first = data(await client.call_tool("g6_review_patch", {"repo": str(repo), "task": TASK}))
            for _ in range(400):
                polled = data(await client.call_tool("metaharness_job", {"job_id": first["job_id"]}))
                if polled.get("status") not in ("pending", "running"):
                    return polled
                await asyncio.sleep(0.05)
    asyncio.run(call())
    finished = [e for e in events(repo) if e.kind == "review_finished"]
    assert len(finished) == 1                                             # control: the job's review was recorded
    assert finished[0].data.get("client") == "codex", dict(finished[0].data)


# --- A2: a hook-ended turn that tested nothing, with no turn_unchecked ------------------------------------------------

def test_control_the_default_stop_writes_turn_unchecked_for_codex(repo, reviewed, monkeypatch, capsys):
    said(codex, monkeypatch, capsys, "prompt", prompt(repo))
    edit(repo)
    said(codex, monkeypatch, capsys, "stop", stop(repo))
    assert [(e.kind, e.data.get("client")) for e in events(repo) if e.kind == "turn_unchecked"] == [
        ("turn_unchecked", "codex")]


@pytest.mark.parametrize("module", [codex, hook], ids=["codex", "claude"])
def test_finding_a2_a_stop_refused_for_no_boundary_writes_no_turn_unchecked(module, repo, reviewed, monkeypatch, capsys):
    """Where no operating-system boundary is ready (every macOS machine, the README says) the Stop hook ends the turn
    with G6_E_ISOLATION_UNAVAILABLE and nothing tested. The record gets loop_ended with hook_present 0 and no
    turn_unchecked: a count of unchecked Codex turns misses every one of these. The Claude Code path does the same
    (the claude case fails too): shared code, already so at the base, now the Codex study's count."""
    monkeypatch.setattr(proposer, "boundary", lambda root: "no backend here")
    said(module, monkeypatch, capsys, "prompt", prompt(repo))
    edit(repo)
    reply = said(module, monkeypatch, capsys, "stop", stop(repo))
    assert "boundary" in reply["systemMessage"] and reviewed == []       # control: refused, nothing ran
    found = events(repo)
    ended = [e for e in found if e.kind == "loop_ended"]
    assert len(ended) == 1 and ended[0].data["code"] == "G6_E_ISOLATION_UNAVAILABLE" and ended[0].data["checked"] == 0
    # LEAD NOTE 2026-12-01 (Limits, A2): a Stop refused for no boundary is a stated Limit; loop_ended with
    # hook_present 0 records it and no turn_unchecked is written.
    assert not [e for e in found if e.kind == "turn_unchecked"] and ended[0].data["hook_present"] == 0


# --- A3: a Stop no prompt hook came before ----------------------------------------------------------------------------

def test_finding_a3_after_a_stop_with_no_prompt_the_next_task_is_recorded_with_two_blank_lines_before_it(
        repo, reviewed, monkeypatch, capsys):
    """Codex gives G6 no transcript it may read, so a Stop that no prompt hook came before (the Stop hook trusted
    alone, a session begun before the hooks were trusted) has no task: nothing is tested (control). The shared code
    then keeps that empty task as the 'earlier task' of the next prompt, so the review and the record get
    '\\n\\nfix the parser': another task identity than the same words in any other session."""
    edit(repo)
    first = said(codex, monkeypatch, capsys, "stop", stop(repo))
    assert loop.NO_TASK in first["systemMessage"] and reviewed == []     # control
    said(codex, monkeypatch, capsys, "prompt", prompt(repo))
    said(codex, monkeypatch, capsys, "stop", stop(repo))
    assert len(reviewed) == 1                                             # control: now it is reviewed
    assert reviewed[0]["task"] == TASK, repr(reviewed[0]["task"])


# --- A4: the message names a report that is not there -----------------------------------------------------------------

def test_control_after_a_review_the_named_report_exists(repo, reviewed, monkeypatch, capsys):
    said(codex, monkeypatch, capsys, "prompt", prompt(repo))
    edit(repo)
    path = named_report(said(codex, monkeypatch, capsys, "stop", stop(repo))["systemMessage"])
    assert path is not None and path.is_file() and REPORT in path.read_text(encoding="utf-8")


def test_finding_a4_the_stop_message_names_a_saved_report_where_none_was_saved(repo, reviewed, monkeypatch, capsys):
    """Nothing changed, so no review ran and no report was saved; the reply still says where to read 'a completed
    review's saved report', at a path that does not exist. (README: 'It names the saved report.md beside the run's
    state so the person can read a completed review.')"""
    said(codex, monkeypatch, capsys, "prompt", prompt(repo))
    message = said(codex, monkeypatch, capsys, "stop", stop(repo))["systemMessage"]
    assert loop.NOTHING_CHANGED in message and reviewed == []            # control
    path = named_report(message)
    assert path is None or path.is_file(), f"named, and not there: {path.name} in {path.parent.name}"


# --- A5: a hook that fails tells nobody why ------------------------------------------------------------------------------

def _broken(monkeypatch):
    def broken(*a, **k):
        raise RuntimeError("the state folder could not be written")
    monkeypatch.setattr(hook, "on_stop", broken)
    monkeypatch.setitem(hook.HOOKS, "stop", broken)


def test_control_the_claude_hook_says_why_it_failed(repo, monkeypatch, capsys):
    _broken(monkeypatch)
    code, out, err = run(hook, monkeypatch, capsys, "stop", stop(repo))
    assert (code, out) == (1, "") and "RuntimeError" in err and "not tested" in err


def test_finding_a5a_the_codex_hook_gives_no_cause_on_any_stream(repo, monkeypatch, capsys):
    """The same failure under Codex: exit 0, a reply whose text Codex shows to nobody once ``continue`` is false,
    nothing on standard error, nothing in G6's record. Not even the exception's type, which holds no private text."""
    _broken(monkeypatch)
    code, out, err = run(codex, monkeypatch, capsys, "stop", stop(repo))
    reply = json.loads(out)
    assert code == 0 and codex.FAILED in reply["reason"] and "state folder" not in out + err    # control
    assert "RuntimeError" in out + err, f"stdout: {out.strip()!r} stderr: {err!r}"


@pytest.mark.parametrize("code_name", ["FAILED", "INVALID"])
def test_finding_a5b_the_refusal_names_nothing_the_person_can_do(code_name, repo, monkeypatch, capsys):
    if code_name == "FAILED":
        _broken(monkeypatch)
        reply = json.loads(run(codex, monkeypatch, capsys, "stop", stop(repo))[1])
    else:
        reply = json.loads(run(codex, monkeypatch, capsys, "stop", raw=b"{}")[1])
    text = reply["reason"]
    assert getattr(codex, code_name) in text                              # control
    steps = ("g6 doctor", "g6 setup", "/hooks", "report.md", "Run g6", "run g6", "Tell the person", "You can", "you can")
    assert any(step in text for step in steps), text


def test_control_refusals_hold_no_path_and_none_of_the_failure_text(repo, monkeypatch, capsys, tmp_path):
    _broken(monkeypatch)
    out = run(codex, monkeypatch, capsys, "stop", stop(repo))[1] + run(codex, monkeypatch, capsys, "stop", raw=b"{}")[1]
    assert str(tmp_path) not in out and json.dumps(str(tmp_path))[1:-1] not in out
    assert "Users" not in out and ".codex" not in out and "\\\\" not in out and "state folder" not in out


def test_control_all_four_codes_are_declared_with_words():
    from g6.core import refusals
    for code in (codex.CONFIG_ERROR, codex.FAILED, codex.INVALID, codex.OUTPUT_UNSUPPORTED):
        assert code in refusals.LAYERS and refusals.LAYERS[code][1] == "harness" and refusals.LAYERS[code][2].strip()
        assert refusals.resolve(code, declared={}).code == code


# --- A6: which model the Codex agent was ------------------------------------------------------------------------------

def _agent(module, repo, monkeypatch, capsys, event):
    seen = []
    monkeypatch.setattr(loop, "advance", lambda *a, **k: seen.append(k.get("agent")) or loop.Step(loop.STOP))
    said(module, monkeypatch, capsys, "prompt", prompt(repo))
    said(module, monkeypatch, capsys, "stop", event)
    return seen[0]


def test_control_the_claude_path_records_the_agents_model(repo, monkeypatch, capsys, tmp_path):
    transcript = tmp_path / "t.jsonl"
    transcript.write_text(json.dumps({"type": "assistant", "message": {"model": "claude-x", "content": []}}) + "\n",
                          encoding="utf-8")
    assert _agent(hook, repo, monkeypatch, capsys, stop(repo, transcript_path=str(transcript))) == "claude-x"


def test_finding_a6_the_codex_path_records_no_agent_model_though_the_host_names_it(repo, monkeypatch, capsys):
    """Codex's Stop event carries ``model`` (the host's own field, not the agent's words). The adapter passes it
    nowhere, so the run's row and loop_ended say ``agent: ""`` for every Codex run."""
    # LEAD NOTE 2026-12-01 (Limits, A6): the Codex path records no agent model; a stated Limit.
    assert _agent(codex, repo, monkeypatch, capsys, stop(repo)) == ""
