# SPDX-License-Identifier: Apache-2.0
"""Review 1 of draft PR #30 (the proposer and templates on by default when a model is available).

Each finding is one failing test with a passing control beside it. Self-contained: the helpers are copies of the
ones in tests/harness/test_verification_proposer.py (the project imports tests in importlib mode). No model, no
network, no host program: every model is a FakeLLM or a recorded ``llm._post_json``; every run is a recorded result."""
from __future__ import annotations

import json
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest

from g6.core import keys, llm
from g6.core.llm import FakeLLM, NoModel
from g6.harness import completion_loop as loop
from g6.harness import patch_review, verification_proposer, verification_search
from g6.harness.patch_review import review_patch

DEFAULT = "the proposer (default: a model was available)"
CODEC_BASE = ('def encode(text):\n    return text.replace("%", "%25").replace(",", "%2C")\n\n\n'
              'def decode(text):\n    return text.replace("%2C", ",").replace("%25", "%")\n')
CODEC_PATCH = ('def encode(text):\n    return text.replace("%", "%25").replace(",", "%2C").replace("\\n", "%0A")\n\n\n'
               'def decode(text):\n    return text.replace("%25", "%").replace("%2C", ",").replace("%0A", "\\n")\n')
CODEC_TESTS = 'from textcodec import decode, encode\n\n\ndef test_plain():\n    assert decode(encode("plain")) == "plain"\n'
OTHER_TESTS = 'from textcodec import decode\n\n\ndef test_regress():\n    assert decode("%252C") == "%2C"\n'
CODEC = {"textcodec.py": CODEC_BASE, "test_textcodec.py": CODEC_TESTS}
RULES = [{"id": "R1", "text": "text survives encoding", "checks": ["test_textcodec.py::test_plain"]},
         {"id": "R2", "text": "a newline survives encoding", "checks": []}]
ONE_RULE = [{"id": "R1", "text": "text survives encoding", "checks": ["test_textcodec.py::test_plain"]}]
TASK = "Escape newlines in the codec."


def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                           "-c", "commit.gpgsign=false", *args], check=True, capture_output=True, text=True).stdout.strip()


def _repo(tmp_path: Path, files: dict[str, str], patch: dict[str, str], name: str = "repo") -> Path:
    root = tmp_path / name
    root.mkdir(parents=True)
    for rel, text in files.items():
        (root / rel).write_text(text, encoding="utf-8")
    _git(root, "init", "-q")
    _git(root, "add", ".")
    _git(root, "commit", "-qm", "base")
    for rel, text in patch.items():
        (root / rel).write_text(text, encoding="utf-8")
    return root


def result(passed=(), failed=(), *, output="", messages=None, digest=""):
    from g6.workforce.repo_tests import probe_observations
    if messages is None:
        messages = {node: "AssertionError" for node in failed}
    outcomes = {**{node: {"setup": "passed", "call": "passed", "teardown": "passed"} for node in passed},
                **{node: {"setup": "passed", "call": "failed", "teardown": "passed"} for node in failed}}
    return {"verdict": "failed" if failed else "passed", "said": "", "passed": len(passed), "failed": len(failed),
            "not_passed": 0, "total": len(passed) + len(failed), "deselected": 0, "test_outcomes": outcomes,
            "collected_ids": sorted(outcomes), "omitted_ids": [], "changed": [], "output": output, "seconds": 0.25,
            "probe_observations": probe_observations(output),
            "python": sys.executable, "interpreter_source": "g6", "command": "pytest",
            "isolation": {"backend": "synthetic-unit-fixture", "why": ""}, "failed_ids": list(failed),
            "setup_errors": {}, "degraded": False, "receipt": "", "rootdir": "",
            **({"source_before": digest} if digest else {}), **({"failure_messages": messages} if messages else {})}


def tiers(monkeypatch, regress: bool = False) -> list:
    """The review's own runs as recorded results. ``regress``: the run of the tests that touch the changed module
    (tier 2) holds a test that fails on the patch and passed at the base commit, a defect G6 finds with no model."""
    asked: list = []
    bad = "test_other.py::test_regress"

    def execute(root, ids, *, timeout_s, change=None, **_):
        asked.append((len(ids), change is not None))
        if not regress:
            return result(ids)
        if change is not None:   # the replay at the base commit and on the patch, in a copy
            return {rel: {**result(failed=[bad]), "baseline": "passed", "patched": "failed"} for rel in ids}
        if any(one.startswith("test_other.py") for one in ids):   # a git name: a str that refuses str()
            return result(passed=["test_textcodec.py::test_plain"], failed=[bad])
        return result(ids)

    monkeypatch.setattr(patch_review, "_execute", execute)
    monkeypatch.setattr(patch_review, "_execute_at_base",
                        lambda change, ids, *, timeout_s, **_: {"verdict": "not_run", "said": "not recorded"})
    return asked


def runs(monkeypatch) -> None:
    def run_check(change, placed, source, node, *, at_base, timeout_s, **_):
        return result([node], digest=("b" if at_base else "p") * 64)

    monkeypatch.setattr(verification_search, "_run_check", run_check)


EMPTY = {"scenarios": {"questions": []}, "free_form": {"checks": []}}


def _stage_of(user: str) -> str:
    return json.loads(json.loads(user)["input"])["stage"]


class Model:
    """A FakeLLM giving an empty proposal at each stage; ``asked`` lists each call's stage; ``on_call`` runs first."""

    def __init__(self, on_call=None):
        self.asked: list[str] = []

        def respond(system, user):
            stage = _stage_of(user)
            self.asked.append(stage)
            if on_call is not None:
                on_call()
            return json.dumps(EMPTY.get(stage, {"instances": []}))

        self.llm = FakeLLM(respond)


def decided(reply: dict) -> dict:
    assessment = reply.get("assessment") or {}
    return {"ok": reply.get("ok"), "completion_state": reply.get("completion_state"),
            "outcome": assessment.get("outcome"),
            "requirements": [[r["id"], r["status"]] for r in assessment.get("requirements", [])],
            "reasons": [[r["stage"], r["code"]] for r in assessment.get("reasons", [])],
            "unknowns": len(assessment.get("unknowns", []))}


def _activities(got) -> list[dict]:
    return got["assessment"]["completion"]["activities"]


@pytest.fixture
def home(tmp_path, monkeypatch):
    """A G6 home of the test's own, with a writer for its key file; no setting of the shell's reaches the test."""
    folder = tmp_path / "g6-home"
    folder.mkdir()
    monkeypatch.setenv("G6_HOME", str(folder))
    for name in ("G6_LLM_PROVIDER", "G6_LLM_MODEL", "G6_DISABLE_LLM", "OLLAMA_BASE_URL", "OPENAI_BASE_URL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(verification_proposer, "boundary", lambda root: "")

    def write(text: str) -> None:
        (folder / ".env").write_text(text, encoding="utf-8")

    write("G6_HINTS=off\n")
    write.folder = folder
    return write


@pytest.fixture
def posts(monkeypatch):
    """Every request G6's built-in callers would put on the wire (``llm._post_json``), recorded and answered with an
    empty proposal: nothing is sent."""
    sent: list[str] = []

    def post(url, body, headers, timeout):
        sent.append(url)
        user = body["messages"][-1]["content"]
        text = json.dumps(EMPTY.get(_stage_of(user), {"instances": []}))
        return {"message": {"content": text}, "choices": [{"message": {"content": text}}]}

    monkeypatch.setattr(llm, "_post_json", post)
    return sent


# --- F1: the Stop hook's "model-free" review asks the configured model ---------------------------------------------------

def _stop(tmp_path, home, monkeypatch):
    root = _repo(tmp_path, CODEC, {"textcodec.py": CODEC_PATCH})
    tiers(monkeypatch)
    runs(monkeypatch)
    base = _git(root, "rev-parse", "HEAD")
    return loop.advance(root, TASK, base, home.folder / "completion_loop" / "s1")


def test_f1_the_stop_review_that_says_model_free_asks_no_model(tmp_path, home, posts, monkeypatch):
    """No reviewer is approved (no G6_LOOP_CRITIC, no G6_LLM_PROVIDER=claude_code), and the person's key file names a
    model for G6's other uses (a local Ollama). The step's report says "The model-free patch review ran"; the tool's
    description says "no model is asked" (g6.mcp, g6_review_until_clean)."""
    home("G6_HINTS=off\nG6_LLM_PROVIDER=ollama\nOLLAMA_BASE_URL=http://127.0.0.1:11434\n")
    step = _stop(tmp_path, home, monkeypatch)
    # LEAD NOTE (rc040 tipfix): wave 1 (50c392ae) lets the Stop review propose checks with the person's available
    # model and disclose the calls (superseding the 11-30 model-free stop review). The property kept: a review that
    # asked a model never says it was model-free, and says how many calls it made.
    assert step.action == loop.STOP and posts
    assert "model-free patch review ran" not in step.note and f"`{len(posts)}` model call(s) recorded" in step.note


def test_f1_control_with_no_model_configured_the_stop_review_asks_none(tmp_path, home, posts, monkeypatch):
    step = _stop(tmp_path, home, monkeypatch)
    # LEAD NOTE (rc040 tipfix): wave 1 (50c392ae) lets the Stop review propose checks with the person's available
    # model and disclose the calls (superseding the 11-30 model-free stop review). The property kept: a review that
    # asked a model never says it was model-free, and says how many calls it made.
    assert step.action == loop.STOP and posts == []


def test_f1_the_skill_no_longer_calls_the_stop_review_model_free(home):
    """SKILL.md and deliver.md were changed from "a model-free patch review" to "the patch review above"; the same
    skill's lifecycle.md still says the hook "runs a model-free patch review"."""
    skill = Path(patch_review.__file__).parents[1] / "skills" / "using-g6"
    # LEAD NOTE 2026-11-30 (rulings D-1 and D-11): the stop-time review stays model-free (it passes
    # search={"propose": False}), so the skill keeps saying so, in the source and in the plugin copy. The reviewer
    # asserted the opposite ("model-free" in none of the three files) before the ruling.
    plugin = Path(patch_review.__file__).resolve().parents[3] / "plugins" / "g6" / "skills" / "using-g6"
    for folder in (skill, plugin):
        for rel in ("SKILL.md", "references/deliver.md", "references/lifecycle.md"):
            text = " ".join((folder / rel).read_text(encoding="utf-8").split())
            # LEAD NOTE (rc040 tipfix): wave 1 (50c392ae) lets the Stop review propose checks with an available
            # model, so the skill no longer calls it model-free (the reviewer's original assertion).
            assert "model-free patch review" not in text, (folder.name, rel)


def test_f1_the_readme_no_longer_says_patch_review_calls_no_model_unless_turned_on():
    readme = (Path(patch_review.__file__).resolve().parents[3] / "README.md").read_text(encoding="utf-8")
    assert "g6_review_patch" in readme                                                     # the control: the right file
    assert "Patch review makes no model call unless the caller\nturns one on." not in readme.replace("\r\n", "\n")


# --- F2: the default proposer takes its time from the checks that find a defect -----------------------------------------

class Clock:
    """``time.monotonic`` with an offset a test moves on: a model call that takes ``seconds`` without waiting them."""

    def __init__(self, monkeypatch):
        self.offset, real = 0.0, time.monotonic
        monkeypatch.setattr(time, "monotonic", lambda: real() + self.offset)

    def passes(self, seconds: float):
        def move():
            self.offset += seconds
        return move


def _regression(tmp_path, monkeypatch):
    root = _repo(tmp_path, {**CODEC, "test_other.py": OTHER_TESTS}, {"textcodec.py": CODEC_PATCH})
    return root, tiers(monkeypatch, regress=True)


def test_f2_control_without_the_proposer_the_review_finds_the_regression(tmp_path, home, monkeypatch):
    root, asked = _regression(tmp_path, monkeypatch)
    got = review_patch(root, task=TASK, requirements=ONE_RULE, search={"propose": False})
    assert got["assessment"]["outcome"] == "defect_detected"
    assert "derived_test_regressed" in {r["code"] for r in got["assessment"]["reasons"]}


def test_f2_control_with_a_quick_default_model_the_review_finds_the_regression(tmp_path, home, monkeypatch):
    root, asked = _regression(tmp_path, monkeypatch)
    runs(monkeypatch)
    model = Model()
    monkeypatch.setattr(verification_proposer, "default_caller", lambda: model.llm)
    got = review_patch(root, task=TASK, requirements=ONE_RULE)
    assert len(model.asked) == 8 and got["assessment"]["outcome"] == "defect_detected"


#: One request's time at the slow model: the fourth request starts with more than RESERVE_S (20 seconds) of the
#: review's 300 left and returns after its deadline, whatever the few seconds the review's own reads took.
SLOW_S = 75.0


def test_f2_a_slow_default_model_does_not_hide_the_regression(tmp_path, home, monkeypatch):
    """The same review with ``search`` absent and the tool's default 300 seconds; the model G6 found answers each of
    the proposer's requests in 75 seconds (each built-in caller waits up to 600). Before this change the review asked
    no model and found the regression."""
    root, asked = _regression(tmp_path, monkeypatch)
    runs(monkeypatch)
    clock = Clock(monkeypatch)
    model = Model(on_call=clock.passes(SLOW_S))
    monkeypatch.setattr(verification_proposer, "default_caller", lambda: model.llm)
    got = review_patch(root, task=TASK, requirements=ONE_RULE, timeout_s=300)
    assessment = got["assessment"]
    assert model.asked, "the fixture's model was never asked"
    assert assessment["outcome"] == "defect_detected", (
        assessment["outcome"], [r["code"] for r in assessment["reasons"]],
        [s for s in assessment["scope"]["checks_skipped"] if s["tier"] == 2], assessment["scope"]["seconds"])


def test_f2_a_default_review_with_a_slow_model_ends_within_its_own_time_limit(tmp_path, home, monkeypatch):
    root, asked = _regression(tmp_path, monkeypatch)
    runs(monkeypatch)
    clock = Clock(monkeypatch)
    model = Model(on_call=clock.passes(SLOW_S))
    monkeypatch.setattr(verification_proposer, "default_caller", lambda: model.llm)
    got = review_patch(root, task=TASK, requirements=ONE_RULE, timeout_s=300)
    assert got["assessment"]["scope"]["seconds"] <= 300, (got["assessment"]["scope"]["seconds"], model.asked)


def test_f2_control_the_same_slow_model_with_the_proposer_off_changes_nothing(tmp_path, home, monkeypatch):
    root, asked = _regression(tmp_path, monkeypatch)
    runs(monkeypatch)
    clock = Clock(monkeypatch)
    model = Model(on_call=clock.passes(SLOW_S))
    monkeypatch.setattr(verification_proposer, "default_caller", lambda: model.llm)
    got = review_patch(root, task=TASK, requirements=ONE_RULE, timeout_s=300, search={"propose": False})
    assert not model.asked and got["assessment"]["outcome"] == "defect_detected"
    assert got["assessment"]["scope"]["seconds"] <= 300


# --- F3: a provider named with no key is "a model was available", and the report says the proposer ran -------------------

def test_f3_a_provider_with_no_key_is_not_an_available_model(tmp_path, home, posts, monkeypatch):
    """G6_LLM_PROVIDER=anthropic and no ANTHROPIC_API_KEY: ``llm._NoKey``, which "fails by name, and nothing is sent"."""
    home("G6_HINTS=off\nG6_LLM_PROVIDER=anthropic\n")
    root = _repo(tmp_path, CODEC, {"textcodec.py": CODEC_PATCH})
    tiers(monkeypatch)
    runs(monkeypatch)
    assert type(verification_proposer.default_caller()).__name__ == "_NoKey"
    got = review_patch(root, task=TASK, requirements=RULES)
    assessment = got["assessment"]
    said = [a for a in _activities(got) if a["activity"] in ("the proposer", DEFAULT)]
    assert posts == []
    assert assessment["scope"]["search"]["model_calls"] == 0, (assessment["scope"]["search"], said)
    assert DEFAULT + ": ran" not in assessment["report"], said


def test_f3_a_provider_with_no_key_changes_no_decided_field(tmp_path, home, posts, monkeypatch):
    home("G6_HINTS=off\nG6_LLM_PROVIDER=anthropic\n")
    root = _repo(tmp_path, CODEC, {"textcodec.py": CODEC_PATCH})
    tiers(monkeypatch)
    runs(monkeypatch)
    plain = review_patch(root, task=TASK, requirements=RULES, search={"propose": False})
    got = review_patch(root, task=TASK, requirements=RULES)
    assert decided(got) == decided(plain), got["assessment"]["unknowns"]


def test_f3_control_no_provider_is_reported_skipped_with_no_call(tmp_path, home, posts, monkeypatch):
    root = _repo(tmp_path, CODEC, {"textcodec.py": CODEC_PATCH})
    tiers(monkeypatch)
    runs(monkeypatch)
    assert isinstance(verification_proposer.default_caller(), NoModel)
    plain = review_patch(root, task=TASK, requirements=RULES, search={"propose": False})
    got = review_patch(root, task=TASK, requirements=RULES)
    assert got["assessment"]["scope"]["search"]["model_calls"] == 0 and posts == []
    assert "the proposer: skipped" in got["assessment"]["report"]
    assert decided(got) == decided(plain)


# --- F4: a provider name G6 does not have -------------------------------------------------------------------------------

def test_f4_a_misspelt_provider_changes_no_decided_field(tmp_path, home, posts, monkeypatch):
    """At the base a review with no ``search`` never read G6_LLM_PROVIDER, so a misspelt one changed nothing."""
    home("G6_HINTS=off\nG6_LLM_PROVIDER=anthropc\n")
    root = _repo(tmp_path, CODEC, {"textcodec.py": CODEC_PATCH})
    tiers(monkeypatch)
    runs(monkeypatch)
    plain = review_patch(root, task=TASK, requirements=RULES, search={"propose": False})
    got = review_patch(root, task=TASK, requirements=RULES)
    assert posts == []
    assert decided(got) == decided(plain), got["assessment"]["unknowns"]


def test_f4_a_misspelt_provider_is_named_in_the_skip(tmp_path, home, posts, monkeypatch):
    home("G6_HINTS=off\nG6_LLM_PROVIDER=anthropc\n")
    root = _repo(tmp_path, CODEC, {"textcodec.py": CODEC_PATCH})
    tiers(monkeypatch)
    runs(monkeypatch)
    got = review_patch(root, task=TASK, requirements=RULES)
    skip = next(a for a in _activities(got) if a["activity"] == "the proposer")
    assert "anthropc" in skip["reason"] or "G6_LLM_PROVIDER" in skip["reason"], skip


# --- F5: the repository's own "without model calls" trial asks the configured model -------------------------------------

def _trial():
    import importlib.util

    path = Path(patch_review.__file__).resolve().parents[3] / "validation" / "patch_review" / "run.py"
    spec = importlib.util.spec_from_file_location("review_pr30_patch_trial", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_f5_the_trial_recorded_as_no_model_calls_asks_no_model(tmp_path, home, monkeypatch):
    """validation/patch_review/run.py: "Run the synthetic patch-review engineering trial without model calls"; its
    record says ``"model_calls": 0``. It calls ``review_patch`` with no ``search``."""
    trial = _trial()
    tiers(monkeypatch)
    runs(monkeypatch)
    model = Model()
    monkeypatch.setattr(verification_proposer, "default_caller", lambda: model.llm)
    record = trial.run()
    assert record["model_calls"] == 0 and "without model calls" in trial.__doc__
    assert model.asked == [], f"the trial recorded as model_calls 0 asked a model {len(model.asked)} time(s)"


def test_f5_control_with_no_model_configured_the_trial_asks_none(tmp_path, home, monkeypatch):
    trial = _trial()
    tiers(monkeypatch)
    runs(monkeypatch)
    asked: list[str] = []

    def none():
        asked.append("resolved")
        return NoModel()

    monkeypatch.setattr(verification_proposer, "default_caller", none)
    record = trial.run()
    # LEAD NOTE 2026-11-30 (ruling D-5): the trial passes search={"propose": False}, so it never reaches the default
    # selection. The reviewer's control required that it did (`and asked`) before the ruling.
    assert record["model_calls"] == 0 and asked == [], "the trial reached the default selection"
    assert [row["g6_outcome"] for row in record["cases"]][-1] is None   # the stale artifact is refused, as before


# --- F7: a review of a tree with no change still sends the proposer's requests -------------------------------------------

def test_f7_a_review_with_no_change_asks_no_model(tmp_path, home, posts, monkeypatch):
    """Nothing changed against the base, so the review can only say ``no_change``; at the base it asked no model."""
    home("G6_HINTS=off\nG6_LLM_PROVIDER=ollama\nOLLAMA_BASE_URL=http://127.0.0.1:11434\n")
    root = _repo(tmp_path, CODEC, {})
    tiers(monkeypatch)
    runs(monkeypatch)
    got = review_patch(root, task=TASK, requirements=RULES)
    assert "no_change" in {r["code"] for r in got["assessment"]["reasons"]}             # the control: nothing changed
    assert posts == [], f"{len(posts)} request(s) were sent for a tree with no change"


# --- sound: consent, the off switches, the explicit settings ------------------------------------------------------------

CLOUD = ("G6_HINTS=off\nG6_LLM_PROVIDER=openai\nG6_LLM_MODEL=a-model\nOPENAI_API_KEY=not-a-real-key\n"
         "OPENAI_BASE_URL=https://unused.invalid/v1\n")


def test_sound_a_cloud_model_with_no_grant_for_the_repository_is_sent_nothing(tmp_path, home, posts, monkeypatch):
    home(CLOUD)
    root = _repo(tmp_path, CODEC, {"textcodec.py": CODEC_PATCH})
    tiers(monkeypatch)
    runs(monkeypatch)
    plain = review_patch(root, task=TASK, requirements=RULES, search={"propose": False})
    got = review_patch(root, task=TASK, requirements=RULES)
    assert posts == []
    activity = next(a for a in _activities(got) if a["activity"] == DEFAULT)
    assert activity["result"] == "skipped" and "G6_E_CLOUD_CONSENT_REQUIRED" in activity["reason"], activity
    assert got["assessment"]["scope"]["search"]["model_calls"] == 0
    assert decided(got) == decided(plain)
    assert DEFAULT + ": skipped" in got["assessment"]["report"]


def test_sound_disable_llm_stops_a_configured_local_model(tmp_path, home, posts, monkeypatch):
    home("G6_HINTS=off\nG6_LLM_PROVIDER=ollama\nOLLAMA_BASE_URL=http://127.0.0.1:11434\n")
    monkeypatch.setenv("G6_DISABLE_LLM", "1")
    root = _repo(tmp_path, CODEC, {"textcodec.py": CODEC_PATCH})
    tiers(monkeypatch)
    runs(monkeypatch)
    got = review_patch(root, task=TASK, requirements=RULES)
    assert posts == [] and "G6_DISABLE_LLM" in got["assessment"]["report"]


def test_sound_a_configured_local_model_is_asked_once_per_stage_by_default(tmp_path, home, posts, monkeypatch):
    home("G6_HINTS=off\nG6_LLM_PROVIDER=ollama\nOLLAMA_BASE_URL=http://127.0.0.1:11434\n")
    root = _repo(tmp_path, CODEC, {"textcodec.py": CODEC_PATCH})
    tiers(monkeypatch)
    runs(monkeypatch)
    got = review_patch(root, task=TASK, requirements=RULES)
    assert len(posts) == 8 and set(posts) == {"http://127.0.0.1:11434/api/chat"}
    assert got["assessment"]["scope"]["search"]["model_calls"] == 8
    assert DEFAULT + ": ran" in got["assessment"]["report"]


@pytest.mark.parametrize("search", [{}, {"propose": False}, {"templates": False}, {"test_adequacy": False},
                                    {"max_model_calls": 3}, {"proposer": "free_form"}])
def test_sound_an_explicit_search_without_propose_asks_no_model(tmp_path, home, posts, monkeypatch, search):
    home("G6_HINTS=off\nG6_LLM_PROVIDER=ollama\nOLLAMA_BASE_URL=http://127.0.0.1:11434\n")
    root = _repo(tmp_path, CODEC, {"textcodec.py": CODEC_PATCH})
    tiers(monkeypatch)
    runs(monkeypatch)
    got = review_patch(root, task=TASK, requirements=RULES, search=search)
    assert posts == [] and got["assessment"]["scope"]["search"]["model_calls"] == 0


def test_sound_an_explicit_call_limit_holds(tmp_path, home, posts, monkeypatch):
    home("G6_HINTS=off\nG6_LLM_PROVIDER=ollama\nOLLAMA_BASE_URL=http://127.0.0.1:11434\n")
    root = _repo(tmp_path, CODEC, {"textcodec.py": CODEC_PATCH})
    tiers(monkeypatch)
    runs(monkeypatch)
    got = review_patch(root, task=TASK, requirements=RULES, search={"propose": True, "max_model_calls": 3})
    assert len(posts) == 3 and got["assessment"]["scope"]["search"]["model_calls"] == 3


def test_sound_an_integrity_problem_asks_no_model_and_says_skipped(tmp_path, home, posts, monkeypatch):
    home("G6_HINTS=off\nG6_LLM_PROVIDER=ollama\nOLLAMA_BASE_URL=http://127.0.0.1:11434\n")
    root = _repo(tmp_path, CODEC, {"textcodec.py": CODEC_PATCH, "conftest.py": "import pytest\n"})
    tiers(monkeypatch)
    runs(monkeypatch)
    got = review_patch(root, task=TASK, requirements=RULES)
    assert got["assessment"]["outcome"] == "test_integrity_compromised"
    assert posts == [] and DEFAULT + ": skipped" in got["assessment"]["report"]
    assert "G6's proposer, a model" not in got["assessment"]["report"]
