# SPDX-License-Identifier: Apache-2.0
"""limit-stop-rereview-after-boundary: a patch the Stop hook's model-free review read while no operating-system boundary
could confine tests is reviewed again, once, when a later Stop of the same turn finds the boundary back and the patch
unchanged. Every other case answers as before: the boundary still missing, a changed patch, a patch first read with a
boundary, and a state 0.4.0 wrote.

Driven through the hook's own process entry (``completion_hook.main``) on a real repository. ``proposer.boundary`` is a
stand-in that gives the reason each case needs ("" for a boundary that is there), and ``review_patch`` a stand-in that
counts the reviews (its own tests are its own). Every model caller G6 has fails the test, as in
tests/harness/test_completion_stop_default_review.py, so nothing here can reach a model."""
from __future__ import annotations

import io
import json
import subprocess
import sys
from pathlib import Path

import pytest

from g6.core import cloud_consent as cloud
from g6.core import consent_callers, host_models, llm
from g6.harness import completion_hook as hook
from g6.harness import completion_loop as loop
from g6.harness import verification_proposer as proposer

REPORT = "THE MODEL-FREE REVIEW: changed-module tests ran; the test-weakening scan ran."
MISSING = "no backend here"
#: The state key this change adds: the patch the model-free review read with no boundary (a 0.4.0 state has none).
UNCONFINED_READ = "reviewed_unconfined"


def git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
                          check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "g6"))
    (tmp_path / "g6").mkdir()
    (tmp_path / "g6" / ".env").write_text("G6_HINTS=off\n", encoding="utf-8")    # no reviewer line: the default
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
    """Model selection reports unavailable; any actual model construction or send fails the test."""
    called: list[str] = []

    def forbidden(name):
        def fail(*args, **kwargs):
            called.append(name)
            raise AssertionError(f"the default Stop review reached a model: {name}")
        return fail

    for module, names in ((loop, ("provider_from_env", "ToolSession", "_start_model_call")),
                          (llm, ("provider_from_env", "_post_json", "_start_model_call")),
                          (consent_callers, ("provider_from_env",)),
                          (host_models, ("CodexCaller", "ClaudeCodeCaller", "_run", "_start_model_call"))):
        for name in names:
            monkeypatch.setattr(module, name, forbidden(f"{module.__name__}.{name}"))
    monkeypatch.setattr(proposer, "default_caller", lambda: llm.NoModel())
    return called


class Boundary:
    """The stand-in for ``proposer.boundary``: the reason it gives now ("" for a boundary that is there)."""

    def __init__(self, why: str):
        self.why = why

    def __call__(self, root):
        return self.why


@pytest.fixture
def boundary(monkeypatch):
    stand_in = Boundary(MISSING)
    monkeypatch.setattr(proposer, "boundary", stand_in)
    return stand_in


@pytest.fixture
def reviewed(monkeypatch):
    """Each model-free review's arguments, in order."""
    calls: list[dict] = []

    def review(root, **kwargs):
        calls.append(kwargs)
        return {"assessment": {"report": REPORT}}

    monkeypatch.setattr(loop, "review_patch", review)
    return calls


def hooked(monkeypatch, capsys, name: str, event: dict) -> tuple[int, dict]:
    stdin = io.TextIOWrapper(io.BytesIO(json.dumps(event).encode("utf-8")), encoding="utf-8")
    monkeypatch.setattr(sys, "stdin", stdin)
    code = hook.main([name])
    out, _ = capsys.readouterr()
    return code, (json.loads(out) if out.strip() else {})


def prompt(repo: Path, text: str = "fix the parser") -> dict:
    return {"session_id": "s1", "cwd": str(repo), "prompt": text, "hook_event_name": "UserPromptSubmit"}


def stop(repo: Path) -> dict:
    return {"session_id": "s1", "cwd": str(repo), "hook_event_name": "Stop", "stop_hook_active": False}


def edit(repo: Path, body: str = "def value():\n    return 2\n") -> None:
    (repo / "pkg" / "mod.py").write_text(body, encoding="utf-8")


def first_stop_without_a_boundary(repo, boundary, reviewed, monkeypatch, capsys) -> None:
    hooked(monkeypatch, capsys, "prompt", prompt(repo))
    edit(repo)
    code, said = hooked(monkeypatch, capsys, "stop", stop(repo))
    assert code == 0 and set(said) == {"systemMessage"} and said["systemMessage"].startswith(REPORT)
    assert loop.NO_BOUNDARY.format(why=MISSING) in said["systemMessage"] and len(reviewed) == 1


def ended() -> dict:
    # LEAD NOTE 2026-12-07: delivery is at-least-once (lim-stop-fu ruling 1); an ended reply repeats the record's report.
    run = hook.current("s1", hook._task(hook.folder("s1")))
    record = loop._finish_record(run)
    return {"systemMessage": "Repeated completion report:\n\n" + record['completion']['report']}


@pytest.fixture
def unrecorded(monkeypatch):
    """The workflow record off, for the cases that pin what the loop answers (the record never decides it); this only
    shortens them. The re-review itself and the 0.4.0 state run with the person's default, the record on."""
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "off")


def test_a_patch_read_without_a_boundary_is_reviewed_again_once_when_the_boundary_returns(
        repo, no_model, boundary, reviewed, monkeypatch, capsys):
    first_stop_without_a_boundary(repo, boundary, reviewed, monkeypatch, capsys)
    boundary.why = ""                                       # the boundary is back; the patch is as it was
    code, said = hooked(monkeypatch, capsys, "stop", stop(repo))
    assert code == 0 and set(said) == {"systemMessage"} and len(reviewed) == 2, said
    message = said["systemMessage"]
    assert message.startswith(REPORT) and loop.NO_BOUNDARY.format(why=MISSING) not in message
    assert "The patch review ran in" in message
    code, said = hooked(monkeypatch, capsys, "stop", stop(repo))
    assert (code, said) == (0, ended()) and len(reviewed) == 2          # once: the review with a boundary stands
    assert no_model == []


@pytest.mark.usefixtures("unrecorded")
def test_a_hook_cut_short_after_an_unconfined_read_reviews_the_patch_again_once_the_boundary_returns(
        repo, no_model, boundary, reviewed, monkeypatch, capsys):
    """A Stop killed after the review recorded the patch it read and before the loop ended (``_finish``) leaves the
    patch named as read: the next Stop on it answered that a review of this session had read it (completion_loop.py
    :2053 at 6ba06d91), though that read had no boundary."""
    hooked(monkeypatch, capsys, "prompt", prompt(repo))
    edit(repo)
    real = loop._finish

    def killed(*args, **kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr(loop, "_finish", killed)
    with pytest.raises(KeyboardInterrupt):
        hooked(monkeypatch, capsys, "stop", stop(repo))
    capsys.readouterr()
    monkeypatch.setattr(loop, "_finish", real)
    assert len(reviewed) == 1
    boundary.why = ""
    code, said = hooked(monkeypatch, capsys, "stop", stop(repo))
    assert code == 0 and set(said) == {"systemMessage"} and len(reviewed) == 2, said
    assert said["systemMessage"].startswith(REPORT) and loop.NO_BOUNDARY.format(why=MISSING) not in said["systemMessage"]
    code, said = hooked(monkeypatch, capsys, "stop", stop(repo))
    assert (code, said) == (0, ended()) and len(reviewed) == 2
    assert no_model == []


@pytest.mark.usefixtures("unrecorded")
def test_a_hook_cut_short_with_the_boundary_still_missing_answers_as_before(
        repo, no_model, boundary, reviewed, monkeypatch, capsys):
    hooked(monkeypatch, capsys, "prompt", prompt(repo))
    edit(repo)
    real = loop._finish

    def killed(*args, **kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr(loop, "_finish", killed)
    with pytest.raises(KeyboardInterrupt):
        hooked(monkeypatch, capsys, "stop", stop(repo))
    capsys.readouterr()
    monkeypatch.setattr(loop, "_finish", real)
    code, said = hooked(monkeypatch, capsys, "stop", stop(repo))
    assert (code, said) == (0, {"systemMessage": loop.ALREADY_READ}) and len(reviewed) == 1
    assert no_model == []


@pytest.mark.usefixtures("unrecorded")
def test_the_boundary_still_missing_spends_no_second_review(repo, no_model, boundary, reviewed, monkeypatch, capsys):
    first_stop_without_a_boundary(repo, boundary, reviewed, monkeypatch, capsys)
    code, said = hooked(monkeypatch, capsys, "stop", stop(repo))
    assert (code, said) == (0, ended()) and len(reviewed) == 1           # as before this change
    assert no_model == []


@pytest.mark.usefixtures("unrecorded")
def test_a_changed_patch_is_not_this_re_review(repo, no_model, boundary, reviewed, monkeypatch, capsys):
    first_stop_without_a_boundary(repo, boundary, reviewed, monkeypatch, capsys)
    boundary.why = ""
    edit(repo, "def value():\n    return 3\n")
    code, said = hooked(monkeypatch, capsys, "stop", stop(repo))
    # LEAD NOTE 2026-12-07: repair 2 ruling 3 (Stop discloses the edit before the whole repeated report)
    # Round-7 B9: the standing model kill switch wins over a stale sharing prompt.
    notice = ("Default sign-in reviews are off under the person's model settings; the model-free checks still run."
              if llm.model_calls_disabled() else
              "Independent review needs the person's one-time yes for openai:codex in this repository: "
              + f'call g6_cloud_grant(source="review:{cloud.repository_source(repo).split(":", 1)[1]}", '
              'provider="openai:codex") and let the person answer in the client\'s dialog. '
              "One dialog covers this repository's files, each task's text (including future tasks), and the model "
              "inputs G6 builds for reviews of this repository's changes. "
              "Only the person answers; no terminal prompt or agent answer grants sharing.")
    assert (code, said) == (0, {"systemMessage": (
        "Repeated completion report:\n\n" + loop.CHANGED + "\n\n"
        + ended()["systemMessage"].removeprefix("Repeated completion report:\n\n")
        + "\n\n" + notice)}) and len(reviewed) == 1
    assert no_model == []


@pytest.mark.usefixtures("unrecorded")
def test_a_patch_read_with_a_boundary_is_not_reviewed_again(repo, no_model, boundary, reviewed, monkeypatch, capsys):
    boundary.why = ""
    hooked(monkeypatch, capsys, "prompt", prompt(repo))
    edit(repo)
    hooked(monkeypatch, capsys, "stop", stop(repo))
    assert len(reviewed) == 1
    code, said = hooked(monkeypatch, capsys, "stop", stop(repo))
    assert (code, said) == (0, ended()) and len(reviewed) == 1
    hooked(monkeypatch, capsys, "prompt", prompt(repo, "thanks"))
    code, said = hooked(monkeypatch, capsys, "stop", stop(repo))
    assert (code, said) == (0, {"systemMessage": loop.ALREADY_READ}) and len(reviewed) == 1
    assert no_model == []


def test_a_state_written_by_0_4_0_answers_as_before(repo, no_model, boundary, reviewed, monkeypatch, capsys):
    """0.4.0 wrote no record of a review read without a boundary, so its ended loop is not reviewed again."""
    first_stop_without_a_boundary(repo, boundary, reviewed, monkeypatch, capsys)
    run = hook.current("s1", hook._task(hook.folder("s1")))
    state = loop._load(run)
    assert state["code"] == loop.ISOLATION_UNAVAILABLE and state.get("done") is True
    state.pop(UNCONFINED_READ, None)                    # the one key this change adds
    cloud.write_retained(run / "state.json", json.dumps(state).encode("utf-8"))
    boundary.why = ""
    code, said = hooked(monkeypatch, capsys, "stop", stop(repo))
    assert (code, said) == (0, ended()) and len(reviewed) == 1
    assert no_model == []


@pytest.mark.usefixtures("unrecorded")
def test_after_a_new_prompt_the_patch_is_reviewed_as_before(repo, no_model, boundary, reviewed, monkeypatch, capsys):
    """A loop that ended with a code carries no read patch into the next prompt's loop (completion_hook._again), so the
    next Stop reviews it; then the patch read with a boundary is answered as read."""
    first_stop_without_a_boundary(repo, boundary, reviewed, monkeypatch, capsys)
    hooked(monkeypatch, capsys, "prompt", prompt(repo, "thanks"))
    boundary.why = ""
    code, said = hooked(monkeypatch, capsys, "stop", stop(repo))
    assert code == 0 and said["systemMessage"].startswith(REPORT) and len(reviewed) == 2
    hooked(monkeypatch, capsys, "prompt", prompt(repo, "thanks again"))
    code, said = hooked(monkeypatch, capsys, "stop", stop(repo))
    assert (code, said) == (0, {"systemMessage": loop.ALREADY_READ}) and len(reviewed) == 2
    assert no_model == []


@pytest.mark.usefixtures("unrecorded")
@pytest.mark.parametrize("new_file", [False, True], ids=["edit", "new-file"])
def test_patch_moving_during_retry_review_leaves_the_original_retry_available(
        repo, no_model, boundary, reviewed, monkeypatch, capsys, new_file):
    first_stop_without_a_boundary(repo, boundary, reviewed, monkeypatch, capsys)
    run = hook.current("s1", hook._task(hook.folder("s1")))
    before = loop._load(run)
    report = loop.read_report(run, before)
    boundary.why = ""
    final_review = loop._final_review

    def changed_after_read(*args, **kwargs):
        result = final_review(*args, **kwargs)
        if new_file:
            (repo / 'pkg' / 'extra.py').write_text('value = 999\n', encoding='utf-8')
        else:
            edit(repo, 'def value():\n    return 999\n')
        return result

    monkeypatch.setattr(loop, '_final_review', changed_after_read)
    asked = hook._task(hook.folder('s1'))
    got = loop.advance(repo, asked['task'], asked['base'], run)
    assert got.code == loop.NO_CLEAN_REVIEW and loop.CHANGED in got.text
    assert loop._load(run) == before
    assert loop.read_report(run, before) == report
    assert len(reviewed) == 2 and no_model == []
