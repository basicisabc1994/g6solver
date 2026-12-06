"""The plugin's actual Stop entry, with real confined checks and a scripted proposer.

Only the throwaway repository's fixture commits write git; the worktree is untouched.
No host model or network is used. Cases needing confinement skip with the product probe's reason.
"""
from __future__ import annotations

import json
import subprocess

import pytest

from g6.core.llm import NoModel
from g6.harness import completion_hook as hook, completion_loop as loop
from g6.harness import verification_proposer as proposer
from g6.harness import patch_report
from tests.harness.test_verification_proposer import Model

TASK = "Normalise every whitespace run, not just spaces; example: 'a  b' -> 'a b'."
BASE = "def normalise(value):\n    return ' '.join(value.split())\n"
PATCH = "def normalise(value):\n    return ' '.join(part for part in value.split(' ') if part)\n"
CALLERS = "\ndef label(value):\n    return normalise(value)\n\ndef caption(value):\n    return normalise(value)\n"
NUMERIC = "\ndef score(value):\n    return value < 0\n"
CHECK = {"requirement_id": loop.REQUIREMENT, "intent": "change", "file": "test_rule.py",
         "test": "test_rule",
         "source": "from words import normalise\n\ndef test_rule():\n    assert normalise('a\\tb') == 'a b'\n"}


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), "-c", "user.name=Fixture", "-c",
                           "user.email=fixture@example.invalid", "-c", "commit.gpgsign=false", *args],
                          check=True, capture_output=True, text=True).stdout.strip()


def confirmed(repo):
    """The same confirmation store and executable scenario the MCP tool writes."""
    from g6.harness import behaviour_question as bq, question_store as qs
    from g6.harness.confirmed_expectation import Question, confirm
    from g6.harness.executable_scenario import Scenario, save

    question = Question(requirement_id=loop.REQUIREMENT, function="words.normalise", args=["a\tb"],
                        outcomes={"A": {"returns": "a b"}, "B": {"returns": "a\tb"}},
                        scope="this tab-separated input", cited=TASK, baseline_sha256="b" * 64)
    scenario = Scenario.resolve(repo, question)
    save(question, scenario)
    candidate = bq.Candidate.make(source="caller", requirement_id=question.requirement_id,
        function=question.function, args=question.args, kwargs=question.kwargs, outcomes=question.outcomes,
        scope=question.scope, cited=question.cited, evidence=["words/__init__.py: normalise"])
    store = qs.TaskQuestions(qs.task_identity(repo, TASK))
    store.ask(question, None, candidate)
    answer = confirm(question, "A", answered_by="person:Fixture", answered_at="2026-12-03T00:00:00Z")
    store.answer(answer.answer, scenario=scenario)


@pytest.fixture
def stopped(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "off")
    monkeypatch.delenv("G6_DISABLE_LLM", raising=False)
    monkeypatch.setenv("G6_CLAUDE", r"C:\nonexistent\g6-no-host.exe")
    monkeypatch.setenv("G6_CODEX", r"C:\nonexistent\g6-no-host.exe")
    # Select the review-only Stop route; no reviewer loop is authorised by this test.
    monkeypatch.setattr(loop, "critic_host", lambda: None)
    monkeypatch.setattr(loop, "scout_host", lambda: None)
    monkeypatch.setattr(loop, "prepare", lambda *a: "")
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "words").mkdir()
    (repo / "words" / "__init__.py").write_text(BASE + CALLERS + NUMERIC, encoding="utf-8")
    (repo / "test_words.py").write_text(
        "from words import normalise\n\ndef test_example():\n    assert normalise('a  b') == 'a b'\n", encoding="utf-8")
    git(repo, "init", "-q")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "base")
    event = {"session_id": "wiring", "cwd": str(repo)}
    hook.on_prompt({**event, "hook_event_name": "UserPromptSubmit", "prompt": TASK})
    def run(*, confirmation=False, no_model=False, sharing_refused=False, numeric=False):
        if confirmation:
            confirmed(repo)
        outside = NUMERIC.replace("< 0", "<= 0") if numeric else NUMERIC
        (repo / "words" / "__init__.py").write_text(PATCH + CALLERS + outside, encoding="utf-8")
        git(repo, "add", ".")
        git(repo, "commit", "-qm", "wrong patch")
        model = Model({"free_form": {"checks": [CHECK]}})
        if sharing_refused:
            from g6.core import cloud_consent as cloud

            def refused(request):
                # A real send-time refusal on the scripted provider seam; no transport or network exists.
                cloud.refuse_unshared("openai:codex", (cloud.Source.text("fixture:private", "test", TASK),))
                pytest.fail("unshared fixture sources were admitted")

            model = Model({stage: refused for stage in [*proposer.ORDER, "scenarios", "free_form"]})
        monkeypatch.setattr(proposer, "default_caller", lambda: NoModel() if no_model else model.llm)
        reply = hook.on_stop({**event, "hook_event_name": "Stop", "stop_hook_active": False})
        state = json.loads((hook.folder("wiring") / "state.json").read_text(encoding="utf-8"))
        # PROPOSED LEAD NOTE 2026-12-06: bc07b0fe (wiring wave 2; owner ruling 2 of 2026-12-03, "only a reproduced
        # defect blocks") a reproduced defect blocks the Stop with its reproduction (completion_defaults.stop_policy);
        # every other review only reports, as wave 1's did.
        if reply.get("decision") == "block":
            assert state["final_assessment"]["outcome"] == "defect_detected", reply
            return reply["reason"], model, state
        assert "decision" not in reply, reply
        return reply.get("systemMessage", ""), model, state

    run.boundary_reason = proposer.boundary(repo)
    return run


@pytest.fixture
def boundary(stopped):
    if stopped.boundary_reason:
        pytest.skip(stopped.boundary_reason)


@pytest.mark.usefixtures("boundary")
def test_proposed_rule_check_runs_on_both_sides_and_reports_reproduction(stopped, monkeypatch):
    # PROPOSED LEAD NOTE 2026-12-06: bdd576d8 (ruling W1B-R; completion_loop._final_review) with default preservation
    # on, the Stop states no task requirement, so the scripted proposal binds to the default preservation requirement
    # review_patch adds; it still runs at the base and on the patch.
    from g6.harness.review_evidence import PRESERVE_ID

    monkeypatch.setitem(CHECK, "requirement_id", PRESERVE_ID)
    monkeypatch.setitem(CHECK, "intent", "preserve")
    text, model, state = stopped()
    assert model.asked, text
    assert "fails on the patch" in text and "test_rule" in text and "pytest" in text
    assessment = state["final_assessment"]
    assert text.startswith(assessment["report"])
    assert all(line in text for line in patch_report.card_lines(assessment["card"]))
    found = assessment["completion"]["defects_reproduced"]["proposed_checks"]
    assert found and found[0]["reproduction"]
    reproduction = found[0]["reproduction"]
    assert reproduction["on_patch"].startswith("failed")
    assert reproduction["at_base"].startswith("passed") and reproduction["at_base_command"]
    assert assessment["outcome"] == "insufficient_evidence"


@pytest.mark.usefixtures("boundary")
def test_confirmed_expectation_is_a_defect_reason(stopped):
    text, _, state = stopped(confirmation=True)
    # PROPOSED LEAD NOTE 2026-12-06: bc07b0fe the Stop now blocks on this defect; its reason names the failed
    # expectation, and the outcome is the saved assessment's, not a word of the blocking reason.
    assert "confirmed_expectation_failed" in text and state["final_assessment"]["outcome"] == "defect_detected"
    assert state["final_assessment"]["confirmed_expectations"]
    assert any(reason["code"] == "confirmed_expectation_failed" for reason in state["final_assessment"]["reasons"])


@pytest.mark.usefixtures("boundary")
def test_callers_and_siblings_are_bounded_and_visible(stopped):
    text, _, _ = stopped()
    assert "words.label" in text and "words.caption" in text
    lines = text.split("## Callers and siblings", 1)[1].split("\n\n", 1)[0].splitlines()
    assert len(lines) <= 8


@pytest.mark.usefixtures("boundary")
def test_old_against_new_runs_or_names_the_limit(stopped):
    text, _, state = stopped()
    assert "Old-vs-new" in text and "normalise" in text
    result = state["final_assessment"]["completion"]["old_vs_new"]
    assert result["functions"] and (result.get("reason") or result["functions"][0].get("reason")
                                    or result["functions"][0]["baseline"])


@pytest.mark.usefixtures("boundary")
def test_old_against_new_compares_a_supported_changed_function(stopped):
    text, _, state = stopped(numeric=True)
    functions = state["final_assessment"]["completion"]["old_vs_new"]["functions"]
    score = next(f for f in functions if f["function"] == "score")
    assert score["status"] == "changed", (text, score)
    assert score["baseline"]["executed"] and score["candidate"]["executed"]
    assert score["inputs"] and score["baseline_outputs"] != score["candidate_outputs"]
    assert "score" in text and "changed" in text


@pytest.mark.usefixtures("boundary")
def test_test_adequacy_is_reported_without_authority(stopped):
    text, _, state = stopped()
    assert "Test adequacy" in text and "no stated check" in text
    assert state["final_assessment"]["completion"]["test_adequacy"]


def test_no_model_still_reports_model_free_work_and_exact_skip(stopped):
    text, model, state = stopped(no_model=True)
    assert not model.asked
    assessment = state["final_assessment"]
    assert text.startswith(assessment["report"])
    assert all(line in text for line in patch_report.card_lines(assessment["card"]))
    assert "patch review ran in" in text and "seconds" in text and "Nothing was tested" not in text
    assert "words.caption" in text and "Old-vs-new" in text and "Test adequacy" in text
    runs = assessment["scope"]["checks_run"]
    if why := stopped.boundary_reason:
        assert ("Model-written tests were skipped; the proposer and critic did not run: no operating-system boundary "
                f"can confine model-written tests here ({why}). G6 asked no model. "
                "g6 doctor says what this computer needs for a boundary.") in text
        assert assessment["scope"]["search"]["model_calls"] == 0
        assert any(skip["tier"] == 2 and skip["check"] == "test_words.py" and
                   "G6_E_ISOLATION_UNAVAILABLE" in skip["reason"]
                   for skip in assessment["scope"]["checks_skipped"])
        assert not any(run.get("tier") == 2 for run in runs)
        assert assessment["completion"]["proposer_note"]["result"] == "skipped"
        assert why in assessment["completion"]["proposer_note"]["reason"]
    else:
        assert "no model is configured or available" in text
        assert any(run.get("tier") == 2 and run.get("verdict") == "passed" for run in runs)


@pytest.mark.usefixtures("boundary")
def test_refused_sharing_keeps_local_review_and_names_the_refusal(stopped):
    from g6.core import cloud_consent as cloud

    text, _, state = stopped(sharing_refused=True)
    assert cloud.REQUIRED in text and "sharing" in text
    assert "words.caption" in text and "Old-vs-new" in text and "Test adequacy" in text
    assert state["final_assessment"]["outcome"] == "insufficient_evidence"
