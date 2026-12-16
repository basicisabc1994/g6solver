# SPDX-License-Identifier: Apache-2.0
"""The Claude Code hooks that drive the completion loop, and the plugin that carries them. ``advance`` is a stand-in here
(``test_completion_loop`` tests it), so nothing runs but the hooks, and no model is called."""
from __future__ import annotations

import io
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

import g6
from g6.cli.setup import SERVER_ARGS
from g6.harness import completion_hook as hook
from g6.harness import completion_loop as loop
from g6.core import cloud_consent as cloud
from tests.s16r3.test_retained_files import write_completed_state

ROOT = Path(__file__).resolve().parents[2]
PLUGIN = ROOT / "plugins" / "g6"
# BUILDER NOTE (0.5.0 typed, deferral 8): the loop now reads its state as a typed record, and a settled run that does not
# say how it ended, or a review that does not name its verdict, file and results, is an unreadable record (no clean
# review). These tests' synthetic ended run was {"done": True, "reviews": [{"patch": "the digest"}]}; it is now a whole
# one, as the loop writes it. What each test asserts is unchanged.
ENDED = {"done": True, "code": "", "ending": "clean",
         "reviews": [{"verdict": "none", "file": "test_critic.py", "patch": "the digest", "results": {}}]}
STATUS = ("Beta. Individual capabilities have been tested; general application-level improvements have not yet "
          "been established.")


def git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
                          check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "g6"))
    # These tests pin what the loop itself says at a prompt; the task-start hint is off here and tested on its own
    # (the hint tests take this line out).
    (tmp_path / "g6").mkdir()
    (tmp_path / "g6" / ".env").write_text("G6_HINTS=off\n", encoding="utf-8")
    root = tmp_path / "repo"
    (root / "pkg").mkdir(parents=True)
    (root / "pkg" / "mod.py").write_text("x = 1\n", encoding="utf-8")
    git(root, "init", "-q")
    git(root, "add", ".")
    git(root, "commit", "-qm", "base")
    return root


def hooked(monkeypatch, capsys, name: str, event: dict) -> tuple[int, str, str]:
    """``name``'s hook on ``event``, read as Claude Code writes it: UTF-8 on standard input, whatever the console's code."""
    stdin = io.TextIOWrapper(io.BytesIO(json.dumps(event, ensure_ascii=False).encode("utf-8")), encoding="ascii")
    monkeypatch.setattr(sys, "stdin", stdin)
    code = hook.main([name])
    out, err = capsys.readouterr()
    return code, out, err


def prompt(repo: Path, text: str = "fix the parser", session: str = "s1", cwd: Path | None = None) -> dict:
    return {"session_id": session, "cwd": str(cwd or repo), "prompt": text, "hook_event_name": "UserPromptSubmit"}


def stop(repo: Path, session: str = "s1") -> dict:
    return {"session_id": session, "cwd": str(repo), "hook_event_name": "Stop", "stop_hook_active": False}


def recorded(session: str = "s1") -> dict:
    return json.loads((hook.folder(session) / "task.json").read_text(encoding="utf-8"))


def test_the_first_prompt_is_the_task_and_head_then_the_base(repo, monkeypatch, capsys):
    code, out, _ = hooked(monkeypatch, capsys, "prompt", prompt(repo, "fix the parser: é"))
    assert (code, out) == (0, "")      # anything printed here would be added to the agent's context
    assert recorded() == {"repo": str(repo.resolve()), "task": "fix the parser: é", "base": git(repo, "rev-parse", "HEAD")}


def test_prompts_before_the_loop_starts_add_to_the_task_and_never_move_the_base(repo, monkeypatch, capsys):
    hooked(monkeypatch, capsys, "prompt", prompt(repo, "look at the parser"))
    before = recorded()
    (repo / "new.txt").write_text("n", encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "later")
    hooked(monkeypatch, capsys, "prompt", prompt(repo, "now fix its bug"))
    assert recorded() == {**before, "task": "look at the parser\n\nnow fix its bug"}


def test_once_the_loop_has_begun_testing_a_prompt_changes_nothing(repo, monkeypatch, capsys):
    hooked(monkeypatch, capsys, "prompt", prompt(repo, "the task"))
    before = recorded()
    write_completed_state(hook.folder('s1') / 'state.json', {'started': 1})
    hooked(monkeypatch, capsys, "prompt", prompt(repo, "thanks"))
    # LEAD NOTE 2026-12-08 (follow-up repair 2, ruling 5): only a same-prompt retry skips accumulation, started run or
    # not, so a different prompt joins the unfinished task; the repository and base stay as recorded.
    assert recorded() == {**before, 'task': "the task\n\nthanks"}


def test_the_first_prompt_runs_the_scouts_and_the_agent_starts_with_what_they_found(repo, monkeypatch, capsys):
    calls = []

    def prepare(repo_path, task, base, session):
        calls.append((repo_path, task, base, session))
        return "WHAT THE AGENT READS FIRST"

    monkeypatch.setattr(loop, "prepare", prepare)
    code, out, _ = hooked(monkeypatch, capsys, "prompt", prompt(repo, "fix it"))
    assert code == 0
    assert json.loads(out) == {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit",
                                                      "additionalContext": "WHAT THE AGENT READS FIRST"}}
    assert calls == [(str(repo.resolve()), "fix it", git(repo, "rev-parse", "HEAD"), hook.folder("s1"))]
    hooked(monkeypatch, capsys, "prompt", prompt(repo, "and more"))
    assert len(calls) == 1      # the first task's scouts only


def test_scouts_with_nothing_to_say_leave_the_prompt_alone(repo, monkeypatch, capsys):
    monkeypatch.setattr(loop, "prepare", lambda *args: "")
    assert hooked(monkeypatch, capsys, "prompt", prompt(repo))[:2] == (0, "")


def test_a_failure_before_the_fix_never_holds_the_agents_turn_and_the_task_is_kept(repo, monkeypatch, capsys):
    def prepare(*args):
        raise RuntimeError("the scouts broke")

    monkeypatch.setattr(loop, "prepare", prepare)
    code, out, err = hooked(monkeypatch, capsys, "prompt", prompt(repo, "fix it"))
    assert (code, out) == (1, "") and "the scouts broke" in err      # exit 2 would block the prompt, and this never does
    assert recorded()["task"] == "fix it"


def test_a_task_whose_prompt_was_missed_is_read_from_the_transcript_at_the_stop(repo, monkeypatch, capsys, tmp_path):
    lines = [{"type": "user", "message": {"role": "user", "content": "fix the parser"}},
             {"type": "assistant", "message": {"content": [{"type": "text", "text": "not the person"}]}},
             {"type": "user", "isMeta": True, "message": {"content": "not the person either"}},
             {"type": "user", "message": {"content": [{"type": "tool_result", "content": "a tool's output"}]}},
             {"type": "user", "message": {"content": [{"type": "text", "text": "and the lexer"}]}}]
    transcript = tmp_path / "t.jsonl"
    transcript.write_text("\n".join(json.dumps(line) for line in lines) + "\nnot json\n", encoding="utf-8")
    calls = advance_says(monkeypatch, loop.Step(loop.STOP, "THE REPORT"))
    code, out, _ = hooked(monkeypatch, capsys, "stop", {**stop(repo), "transcript_path": str(transcript)})
    assert code == 0 and json.loads(out) == {"systemMessage": "THE REPORT"}
    assert calls[0][1] == "fix the parser\n\nand the lexer" and calls[0][2] == git(repo, "rev-parse", "HEAD")


def test_a_transcript_that_cannot_be_read_leaves_no_task_for_the_loop_to_report(repo, monkeypatch, capsys):
    calls = advance_says(monkeypatch, loop.Step(loop.STOP))
    hooked(monkeypatch, capsys, "stop", {**stop(repo), "transcript_path": str(repo / "absent.jsonl")})
    assert calls[0][1] == ""


def test_a_session_started_in_a_subfolder_is_the_repositorys(repo, monkeypatch, capsys):
    hooked(monkeypatch, capsys, "prompt", prompt(repo, cwd=repo / "pkg"))
    assert recorded()["repo"] == str(repo.resolve())


@pytest.mark.parametrize("session", ["s1", "../../outside", "a/b", "C:\\x"])
def test_a_sessions_folder_is_always_inside_gs_own(repo, session):
    assert hook.folder(session).parent == hook.folder("other").parent


def test_outside_a_repository_nothing_is_recorded(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "g6"))
    (tmp_path / "plain").mkdir()
    code, out, _ = hooked(monkeypatch, capsys, "prompt", prompt(tmp_path / "plain"))
    assert (code, out) == (0, "")
    assert not (hook.folder("s1") / "task.json").exists()


def test_a_repository_with_no_commit_records_nothing(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "g6"))
    (tmp_path / "empty").mkdir()
    git(tmp_path / "empty", "init", "-q")
    assert hooked(monkeypatch, capsys, "prompt", prompt(tmp_path / "empty"))[0] == 0
    assert not (hook.folder("s1") / "task.json").exists()


def hints_on(repo: Path) -> None:
    (repo.parent / "g6" / ".env").unlink()


def context_of(out: str) -> str:
    return json.loads(out)["hookSpecificOutput"]["additionalContext"] if out else ""


def test_a_task_starts_with_a_short_hint_that_never_repeats_the_prompt(repo, monkeypatch, capsys):
    from g6.core import selector

    hints_on(repo)
    # LEAD NOTE (rc040 tipfix): wave 2 (bc07b0fe) adds a one-time review-consent notice to the first prompt;
    # it has its own tests, so this test observes the hint alone.
    monkeypatch.setattr("g6.harness.completion_defaults.prompt_notice", lambda *a: "")
    monkeypatch.setattr(loop, "prepare", lambda *args: "")
    asked = "rename zqxsecretcustomer in the billing module before I say it is done"
    code, out, _ = hooked(monkeypatch, capsys, "prompt", prompt(repo, asked))
    said = context_of(out)
    assert code == 0 and said == selector.hint(asked)
    assert 0 < len(said.split()) <= 60 and "g6_select" in said
    assert "zqxsecretcustomer" not in said and "billing" not in said


def test_the_hint_comes_once_per_task(repo, monkeypatch, capsys):
    hints_on(repo)
    monkeypatch.setattr(loop, "prepare", lambda *args: "")
    assert context_of(hooked(monkeypatch, capsys, "prompt", prompt(repo, "fix the parser"))[1])
    assert hooked(monkeypatch, capsys, "prompt", prompt(repo, "and the lexer"))[:2] == (0, "")
    write_completed_state(hook.folder('s1') / 'state.json', ENDED)
    (repo / "new.txt").write_text("n", encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "later")
    assert context_of(hooked(monkeypatch, capsys, "prompt", prompt(repo, "now a new task"))[1])   # a new loop's task
    assert hooked(monkeypatch, capsys, "prompt", prompt(repo, "and more"))[:2] == (0, "")


def test_the_hint_follows_what_the_scouts_found(repo, monkeypatch, capsys):
    from g6.core import selector

    hints_on(repo)
    # LEAD NOTE (rc040 tipfix): wave 2 (bc07b0fe) adds a one-time review-consent notice to the first prompt;
    # it has its own tests, so this test observes the hint alone.
    monkeypatch.setattr("g6.harness.completion_defaults.prompt_notice", lambda *a: "")
    monkeypatch.setattr(loop, "prepare", lambda *args: "WHAT THE AGENT READS FIRST")
    said = context_of(hooked(monkeypatch, capsys, "prompt", prompt(repo, "fix it"))[1])
    assert said == "WHAT THE AGENT READS FIRST\n\n" + selector.hint("fix it")


@pytest.mark.parametrize("line", ["G6_HINTS=off", "G6_HINTS=OFF", "G6_HINTS = off "])
def test_the_person_turns_the_hint_off_in_their_key_file(repo, monkeypatch, capsys, line):
    (repo.parent / "g6" / ".env").write_text(line + "\n", encoding="utf-8")
    monkeypatch.setattr(loop, "prepare", lambda *args: "")
    monkeypatch.setenv("G6_HINTS", "on")          # an agent's environment is not the person's choice
    assert hooked(monkeypatch, capsys, "prompt", prompt(repo))[:2] == (0, "")


def test_a_hint_that_fails_never_holds_the_prompt(repo, monkeypatch, capsys):
    from g6.core import selector

    hints_on(repo)
    # LEAD NOTE (rc040 tipfix): wave 2 (bc07b0fe) adds a one-time review-consent notice to the first prompt;
    # it has its own tests, so this test observes the hint alone.
    monkeypatch.setattr("g6.harness.completion_defaults.prompt_notice", lambda *a: "")
    monkeypatch.setattr(loop, "prepare", lambda *args: "SCOUTS")

    def broken(prompt):
        raise RuntimeError("no corpus")
    monkeypatch.setattr(selector, "hint", broken)
    code, out, _ = hooked(monkeypatch, capsys, "prompt", prompt(repo))
    assert code == 0 and context_of(out) == "SCOUTS"


def test_a_key_file_that_cannot_be_read_never_holds_the_prompt(repo, monkeypatch, capsys):
    from g6.core import keys

    hints_on(repo)
    monkeypatch.setattr(loop, "prepare", lambda *args: "SCOUTS")

    read = keys.get

    def unreadable(name, *args, **kwargs):     # the hint's own read of the key file fails
        if name == hook.HINTS_LINE:
            raise PermissionError("the key file is locked")
        return read(name, *args, **kwargs)
    monkeypatch.setattr(keys, "get", unreadable)
    code, out, _ = hooked(monkeypatch, capsys, "prompt", prompt(repo))
    assert code == 0 and context_of(out) == "SCOUTS"         # no hint, and the loop's own context as it was


def advance_says(monkeypatch, step) -> list:
    calls = []

    def advance(repo, task, base, session, said="", agent=""):
        calls.append((repo, task, base, session))
        if isinstance(step, Exception):
            raise step
        return step

    monkeypatch.setattr(loop, "advance", advance)
    return calls


def test_stop_outside_a_repository_runs_nothing_and_says_so_in_one_line(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "g6"))
    (tmp_path / "plain").mkdir()
    calls = advance_says(monkeypatch, loop.Step(loop.STOP))
    code, out, _ = hooked(monkeypatch, capsys, "stop", stop(tmp_path / "plain"))
    said = json.loads(out)["systemMessage"]
    assert code == 0 and "did not run" in said and "git repository" in said and "\n" not in said
    assert not calls


def test_stop_blocks_the_turn_with_the_repair_text(repo, monkeypatch, capsys):
    hooked(monkeypatch, capsys, "prompt", prompt(repo))
    calls = advance_says(monkeypatch, loop.Step(loop.CONTINUE, "repair this: é"))
    code, out, _ = hooked(monkeypatch, capsys, "stop", stop(repo))
    assert code == 0
    assert json.loads(out) == {"decision": "block", "reason": "repair this: é"}
    assert calls == [(str(repo.resolve()), "fix the parser", git(repo, "rev-parse", "HEAD"), hook.folder("s1"))]


def said_to_the_loop(monkeypatch) -> list:
    """What each stop hook hands the loop as the agent's words."""
    words = []

    def advance(repo, task, base, session, said="", agent=""):
        words.append(said)
        return loop.Step(loop.STOP)

    monkeypatch.setattr(loop, "advance", advance)
    return words


def test_the_agents_last_words_go_to_the_loop_from_the_hooks_own_field(repo, monkeypatch, capsys):
    hooked(monkeypatch, capsys, "prompt", prompt(repo))
    words = said_to_the_loop(monkeypatch)
    hooked(monkeypatch, capsys, "stop", {**stop(repo), "last_assistant_message": "The reviewer is wrong: é."})
    assert words == ["The reviewer is wrong: é."]


def test_with_no_such_field_the_agents_last_words_come_from_the_transcript(repo, monkeypatch, capsys, tmp_path):
    lines = [{"type": "assistant", "message": {"content": [{"type": "text", "text": "the first thing it said"}]}},
             {"type": "user", "message": {"content": "not the agent"}},
             {"type": "assistant", "message": {"content": [{"type": "text", "text": "the last thing"},
                                                           {"type": "text", "text": "it said"}]}},
             {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Edit"}]}}]
    transcript = tmp_path / "t.jsonl"
    transcript.write_text("\n".join(json.dumps(line) for line in lines) + "\nnot json\n", encoding="utf-8")
    hooked(monkeypatch, capsys, "prompt", prompt(repo))
    words = said_to_the_loop(monkeypatch)
    hooked(monkeypatch, capsys, "stop", {**stop(repo), "transcript_path": str(transcript)})
    assert words == ["the last thing\nit said"]


@pytest.mark.parametrize("more", [{}, {"transcript_path": "absent.jsonl"}, {"last_assistant_message": "   "}])
def test_a_stop_that_gives_no_words_gives_the_loop_none(repo, monkeypatch, capsys, more):
    hooked(monkeypatch, capsys, "prompt", prompt(repo))
    words = said_to_the_loop(monkeypatch)
    hooked(monkeypatch, capsys, "stop", {**stop(repo), **more})
    assert words == [""]


def test_when_the_stop_rule_fires_the_turn_ends_and_the_report_is_shown(repo, monkeypatch, capsys):
    hooked(monkeypatch, capsys, "prompt", prompt(repo))
    advance_says(monkeypatch, loop.Step(loop.STOP, "THE REPORT"))
    code, out, _ = hooked(monkeypatch, capsys, "stop", stop(repo))
    assert code == 0
    assert json.loads(out) == {"systemMessage": "THE REPORT"}


def test_a_stop_that_found_another_step_running_ends_the_turn_and_says_so(repo, monkeypatch, capsys):
    hooked(monkeypatch, capsys, "prompt", prompt(repo))
    advance_says(monkeypatch, loop.Step(loop.WAIT, loop.ALREADY_RUNNING, loop.BUSY))
    code, out, _ = hooked(monkeypatch, capsys, "stop", stop(repo))
    assert code == 0 and json.loads(out) == {"systemMessage": loop.ALREADY_RUNNING}


def test_a_stop_with_a_line_and_no_report_shows_the_line(repo, monkeypatch, capsys):
    hooked(monkeypatch, capsys, "prompt", prompt(repo))
    advance_says(monkeypatch, loop.Step(loop.STOP, note="WHAT DID NOT RUN, AND WHY"))
    code, out, _ = hooked(monkeypatch, capsys, "stop", stop(repo))
    assert code == 0 and json.loads(out) == {"systemMessage": "WHAT DID NOT RUN, AND WHY"}


def test_a_report_is_shown_before_any_line(repo, monkeypatch, capsys):
    hooked(monkeypatch, capsys, "prompt", prompt(repo))
    advance_says(monkeypatch, loop.Step(loop.STOP, "THE REPORT", note="A LINE"))
    assert json.loads(hooked(monkeypatch, capsys, "stop", stop(repo))[1]) == {"systemMessage": "THE REPORT"}


def test_a_prompt_after_a_loop_ended_records_the_new_task_and_base_and_a_run_of_its_own(repo, monkeypatch, capsys):
    hooked(monkeypatch, capsys, "prompt", prompt(repo, "the task"))
    first = recorded()
    write_completed_state(hook.folder('s1') / 'state.json', ENDED)
    (repo / "new.txt").write_text("n", encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "later")
    code, out, _ = hooked(monkeypatch, capsys, "prompt", prompt(repo, "the next task"))
    assert (code, out) == (0, "")
    assert recorded() == {**first, "task": "the next task", "base": git(repo, "rev-parse", "HEAD"), "run": 1}
    run = hook.current("s1", recorded())
    assert run != hook.folder("s1") and run.parent == hook.folder("s1").parent
    state = json.loads((run / "state.json").read_text(encoding="utf-8"))
    assert cloud.UNKNOWN in loop.source_refs(state)  # the synthetic earlier run supplied no origin receipt
    assert {key: value for key, value in state.items() if key != 'consent_sources'} == {}  # another base


def test_a_prompt_that_cannot_get_its_turn_changes_nothing_and_says_so(repo, monkeypatch, capsys):
    hooked(monkeypatch, capsys, "prompt", prompt(repo, "the task"))
    before = recorded()
    monkeypatch.setattr(hook, "PROMPT_WAIT", 0.05)
    with hook._one_prompt(hook.folder("s1")):
        code, out, err = hooked(monkeypatch, capsys, "prompt", prompt(repo, "and more"))
    # LEAD NOTE 2026-12-08 (lim-stop follow-up 3, ruling A as narrowed by repair 1's ruling 2): a hook that
    # cannot get its turn before doing any durable work, the prompt turn included, returns the ordinary reply
    # saying this step did nothing (exit 0, which also lets the prompt go ahead) instead of exit 1 with a stderr
    # line; that nothing recorded changes is unchanged. A refusal at a later lock, after durable work, keeps the
    # reply that work prepared (tests/harness/test_completion_delivery_fu3_repair1.py).
    assert (code, json.loads(out)) == (0, {"systemMessage": loop.ALREADY_RUNNING})
    assert recorded() == before


def test_a_prompt_on_the_same_base_keeps_what_the_ended_loop_read(repo, monkeypatch, capsys):
    hooked(monkeypatch, capsys, "prompt", prompt(repo, "the task"))
    write_completed_state(hook.folder('s1') / 'state.json', ENDED)
    hooked(monkeypatch, capsys, "prompt", prompt(repo, "thanks"))
    run = hook.current("s1", recorded())
    state = json.loads((run / "state.json").read_text(encoding="utf-8"))
    assert cloud.UNKNOWN in loop.source_refs(state)
    assert {key: value for key, value in state.items() if key != 'consent_sources'} == {"reviewed": "the digest"}

def test_with_nothing_to_say_the_turn_just_ends(repo, monkeypatch, capsys):
    hooked(monkeypatch, capsys, "prompt", prompt(repo))
    advance_says(monkeypatch, loop.Step(loop.STOP))
    assert hooked(monkeypatch, capsys, "stop", stop(repo))[:2] == (0, "")


def test_a_failure_of_the_loop_never_holds_the_turn(repo, monkeypatch, capsys):
    hooked(monkeypatch, capsys, "prompt", prompt(repo))
    advance_says(monkeypatch, RuntimeError("it broke"))
    code, out, err = hooked(monkeypatch, capsys, "stop", stop(repo))
    assert (code, out) == (1, "")      # any exit but 2 ends the turn, and Claude Code shows the first line
    assert "it broke" in err.splitlines()[0] and "not tested" in err.splitlines()[0]


def test_unreadable_input_never_holds_the_turn(monkeypatch, capsys):
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(b"not json")))
    code = hook.main(["stop"])
    assert code == 1 and capsys.readouterr().out == ""


def test_inside_a_scout_session_the_hooks_do_nothing(repo, monkeypatch, capsys):
    monkeypatch.setenv(loop.CHILD, "1")
    calls = advance_says(monkeypatch, loop.Step(loop.CONTINUE, "no"))
    assert hooked(monkeypatch, capsys, "prompt", prompt(repo))[:2] == (0, "")
    assert hooked(monkeypatch, capsys, "stop", stop(repo))[:2] == (0, "")
    assert not calls and not (hook.folder("s1") / "task.json").exists()


def test_the_hook_runs_as_claude_code_starts_it(repo, tmp_path):
    """Its own process, from the repository's folder, with a module there named like one G6 imports: -P keeps it off."""
    (repo / "json.py").write_text("raise SystemExit('the project replaced a module in the hook')\n", encoding="utf-8")
    [[command]] = [[one["hooks"][0]] for one in hooks()["Stop"]]
    event = json.dumps({"session_id": "fresh", "cwd": str(repo)})
    env = {**subprocess.os.environ, "G6_HOME": str(tmp_path / "g6"), "PYTHONPATH": str(ROOT / "src")}
    got = subprocess.run([sys.executable, *command["args"]], input=event, capture_output=True, text=True, cwd=repo, env=env,
                         timeout=60)
    assert got.returncode == 0, got.stderr
    assert "did not run" in json.loads(got.stdout)["systemMessage"]      # json.py is a change, and no task was seen


def plugin_json(*parts: str) -> dict:
    return json.loads(PLUGIN.joinpath(*parts).read_text(encoding="utf-8"))


def hooks() -> dict:
    return plugin_json("hooks", "hooks.json")["hooks"]


def completion_hooks(event: str) -> list[dict]:
    return [entry for entry in hooks()[event]
            if any("g6.harness.completion_hook" in one.get("args", []) for one in entry["hooks"])]


def test_the_manifest_names_the_plugin_and_this_version():
    manifest = plugin_json(".claude-plugin", "plugin.json")
    assert manifest["name"] == "g6" and manifest["version"] == g6.__version__
    assert manifest["author"] == {"name": "The G6 authors"} and manifest["license"] == "Apache-2.0"


def test_the_repository_is_a_marketplace_for_the_plugin():
    market = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
    [entry] = market["plugins"]
    assert entry["name"] == "g6" and entry["source"] == "./plugins/g6"
    assert (ROOT / entry["source"] / ".claude-plugin" / "plugin.json").is_file()
    assert market["owner"]["name"]


def test_the_hooks_are_exec_form_with_no_shell_so_they_read_the_same_on_windows_and_linux():
    events = hooks()
    assert set(events) == {"UserPromptSubmit", "Stop", "PostToolUse"}
    prompt = [one for entry in events["UserPromptSubmit"] for one in entry["hooks"]]
    assert [one["args"][2] for one in prompt] == ["g6.harness.completion_hook", "g6._allowance.hook"]
    assert prompt[1]["command"] == "python" and prompt[1]["args"] == ["-P", "-m", "g6._allowance.hook"]
    assert prompt[1]["timeout"] <= 2
    [after] = events["PostToolUse"]
    assert re.fullmatch(after["matcher"], "mcp__g6__g6_select") and not re.fullmatch(after["matcher"], "Bash")
    for event, name in (("UserPromptSubmit", "prompt"), ("Stop", "stop"), ("PostToolUse", "tool")):
        [[one]] = [entry["hooks"] for entry in completion_hooks(event)]
        assert (one["type"], one["command"]) == ("command", "python")
        assert one["args"] == ["-P", "-m", "g6.harness.completion_hook", name]
        assert name in hook.HOOKS


def test_the_stop_hooks_timeout_leaves_room_for_what_follows_the_scouts():
    """A hook that times out loses its report, so the last scout's end, the critic and the review must fit, with 15
    minutes for the probes' runs."""
    [[one]] = [entry["hooks"] for entry in completion_hooks("Stop")]
    assert one["timeout"] >= loop.STOP_S + 60
    assert loop.STOP_S >= loop.SCOUTS_S + loop.CRITIC_SECONDS + loop.REVIEW_S + 300


def test_the_prompt_hooks_timeout_outlasts_the_scouts_window():
    [[one]] = [entry["hooks"] for entry in completion_hooks("UserPromptSubmit")]
    assert one["timeout"] >= loop.SCOUTS_S + 60


def test_the_server_starts_as_g6_setup_registers_it():
    server = plugin_json(".mcp.json")["mcpServers"]["g6"]
    assert server["command"] == "python" and tuple(server["args"]) == SERVER_ARGS


def test_installing_the_plugin_allows_no_sensitive_operation_and_the_docs_say_how_to():
    assert "G6_MCP_SENSITIVE" not in PLUGIN.joinpath(".mcp.json").read_text(encoding="utf-8")
    assert "env" not in plugin_json(".mcp.json")["mcpServers"]["g6"]
    text = " ".join((PLUGIN / "README.md").read_text(encoding="utf-8").split())
    assert "installing the plugin allows nothing" in text
    assert "G6_MCP_SENSITIVE=patch_review.review" in text and "g6 setup --client claude --allow patch_review.review" in text


@pytest.mark.parametrize("name", ["README.md", "skills/completion-loop/SKILL.md"])
def test_the_docs_say_which_loop_has_measurements_behind_it(name):
    text = " ".join((PLUGIN / name).read_text(encoding="utf-8").split())
    assert "G6_LOOP_SCOUTS=before_fix" in text
    assert "the configuration with measurements behind it" in text and "a different, cheaper loop" in text


@pytest.mark.parametrize("name", ["README.md", "skills/completion-loop/SKILL.md"])
def test_the_docs_say_the_review_loop_has_training_measurements_only(name):
    text = " ".join((PLUGIN / name).read_text(encoding="utf-8").split())
    assert "G6_LOOP_CRITIC=codex" in text and "G6_LOOP_MODE=scouts" in text
    assert "measured on seven training bugs only" in text
    assert "not evidence the work is right, only that this reviewer found no failure it could show" in text


def test_the_docs_say_how_the_loop_differs_from_what_was_measured():
    text = " ".join((PLUGIN / "README.md").read_text(encoding="utf-8").split())
    assert "receives a text pack with no tools" in text and "The measured reviewer read a folder" in text
    assert "The Stop hook replays the rounds" in text
    assert "It has no measurement on a bug kept out of training" in text


def test_the_docs_name_the_tool_a_client_without_the_hook_calls():
    text = " ".join((PLUGIN / "README.md").read_text(encoding="utf-8").split())
    assert "`g6_review_until_clean`" in text and "`metaharness_job`" in text


def test_a_prompt_hook_says_nothing_of_scouts_where_none_may_run():
    [[one]] = [entry["hooks"] for entry in completion_hooks("UserPromptSubmit")]
    assert "scout" not in one["statusMessage"].lower()      # it shows at every prompt, and by default none runs there


def test_the_skill_can_be_found_and_says_what_a_repair_message_is():
    text = (PLUGIN / "skills" / "completion-loop" / "SKILL.md").read_text(encoding="utf-8")
    head = text.split("---", 2)[1]
    assert re.search(r"^name: completion-loop$", head, re.M) and re.search(r"^description: .{40,}", head, re.M)
    assert "one careful reader's view" in text


@pytest.mark.parametrize("line", [
    "a convenience, not a security boundary",
    "by accident or habit",
    "not against code running as the same user",
    STATUS,
])
def test_the_docs_state_the_limits_plainly(line):
    assert " ".join((PLUGIN / "README.md").read_text(encoding="utf-8").split()).count(line) >= 1


def test_the_plugins_text_makes_no_claim_it_may_not_and_names_no_private_path():
    # The shipped using-g6 skill is G6's own, byte for byte (tests/skills/test_plugin_skill.py): it names the state
    # `verified` to say never to claim it, and its word rules are tested where it is written (tests/skills/).
    shipped = PLUGIN / "skills" / "using-g6"
    for path in [*PLUGIN.rglob("*"), ROOT / ".claude-plugin" / "marketplace.json"]:
        if path.is_file():
            text = path.read_text(encoding="utf-8").lower()
            if shipped in path.parents:
                assert path.read_bytes() == (ROOT / "src/g6/skills/using-g6" / path.relative_to(shipped)).read_bytes()
            else:
                for word in ("experimental", "proved", "proven"):
                    assert word not in text, f"{path.name}: {word}"
                assert not re.search(r"\bverified\b", text), path.name
            assert not re.search(r"[a-z]:\\users\\|/home/\w+/|/users/\w+/", text), path.name


# -- the repair line: a G6 reply the agent can repair adds one line, once per code per session ----------------------
def _refused(by: str = "agent", code: str = "G6_E_INPUT_VALIDATION") -> dict:
    return {"ok": False, "completion_state": "blocked-escalated",
            "repair": {"code": code, "fix_by": "input" if by == "agent" else "person", "by": by,
                       "step": "Fix phase in your call to g6_select, then make it again, changed."}}


def _tool(response: object, session: str = "s1", name: str = "mcp__g6__g6_select") -> dict:
    return {"session_id": session, "hook_event_name": "PostToolUse", "tool_name": name, "tool_input": {},
            "tool_response": response}


@pytest.mark.parametrize("shape", ["reply", "content", "structured"])
def test_a_g6_reply_the_agent_can_repair_adds_one_line_once_per_code_per_session(tmp_path, monkeypatch, capsys,
                                                                                 shape):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "g6"))
    monkeypatch.delenv("G6_HINTS", raising=False)
    reply = _refused()
    response = {"reply": reply, "content": [{"type": "text", "text": json.dumps(reply)}],
                "structured": {"content": [], "structuredContent": reply}}[shape]
    code, out, _ = hooked(monkeypatch, capsys, "tool", _tool(response))
    said = json.loads(out)["hookSpecificOutput"]
    assert code == 0 and said["hookEventName"] == "PostToolUse"
    line = said["additionalContext"]
    assert "\n" not in line and "G6_E_INPUT_VALIDATION" in line and "template g6_select" in line and len(line) <= 300
    assert hook.on_tool(_tool(response)) == {}                                       # once per code per session
    assert hook.on_tool(_tool(_refused(code="G6_E_UNKNOWN_OP"))) != {}               # another code
    assert hook.on_tool(_tool(response, session="s2")) != {}                         # another session


def test_no_line_for_the_persons_repair_another_server_or_with_hints_off(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "g6"))
    monkeypatch.delenv("G6_HINTS", raising=False)
    assert hook.on_tool(_tool(_refused(by="person"))) == {}
    assert hook.on_tool(_tool(_refused(), name="mcp__other__tool")) == {}
    assert hook.on_tool(_tool({"ok": True, "completion_state": "qualified-draft"})) == {}
    monkeypatch.setenv("G6_HINTS", "off")
    assert hook.on_tool(_tool(_refused(code="G6_E_UNKNOWN_OP"), session="s9")) == {}
