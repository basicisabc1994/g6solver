"""A patch that changes a method gets model-free probes on the Stop path. No provider transport or model request."""
# ruff: noqa: F811
from __future__ import annotations

import json

import pytest

from g6.harness import completion_hook as hook
from tests.e2e.test_stop_hook_learning_intent import rig  # noqa: F401
from tests.e2e.test_stop_hook_review_wiring import git

pytestmark = pytest.mark.usefixtures("declared_mcp_grants")

WORDS = ("class Words:\n    def __init__(self, sep):\n        self.sep = sep\n\n"
         "    def normalise(self, value):\n        return self.sep.join(value.split())\n\n"
         "    @staticmethod\n    def count(value):\n        return len(value.split())\n")
TESTS = ("from words import Words\n\n\ndef test_spaces():\n    assert Words(' ').normalise('a  b') == 'a b'\n\n\n"
         "def test_count():\n    assert Words.count('a  b') == 2\n")
PATCHED = (WORDS.replace("return self.sep.join(value.split())",
                         "return self.sep.join(part for part in value.split(' ') if part)")
           .replace("return len(value.split())", "return len([p for p in value.split(' ') if p])"))


@pytest.fixture(autouse=True)
def no_models(monkeypatch):
    from g6.core import model_calls
    monkeypatch.setenv("G6_DISABLE_LLM", "1")
    monkeypatch.delenv("G6_W1_MODEL_FREE_PROBES", raising=False)
    monkeypatch.delenv("G6_W1_REVIEW", raising=False)

    def forbidden(*args, **kwargs):
        pytest.fail("the Stop review sent a model request")
    monkeypatch.setattr(model_calls, "note_model_call", forbidden)


def test_stop_derives_and_runs_method_probes(rig, monkeypatch):
    from g6.harness import model_free_probes
    stage, seen = model_free_probes.stage, []

    def observe(*args, **kwargs):
        result = stage(*args, **kwargs)
        seen.append(result)
        return result
    monkeypatch.setattr(model_free_probes, "stage", observe)
    # The two-second reading window counts git process starts, which a busy shared machine can spend before any
    # parsing (Tree.read alone took 1.2 s here). The window is the product's; reaching the method probes is the test's.
    monkeypatch.setattr(model_free_probes, "READ_S", 30)
    path = rig.repo / "words" / "__init__.py"
    path.write_text(WORDS, encoding="utf-8")
    (rig.repo / "test_words.py").write_text(TESTS, encoding="utf-8")
    git(rig.repo, "add", ".")
    git(rig.repo, "commit", "-qm", "words as a class")
    rig.prompt()
    path.write_text(PATCHED, encoding="utf-8")
    _, assessment = rig.stop()
    assert seen and seen[-1] is not None, assessment
    result = seen[-1]
    shown = json.dumps({"decisions": result.decisions, "not_reached": result.not_reached}, default=str)
    applicable = {(d["binding"], d["template"]) for d in result.decisions if d.get("status") == "applicable"}
    # Repository literals only: the tests' own receiver ' ' and their own calls; nothing inferred from a name.
    assert {("words.Words.normalise", "differential_v1"), ("words.Words.count", "differential_v1")} <= applicable, shown
    # Both derived probes were prepared: compiled from the template's fixed text with the receiver as literal data.
    from g6.harness import behaviour_runner
    compiled = {behaviour_runner.bindings(c.source)[1]["function"][2]: behaviour_runner.bindings(c.source)[1]
                for c in result.prepared.checks}
    assert compiled["Words.normalise"]["function"] == ["method", "words", "Words.normalise"], shown
    assert compiled["Words.normalise"]["receiver"] == {"args": [" "], "kwargs": {}}, shown
    assert compiled["Words.count"]["function"] == ["staticmethod", "words", "Words.count"], shown
    assert "receiver" not in compiled["Words.count"], shown
    notes = {n.get("binding"): n for n in result.search.notes}
    if "words.Words.normalise" not in notes and result.not_reached and all(
            n.get("reason") in ("unavailable", "time") for n in result.not_reached):
        # Environment: no operating-system boundary for the run here (unavailable), or a machine too loaded to start
        # it within the probes' allowance (time). Everything up to the run is asserted above.
        pytest.skip("the probe run did not happen on this machine: " + shown)
    assert "words.Words.normalise" in notes, json.dumps([result.search.notes, result.not_reached], default=str)
    method = notes["words.Words.normalise"]
    assert method["template"] in ("differential.v1", "example.v1"), method
    # The base splits every whitespace run; the patch splits on spaces only. The tests' literal 'a  b' agrees on both.
    assert method["outputs"]["base"]["observation"] and method["outputs"]["patch"]["observation"], method
    assert assessment.get("completion", {}).get("probe_notes", {}).get("count", 0) >= 1, assessment
    session = hook.current(rig.event["session_id"], hook._task(hook.folder(rig.event["session_id"])))
    report, = session.glob("model_free_probes/*/report.md")
    assert "words.Words.normalise" in report.read_text(encoding="utf-8")
