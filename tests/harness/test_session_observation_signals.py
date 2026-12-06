# SPDX-License-Identifier: Apache-2.0
"""limit-session-observation-signals: the session record's four handlers that can catch an operator stop
(``ExecutionInterrupted``, stopped) or an unconfirmed process cleanup (``ContainmentFailure``) raised inside the
observation itself: ``bind``, ``bound``, ``turn_close`` and the allowance probe ``_observation_allowed``.

- ``bind`` lets both through (``session_frame.LETS_THROUGH``), and so does the hook's ``_frame``: the Stop hook then ends
  on them as it ends on its own work's (exit 1, one line naming the signal, no review run after a cleanup G6 could not
  confirm). The prompt and tool hooks still catch them where they start their observation (``_hook_entry``,
  ``_accepted_prompt``), as ending there would lose the person's prompt: its task is written after the observer starts.
- ``bound``, ``turn_close`` and ``_observation_allowed`` still read both as missing data, each for its reason (pinned
  below): ``bound``'s one caller is the MCP observer, which runs before the tool, outside it, and a signal let through
  there would end the call in FastMCP's error, not G6's refusal; ``turn_close`` runs after the Stop's reply is made, and
  a raise there would replace that reply; the allowance probe's callers are optional observations that read it again.

The signals are raised where they arise: by the git command (``repo_tests._git``) these handlers run, and only while
the handler named runs. Nothing here reaches a model or runs a test."""
from __future__ import annotations

import io
import json
import subprocess
import sys
from pathlib import Path

import pytest

from g6.core import component_process
from g6.core.component_process import ContainmentFailure, ExecutionInterrupted
from g6.harness import completion_hook as hook
from g6.harness import completion_loop as loop
from g6.harness import session_frame as sf
from g6.workforce import repo_tests

SIGNALS = {"stop": lambda: ExecutionInterrupted("The operator requested stop during execution", stopped=True),
           "containment": lambda: ContainmentFailure("G6 could not confirm cleanup of the owned process tree")}
ORDINARY = {"oserror": lambda: OSError("the record folder is unwritable"),
            "valueerror": lambda: ValueError("a damaged record line"),
            "refused": lambda: repo_tests.RepoRefused("G6_E_GIT_COMMAND_FAILED", "git rev-parse failed")}


def git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
                          check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "g6"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    monkeypatch.setenv("G6_WORKFLOW_VIEW", "off")
    (tmp_path / "g6").mkdir()
    (tmp_path / "g6" / ".env").write_text("G6_HINTS=off\n", encoding="utf-8")
    root = tmp_path / "repo"
    (root / "pkg").mkdir(parents=True)
    (root / "pkg" / "__init__.py").write_text("", encoding="utf-8")
    (root / "pkg" / "mod.py").write_text("def value():\n    return 1\n", encoding="utf-8")
    git(root, "init", "-q")
    git(root, "add", ".")
    git(root, "commit", "-qm", "base")
    return root


def raised_inside(monkeypatch, owner, name: str, error) -> list[str]:
    """``error`` raised by each git command (``repo_tests._git``) run while ``owner.name`` runs, and only then; the git
    commands of everything else run as they do. Returns the commands it stood in for."""
    original, running, seen = getattr(owner, name), [], []

    def wrapped(*args, **kwargs):
        running.append(name)
        try:
            return original(*args, **kwargs)
        finally:
            running.pop()

    real = repo_tests._git

    def git_command(root, *args, **kwargs):
        if running:
            seen.append(" ".join(str(arg) for arg in args[:2]))
            raise error
        return real(root, *args, **kwargs)

    monkeypatch.setattr(owner, name, wrapped)
    monkeypatch.setattr(repo_tests, "_git", git_command)
    return seen


@pytest.fixture
def work(monkeypatch):
    """The Stop's own work, standing in for ``completion_loop.advance`` (its tests are its own): each call, and a report."""
    calls: list[str] = []

    def advance(repo, task, base, run, **kwargs):
        calls.append(task)
        return loop.Step(loop.STOP, "THE REPORT")

    monkeypatch.setattr(loop, "advance", advance)
    monkeypatch.setattr(loop, "prepare", lambda *args, **kwargs: "")
    return calls


def hooked(monkeypatch, capsys, name: str, event: dict) -> tuple[int, str, str]:
    stdin = io.TextIOWrapper(io.BytesIO(json.dumps(event).encode("utf-8")), encoding="utf-8")
    monkeypatch.setattr(sys, "stdin", stdin)
    code = hook.main([name])
    out, err = capsys.readouterr()
    return code, out, err


def prompt(repo: Path, text: str = "fix the parser") -> dict:
    return {"session_id": "s1", "cwd": str(repo), "prompt": text, "hook_event_name": "UserPromptSubmit"}


def stop(repo: Path) -> dict:
    return {"session_id": "s1", "cwd": str(repo), "hook_event_name": "Stop", "stop_hook_active": False}


# --- bind: let through, and the Stop hook ends on it ------------------------------------------------------------------


@pytest.mark.parametrize("signal", SIGNALS, ids=list(SIGNALS))
def test_bind_lets_a_stop_and_a_containment_failure_through(repo, monkeypatch, signal):
    error = SIGNALS[signal]()
    seen = raised_inside(monkeypatch, sf, "bind", error)
    with pytest.raises(type(error)) as raised:
        sf.bind("host", repo, "task", "base", client="claude_code", phase="repair", attachments=())
    assert raised.value is error and seen == ["rev-parse --show-toplevel"]
    assert sf.LETS_THROUGH == (ExecutionInterrupted, ContainmentFailure)


@pytest.mark.parametrize("failure", ORDINARY, ids=list(ORDINARY))
def test_bind_still_reads_an_ordinary_failure_as_no_frame(repo, monkeypatch, failure):
    raised_inside(monkeypatch, sf, "bind", ORDINARY[failure]())
    assert sf.bind("host", repo, "task", "base", client="claude_code", phase="repair", attachments=()) is None


@pytest.mark.parametrize("signal", SIGNALS, ids=list(SIGNALS))
def test_the_stop_hook_ends_on_a_signal_raised_while_it_binds_its_record(repo, work, monkeypatch, capsys, signal):
    """Before: the record's git command lost the signal, the Stop's work ran on and its report was shown. Now the Stop ends
    as it does on a signal from its own work: exit 1 (it ends the turn and holds nothing) and one line naming it."""
    assert hooked(monkeypatch, capsys, "prompt", prompt(repo))[0] == 0
    error = SIGNALS[signal]()
    seen = raised_inside(monkeypatch, sf, "bind", error)
    code, out, err = hooked(monkeypatch, capsys, "stop", stop(repo))
    assert seen and work == [], (code, out, err)       # nothing of the Stop's work ran after the signal
    assert (code, out) == (1, "")
    assert err.startswith("G6's completion loop stopped, so this work is not tested: ")
    assert f"{type(error).__name__}: {error}" in err


@pytest.mark.parametrize("signal", SIGNALS, ids=list(SIGNALS))
def test_the_prompt_hook_keeps_the_persons_prompt_when_binding_raises_a_signal(repo, work, monkeypatch, capsys,
                                                                                signal):
    """Not let through at a prompt: its task is written after its observer starts (``_prompt_dispatch``), so ending there
    would lose the person's prompt. It goes on unobserved, as before; the Stop that follows ends on the signal."""
    seen = raised_inside(monkeypatch, sf, "bind", SIGNALS[signal]())
    code, out, err = hooked(monkeypatch, capsys, "prompt", prompt(repo))
    assert seen and (code, out, err) == (0, "", "")
    assert hook._task(hook.folder("s1"))["task"] == "fix the parser"


# --- bound, turn_close and the allowance probe: kept as missing data, each for its reason -----------------------------


@pytest.mark.parametrize("signal", SIGNALS, ids=list(SIGNALS))
def test_bound_still_reads_a_signal_as_no_frame_so_the_mcp_tool_runs(repo, monkeypatch, signal):
    """Kept open: ``bound``'s one caller is the MCP observer (``mcp.workflow._frame_entry``), which runs before the tool
    and outside it, so a signal let through would end the call in FastMCP's own error, not G6's refusal code, and the
    tool would not run. The tool runs, unobserved, and its own work checks its own windows."""
    from g6.mcp import workflow

    seen = raised_inside(monkeypatch, sf, "bound", SIGNALS[signal]())
    dispatched = []
    with workflow._frame_entry(str(repo), "task", "tool_review_loop", {}) as observed:
        dispatched.append("tool")
        assert sf.current() is None and observed is None
    assert seen == ["rev-parse --show-toplevel"] and dispatched == ["tool"]


@pytest.mark.parametrize("signal", SIGNALS, ids=list(SIGNALS))
def test_turn_close_still_reads_a_signal_as_missing_so_the_stop_reply_stands(repo, work, monkeypatch, capsys, signal):
    """Kept open: the turn closes in the Stop hook's ``finally``, after its reply is made, so a raise there would replace
    the report with an error line; nothing of G6's runs after it in that hook."""
    assert hooked(monkeypatch, capsys, "prompt", prompt(repo))[0] == 0
    (repo / "pkg" / "mod.py").write_text("def value():\n    return 2\n", encoding="utf-8")
    seen = raised_inside(monkeypatch, sf.Frame, "turn_close", SIGNALS[signal]())
    code, out, err = hooked(monkeypatch, capsys, "stop", stop(repo))
    assert (code, json.loads(out), err) == (0, {"systemMessage": "THE REPORT"}, "") and work == ["fix the parser"]
    assert seen, "the changed-file count ran no git command"


@pytest.mark.parametrize("signal", SIGNALS, ids=list(SIGNALS))
def test_the_allowance_probe_reads_a_signal_as_no_observation_and_the_next_checkpoint_raises_it(signal):
    """Kept open: the probe's callers are optional observations that read a signal as missing data again. Inside a window
    the work's next checkpoint raises it again: a stop read from its control, a cleanup failure kept on the window."""
    error = SIGNALS[signal]()
    with component_process.window(60, (lambda: True) if signal == "stop" else None) as window:
        if signal == "containment":
            window.containment_failure = error
        assert sf._observation_allowed() is False
        with pytest.raises(type(error)):
            component_process.checkpoint()
    assert sf._observation_allowed() is True          # outside any window, as in the hooks and the MCP observer


def test_the_allowance_probe_loses_a_stop_whose_control_could_not_be_read_once():
    """The case the limit's text names as not checked, now checked: a stop control that raises once and then reads as
    not stopped. The probe reads the first as no observation, and the work's next checkpoint finds no stop. No window
    the session record's observations run in has such a control (the hooks and the MCP observer run outside any window,
    and the review's own windows have none), so this stays a documented limit."""
    reads = []

    def control() -> bool:
        reads.append(1)
        if len(reads) == 1:
            raise OSError("the stop control could not be read")
        return False

    with component_process.window(60, control):
        assert sf._observation_allowed() is False
        assert component_process.checkpoint() is not None    # the work goes on
    assert len(reads) == 2
