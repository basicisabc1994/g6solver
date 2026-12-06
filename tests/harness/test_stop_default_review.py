# SPDX-License-Identifier: Apache-2.0
"""The default Stop review still completes locally when the configured model is unavailable."""
from dataclasses import replace
from types import SimpleNamespace

import pytest

from g6.core import cloud_consent as cloud, host_models, keys, llm
from g6.core.ledger import digest
from g6.harness import completion_hook as hook, completion_loop as loop
from g6.harness import verification_proposer as proposer
from g6.workforce import repo_tests


@pytest.fixture
def default_stop(tmp_path, monkeypatch):
    repo, home = tmp_path / "repo", tmp_path / "home"
    repo.mkdir()
    monkeypatch.setenv("G6_HOME", str(home))
    change = repo_tests.Change(repo, "a" * 40, "a" * 40, "a" * 40, ("mod.py",), {}, {}, ("mod.py",), ())
    world = SimpleNamespace(repo=repo, base=change.base_commit, session=home / "completion_loop" / "default",
                            change=change, patch="the first patch", calls=[], approval={})
    monkeypatch.setattr(keys, "read", lambda: world.approval)
    monkeypatch.setattr(repo_tests, "checked_repo", lambda _: repo)
    monkeypatch.setattr(repo_tests, "change", lambda *a, **k: world.change)
    monkeypatch.setattr(repo_tests, "diff_text", lambda _: world.patch)
    monkeypatch.setattr(proposer, "boundary", lambda _: "")

    def review(root, **kwargs):
        world.calls.append((root, kwargs))
        return {"assessment": {"report": "Local checks: changed-module tests ran; weakened-test scan ran."}}

    def forbidden(*args, **kwargs):
        raise AssertionError("the default Stop path constructed or called a model provider")

    monkeypatch.setattr(loop, "review_patch", review)
    monkeypatch.setattr(proposer, "default_caller", lambda: llm.NoModel())
    for module, names in ((loop, ("provider_from_env", "ToolSession", "_start_model_call")),
                          (llm, ("provider_from_env", "_post_json")),
                          (host_models, ("CodexCaller", "ClaudeCodeCaller", "_run")),
                          (cloud, ("admission",))):
        for name in names:
            monkeypatch.setattr(module, name, forbidden)
    return world


def test_default_stop_reviews_task_without_any_model_and_reports_seconds(default_stop, monkeypatch):
    world = default_stop
    # PROPOSED LEAD NOTE 2026-12-06: c68ec2f0 starts the step's loop allowance at entry (one more read, first), and
    # 8d32469e converts the loop's absolute ends to time.monotonic (_monotonic_end), each conversion reading the loop
    # clock again. As 8d32469e's lead note (ruling T1 of follow-up review 3) does for the other single-fake-clock tests,
    # this fake clock stands for both clocks, so the conversion is the identity here.
    times = iter((10.0, 10.0, 10.0, 10.0, 12.5))  # step allowance, outer timer, final review's deadline/allocation
    monkeypatch.setattr(loop, "_clock", lambda: next(times))
    monkeypatch.setattr(loop, "_monotonic_end", lambda end: end)
    step = loop.advance(world.repo, "Keep value equal to one", world.base, world.session)
    assert len(world.calls) == 1
    arguments = dict(world.calls[0][1])
    assert isinstance(arguments.pop("llm"), llm.NoModel)
    assert 1 <= arguments.pop("timeout_s") < loop.REVIEW_S
    assert arguments == {"task": "Keep value equal to one", "base": world.base,
                               # LEAD NOTE 2026-12-04 (rc-0.4.0 merge of wiring wave 1 over ruling W1B-R;
                               # w_specs/W1.md:15,31,68): the caller sends no requirement; review_patch adds the
                               # default preservation.
                               "requirements": [],
                               "search": {"propose": False, "test_adequacy": True},
                               # PROPOSED LEAD NOTE 2026-12-06: 0bd3bc22 sends the saved premortem (none here) and
                               # receipt-backed check reuse from the Stop path; 2a0d73ab sends the session folder to the
                               # model-free probes, which f86bd287 turns on by default.
                               "intent": None, "reuse_checks": True, "session_folder": world.session}
    assert step.action == loop.STOP and step.ending == "untested" and not step.code and not step.text
    assert "changed-module tests ran" in step.note and "2.5 seconds" in step.note
    # LEAD NOTE 2026-12-04 (rc-0.4.0 merge of wiring wave 2; owner ruling 1 of 2026-12-03): g6_cloud_grant where the
    # report named the critic's key-file line.
    assert "reviewer loop" in step.note and "g6_cloud_grant" in step.note
    assert "Nothing was tested" not in step.note
    state = loop._load(world.session)
    assert state["reviewed"] == digest(world.patch)
    assert loop.read_report(world.session, state) == step.note
    # PROPOSED LEAD NOTE 2026-12-06: c68ec2f0 reads the loop clock at every step's entry, also in a step that only
    # finds the patch already read; that step's clock is held at the first step's end.
    monkeypatch.setattr(loop, "_clock", lambda: 12.5)
    loop.advance(world.repo, "Keep value equal to one", world.base, world.session)
    assert len(world.calls) == 1


@pytest.mark.parametrize("guard", ["no_python", "already_read", "empty_task", "no_boundary"])
def test_default_stop_preserves_guards_before_review(default_stop, monkeypatch, guard):
    world, task = default_stop, "Keep value equal to one"
    if guard == "no_python":
        world.change = replace(world.change, sources=())
    elif guard == "already_read":
        loop._save(world.session, {"reviewed": digest(world.patch)})
    elif guard == "empty_task":
        task = " "
    else:
        monkeypatch.setattr(proposer, "boundary", lambda _: "no boundary")
    step = loop.advance(world.repo, task, world.base, world.session)
    assert step.action == loop.STOP
    if guard == "no_boundary":
        assert len(world.calls) == 1
        assert isinstance(world.calls[0][1]["llm"], llm.NoModel)
        assert world.calls[0][1]["search"] == {"propose": False, "test_adequacy": True}
        assert "changed-module tests ran" in step.text and "seconds" in step.text
        assert loop.NO_BOUNDARY.format(why="no boundary") in step.text
        assert "Nothing was tested" not in step.text
    else:
        assert not world.calls
    assert step.code == {"no_python": loop.NO_PYTHON, "already_read": "", "empty_task": "G6_E_INPUT_VALIDATION",
                         "no_boundary": "G6_E_ISOLATION_UNAVAILABLE"}[guard]


def test_default_stop_rearmed_digest_skips_unchanged_but_reviews_new_patch(default_stop):
    world = default_stop
    loop.advance(world.repo, "task", world.base, world.session)
    state = loop._load(world.session)
    loop._save(world.session, {"reviewed": state.get("reviewed")})
    assert loop.advance(world.repo, "task", world.base, world.session).note == loop.ALREADY_READ
    world.patch = "the second patch"
    loop.advance(world.repo, "task", world.base, world.session)
    assert len(world.calls) == 2


def test_hook_shows_default_report_without_blocking_or_repair_feedback(default_stop, monkeypatch):
    world = default_stop
    monkeypatch.setattr(hook, "folder", lambda _: world.session)
    monkeypatch.setattr(hook, "current", lambda *a: world.session)
    monkeypatch.setattr(hook, "_task", lambda _: {"repo": str(world.repo), "base": world.base, "task": "task"})
    world.session.mkdir(parents=True)
    (world.session / "task.json").write_text("{}")
    from g6.harness.workflow import policy
    monkeypatch.setattr(policy, "enabled", lambda: (False, "off"))
    result = hook.on_stop({"session_id": "default", "cwd": str(world.repo)})
    assert set(result) == {"systemMessage"}
    assert "changed-module tests ran" in result["systemMessage"]
    assert (world.session / hook.TURN_ENDED).is_file()


@pytest.mark.parametrize("approval", [
    {"G6_LOOP_MODE": "scouts", "G6_LOOP_CRITIC": "codex"},
    {"G6_LLM_PROVIDER": "openai"}, {}])
def test_no_approved_scout_and_unavailable_proposer_still_finish_with_other_configuration(default_stop, monkeypatch, approval):
    world = default_stop
    world.approval = approval
    monkeypatch.setenv("G6_LLM_PROVIDER", "openai")
    step = loop.advance(world.repo, "task", world.base, world.session)
    assert step.action == loop.STOP and step.ending == "untested" and len(world.calls) == 1
