# SPDX-License-Identifier: Apache-2.0
"""The owner's ruling (2026-12-03): with no model available, the Stop hook still runs G6's
patch review (``completion_loop._final_review``) of the change and shows its report, with how long it took and
how to turn the reviewer loop on. This unavailable-model route never sends; it holds the turn only for a reproduced
regression (bc07b0fe). These go through the real hook process
entry (``completion_hook.main``) on a real repository; tests/harness/test_stop_default_review.py (stop-exact-review
38628f4c, ported as it is) holds the same at ``advance``.

Every model caller G6 has is replaced by one that fails the test, and G6_CLAUDE and G6_CODEX name a program that does not
exist (tests/conftest.py), so nothing here can reach a model."""
from __future__ import annotations

import io
import json
import subprocess
import sys
from pathlib import Path

import pytest

from g6.core import consent_callers, host_models, llm
from g6.harness import completion_hook as hook
from g6.harness import completion_loop as loop
from g6.harness import verification_proposer as proposer

REPORT = "THE MODEL-FREE REVIEW: changed-module tests ran; the test-weakening scan ran."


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


@pytest.fixture
def reviewed(monkeypatch):
    """The model-free review, standing in for ``patch_review.review_patch`` (its own tests are its own), and a boundary."""
    calls: list[tuple[Path, dict]] = []

    def review(root, **kwargs):
        calls.append((Path(root), kwargs))
        return {"assessment": {"report": REPORT}}

    monkeypatch.setattr(loop, "review_patch", review)
    monkeypatch.setattr(proposer, "boundary", lambda root: "")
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


def edit(repo: Path, body: str = "def value():\n    return 2\n") -> None:
    (repo / "pkg" / "mod.py").write_text(body, encoding="utf-8")


def test_a_default_stop_runs_the_model_free_review_and_shows_its_report(repo, no_model, reviewed, monkeypatch, capsys):
    hooked(monkeypatch, capsys, "prompt", prompt(repo))
    edit(repo)
    code, out, _ = hooked(monkeypatch, capsys, "stop", stop(repo))
    said = json.loads(out)
    assert code == 0 and set(said) == {"systemMessage"}          # shown to the person; no "decision": "block"
    message = said["systemMessage"]
    assert message.startswith(REPORT)
    assert "patch review" in message and "seconds" in message and "untested" in message
    # LEAD NOTE 2026-12-04 (rc-0.4.0 merge of wiring wave 2; owner ruling 1 of 2026-12-03, brief_wire_w2.md:8-13): the
    # independent review is turned on by the person's one-time yes, so the report names g6_cloud_grant, not a key line.
    assert "g6_cloud_grant" in message and "Nothing was tested" not in message
    assert len(reviewed) == 1 and reviewed[0][0] == repo.resolve()
    arguments = dict(reviewed[0][1])
    assert isinstance(arguments.pop("llm"), llm.NoModel)
    assert 1 <= arguments.pop("timeout_s") < loop.REVIEW_S
    # LEAD NOTE 2026-12-06: f86bd287 model-free probes are on by default, so the Stop review is given the
    # session's folder for their notes (completion_loop._final_review)
    assert arguments.pop("session_folder").parent == repo.parent / "g6" / "completion_loop"
    # LEAD NOTE 2026-12-06: 0bd3bc22 the Stop review opts into retained checks (reuse_checks) and passes the
    # saved premortem intent, none here
    assert arguments == {"intent": None, "reuse_checks": True,
                         "task": "fix the parser", "base": git(repo, "rev-parse", "HEAD"),
                         # LEAD NOTE 2026-12-04 (rc-0.4.0 merge of wiring wave 1 over ruling W1B-R;
                         # w_specs/W1.md:15,31,68): the caller sends no requirement; review_patch adds the
                         # default preservation. Wave 1's proposer and test-adequacy search are kept.
                         "requirements": [],
                         "search": {"propose": False, "test_adequacy": True}}
    assert no_model == []


def test_a_default_stop_reviews_each_patch_once(repo, no_model, reviewed, monkeypatch, capsys):
    hooked(monkeypatch, capsys, "prompt", prompt(repo))
    edit(repo)
    hooked(monkeypatch, capsys, "stop", stop(repo))
    again = json.loads(hooked(monkeypatch, capsys, "stop", stop(repo))[1])
    assert set(again) == {"systemMessage"} and len(reviewed) == 1          # the same patch: its report stands
    hooked(monkeypatch, capsys, "prompt", prompt(repo, "thanks"))
    thanks = json.loads(hooked(monkeypatch, capsys, "stop", stop(repo))[1])
    assert thanks == {"systemMessage": loop.ALREADY_READ} and len(reviewed) == 1
    edit(repo, "def value():\n    return 3\n")
    code, out, _ = hooked(monkeypatch, capsys, "stop", stop(repo))
    assert code == 0 and set(json.loads(out)) == {"systemMessage"} and len(reviewed) == 2     # a new patch is read
    assert no_model == []


def test_the_stop_review_runs_the_functions_the_behaviour_tool_names(repo, no_model, reviewed, monkeypatch, capsys):
    """limit-import-contract-stop-review (closed in 0.5.0): the Stop hook's review runs ``reviewed`` from
    ``g6.mcp.review_standard``, which ``g6.mcp.behaviour`` names as its own, so the hook needs no import of the
    behaviour tool's module (which reaches the consent dialog and, through it, the meta-harness)."""
    from g6.mcp import behaviour, review_standard

    for name in ("reviewed", "enforced", "identity_of", "bound"):
        assert getattr(behaviour, name) is getattr(review_standard, name), name
    real, seen = review_standard.reviewed, []
    monkeypatch.setattr(review_standard, "reviewed", lambda *a, **k: seen.append(a[1:3]) or real(*a, **k))
    hooked(monkeypatch, capsys, "prompt", prompt(repo))
    edit(repo)
    code, out, _ = hooked(monkeypatch, capsys, "stop", stop(repo))
    assert code == 0 and json.loads(out)["systemMessage"].startswith(REPORT)
    assert seen == [(str(repo.resolve()), "fix the parser")] and len(reviewed) == 1
    assert no_model == []


@pytest.mark.parametrize("line", ["", "G6_LLM_PROVIDER=openai\n", "G6_LOOP_MODE=scouts\n"])
def test_an_agents_environment_or_another_provider_approves_no_model(repo, no_model, reviewed, monkeypatch, capsys,
                                                                     line):
    (repo.parent / "g6" / ".env").write_text("G6_HINTS=off\n" + line, encoding="utf-8")
    monkeypatch.setenv("G6_LLM_PROVIDER", "claude_code")          # an agent's environment is not the person's approval
    monkeypatch.setenv(loop.CRITIC_LINE, "codex")
    hooked(monkeypatch, capsys, "prompt", prompt(repo))
    edit(repo)
    code, out, _ = hooked(monkeypatch, capsys, "stop", stop(repo))
    said = json.loads(out)
    assert code == 0 and set(said) == {"systemMessage"} and len(reviewed) == 1
    # LEAD NOTE 2026-12-04 (rc-0.4.0 merge of wiring wave 2; owner ruling 1 of 2026-12-03): g6_cloud_grant where the
    # report named the critic's key-file line.
    assert ("G6_LLM_PROVIDER=claude_code" if "scouts" in line else "g6_cloud_grant") in said["systemMessage"]
    assert no_model == []


def test_a_review_that_fails_never_holds_the_turn(repo, no_model, reviewed, monkeypatch, capsys):
    def broken(root, **kwargs):
        raise RuntimeError("the review broke")

    monkeypatch.setattr(loop, "review_patch", broken)
    advance, steps = loop.advance, []

    def observed(*args, **kwargs):
        step = advance(*args, **kwargs)
        steps.append(step)
        return step

    monkeypatch.setattr(loop, "advance", observed)
    hooked(monkeypatch, capsys, "prompt", prompt(repo))
    edit(repo)
    code, out, err = hooked(monkeypatch, capsys, "stop", stop(repo))
    # LEAD NOTE 2026-12-18 R2: w2b classifies review errors as a nonblocking Stop.
    assert code != 2 and json.loads(out).get("decision") != "block"
    assert steps[-1].code == "stop_step_error"
    assert no_model == []


def test_the_default_review_keeps_the_boundary_rule(repo, no_model, reviewed, monkeypatch, capsys):
    monkeypatch.setattr(proposer, "boundary", lambda root: "no backend here")
    hooked(monkeypatch, capsys, "prompt", prompt(repo))
    edit(repo)
    said = json.loads(hooked(monkeypatch, capsys, "stop", stop(repo))[1])
    message = said["systemMessage"]
    assert set(said) == {"systemMessage"} and message.startswith(REPORT)
    assert len(reviewed) == 1 and isinstance(reviewed[0][1]["llm"], llm.NoModel)
    assert reviewed[0][1]["search"] == {"propose": False, "test_adequacy": True}
    assert loop.NO_BOUNDARY.format(why="no backend here") in message
    assert "seconds" in message and "Nothing was tested" not in message
    assert no_model == []


def test_the_real_model_free_review_calls_no_model_and_holds_a_reproduced_regression(repo, no_model, monkeypatch,
                                                                                      capsys):
    """``patch_review.review_patch`` itself, where this machine has an operating-system boundary for it."""
    if why := proposer.boundary(repo):
        pytest.skip(f"no operating-system boundary here: {why}")
    (repo / "tests").mkdir()
    (repo / "tests" / "test_mod.py").write_text("from pkg.mod import value\n\n\ndef test_value():\n    assert value() == 1\n",
                                                encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "a test")
    hooked(monkeypatch, capsys, "prompt", prompt(repo))
    edit(repo)
    code, out, _ = hooked(monkeypatch, capsys, "stop", stop(repo))
    said = json.loads(out)
    # LEAD NOTE 2026-12-06: bc07b0fe stop_policy gives a final model-free finding the model loop's repair budget, so
    # the edit that breaks the repository's own test holds the turn with the reproduction instead of ending it.
    assert code == 0 and set(said) == {"decision", "reason"} and said["decision"] == "block"
    assert "G6 reproduced a defect. Repair it and review again." in said["reason"]
    assert "tests/test_mod.py" in said["reason"]
    assert no_model == []
