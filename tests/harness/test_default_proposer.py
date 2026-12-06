# SPDX-License-Identifier: Apache-2.0
"""Default proposer through the real review, final-review and MCP surfaces; offline development fixtures only."""
from __future__ import annotations

import asyncio
import json
import time

import pytest

from g6.core.llm import NoModel, UnusableModel
from g6.harness import completion_loop, patch_review, verification_proposer
from tests.harness.test_verification_proposer import (
    CODEC, CODEC_PATCH, RULES, Model, Runs, Tiers, _activities, _repo,
)
from tests.harness.test_patch_review_off_path import _golden, _trial, decided

pytestmark = pytest.mark.usefixtures("declared_mcp_grants")
DEFAULT = "the proposer (default: a model was available)"


@pytest.fixture
def available(tmp_path, monkeypatch):
    monkeypatch.delenv("G6_DISABLE_LLM", raising=False)
    monkeypatch.setattr(verification_proposer, "boundary", lambda root: "")
    Tiers(monkeypatch)
    Runs(monkeypatch)
    model = Model()
    monkeypatch.setattr(verification_proposer, "default_caller", lambda: model.llm)
    return _repo(tmp_path, CODEC, {"textcodec.py": CODEC_PATCH}), model


def _default_activity(reply):
    return next(a for a in _activities(reply) if a["activity"] == DEFAULT)


def test_python_default_asks_templates_first_and_reports_why(available):
    root, model = available
    got = patch_review.review_patch(root, task="Escape newlines.", requirements=RULES)
    assert model.asked == [*verification_proposer.ORDER, "scenarios", "free_form"]
    settings = got["assessment"]["scope"]["search"]
    assert settings["propose"] is True and settings["proposer"] == "templates_first"
    assert settings["max_model_calls"] == 10
    assert _default_activity(got)["result"] == "ran"
    assert DEFAULT in got["assessment"]["report"]


@pytest.mark.parametrize("search", [{"propose": False}, {"templates": True}, {}])
def test_explicit_search_keeps_proposer_off_without_opt_in(available, search):
    root, model = available
    got = patch_review.review_patch(root, task="Escape newlines.", requirements=RULES, search=search)
    assert not model.asked
    assert not got["assessment"]["scope"]["search"].get("propose")
    assert not any(a["activity"] == DEFAULT for a in _activities(got))


@pytest.mark.parametrize("caller", [NoModel(), UnusableModel("synthetic unavailable model")],
                         ids=["no-model", "unusable-model"])
def test_unavailable_model_keeps_decisions_and_reports_skip(available, monkeypatch, caller):
    root, model = available
    monkeypatch.setattr(verification_proposer, "default_caller", lambda: caller)
    plain = patch_review.review_patch(root, task="Escape newlines.", requirements=RULES, search={"propose": False})
    got = patch_review.review_patch(root, task="Escape newlines.", requirements=RULES)
    assert json.dumps(decided(got), sort_keys=True) == json.dumps(decided(plain), sort_keys=True)
    assert not model.asked
    assert any(a["activity"] == "the proposer" and a["result"] == "skipped"
               and "model" in a["reason"] for a in _activities(got))


def test_disable_llm_keeps_decisions_even_with_an_injected_caller(available, monkeypatch):
    root, model = available
    monkeypatch.setenv("G6_DISABLE_LLM", "1")
    plain = patch_review.review_patch(root, task="Escape newlines.", requirements=RULES, search={"propose": False})
    got = patch_review.review_patch(root, task="Escape newlines.", requirements=RULES, llm=model.llm)
    assert json.dumps(decided(got), sort_keys=True) == json.dumps(decided(plain), sort_keys=True)
    assert not model.asked
    assert any(a["result"] == "skipped" and "G6_DISABLE_LLM" in a.get("reason", "")
               for a in _activities(got))


@pytest.mark.parametrize("disabled", [False, True], ids=["no-model", "disabled"])
def test_development_trial_decided_fields_are_byte_identical(bwrap_backend, monkeypatch, disabled):
    """The existing off-path golden is also the baseline's decided fields; never rewrite it."""
    from tests.harness.test_patch_review_off_path import replies

    monkeypatch.setattr(verification_proposer, "default_caller", lambda: NoModel())
    if disabled:
        monkeypatch.setenv("G6_DISABLE_LLM", "1")
    else:
        monkeypatch.delenv("G6_DISABLE_LLM", raising=False)
    # R-F5: override the trial opt-out to exercise the default path.
    # LEAD NOTE 2026-12-06: as in test_patch_review_off_path (5c7ab60b), a25c1c6a lists the touched-test selection
    # rules as one unknown in every review that selects tests, and the golden predates it. The golden file is unchanged;
    # each case that reaches selection (all but the refused stale artifact) expects that one unknown more (seen in a
    # bubblewrap run on Linux: the only differing field was that count).
    expected = _golden()
    for name, found in expected.items():
        if name != "stale-artifact":
            found["unknowns"] += 1
    assert json.dumps(replies(search=None), sort_keys=True).encode() == json.dumps(expected, sort_keys=True).encode()


@pytest.mark.parametrize("disabled", [False, True], ids=["no-model", "disabled"])
def test_development_cases_keep_decisions_with_recorded_runs(tmp_path, monkeypatch, disabled):
    """Same six development inputs, with recorded runs so identity is checkable without an OS backend."""
    trial = _trial()
    Tiers(monkeypatch)
    monkeypatch.setattr(verification_proposer, "default_caller", lambda: NoModel())
    if disabled:
        monkeypatch.setenv("G6_DISABLE_LLM", "1")
    else:
        monkeypatch.delenv("G6_DISABLE_LLM", raising=False)
    for name, code, tests, runner, stale, _, requirements, _ in trial.CASES:
        root = _repo(tmp_path, {"calc.py": trial.BAD, "test_calc.py": trial.TEST},
                     {"calc.py": code, "test_calc.py": tests}, name=name)
        if runner:
            (root / "pytest.ini").write_text("[pytest]\naddopts = -q\n", encoding="utf-8")
        kwargs = {"task": "Return the sum.", "requirements": requirements,
                  "expected_artifact_digest": "outdated" if stale else ""}
        baseline = patch_review.review_patch(root, search={"propose": False}, **kwargs)
        got = patch_review.review_patch(root, **kwargs)
        assert json.dumps(decided(got), sort_keys=True).encode() == json.dumps(decided(baseline), sort_keys=True).encode()


def test_default_model_failure_is_only_insufficient_evidence(available, monkeypatch):
    root, _ = available
    Runs(monkeypatch, decide=lambda key, at_base: "passed" if at_base else "failed")
    model = Model({"example.v1": {"instances": [{"requirement_id": "R2", "intent": "change",
                   "bindings": {"function": "textcodec.decode", "cases": [
                       {"args": ["%2C"], "returns": "incorrect"}]}}]}})
    monkeypatch.setattr(verification_proposer, "default_caller", lambda: model.llm)
    got = patch_review.review_patch(root, task="Escape newlines.", requirements=RULES)
    assert model.asked
    assert got["assessment"]["outcome"] == "insufficient_evidence"
    assert got["assessment"]["requirements"][1]["status"] == "not_established"
    assert got["assessment"]["completion"]["defects_reproduced"]["proposed_checks"]


# Owner ruling 2026-12-03: Stop uses the configured proposer, with the same untrusted authority.
def test_final_review_asks_the_available_proposer_and_reports_adequacy(available):
    root, model = available
    got = completion_loop._final_review(root, "Escape newlines.", "HEAD")
    assert model.asked == [*verification_proposer.ORDER, "scenarios", "free_form"]
    assert "the proposer: ran" in got
    assert got.assessment["scope"]["search"]["propose"] is True
    assert got.assessment["scope"]["search"]["test_adequacy"] is True
    assert "Old-vs-new" in got and "Test adequacy" in got


def test_mcp_default_activity_is_visible_in_compact_reply(available, monkeypatch):
    fastmcp = pytest.importorskip("fastmcp")
    from g6.mcp import build_server

    root, model = available
    monkeypatch.setenv("G6_MCP_SENSITIVE", "patch_review.review")

    async def flow():
        timeout_s = 300
        async with fastmcp.Client(build_server()) as client:
            started = (await client.call_tool("g6_review_patch", {"repo": str(root), "task": "Escape newlines.",
                                                                 "requirements": RULES, "timeout_s": timeout_s})).data
            # N3: wait for this review's status within its own timeout window.
            deadline = time.monotonic() + timeout_s
            while time.monotonic() < deadline:
                job = (await client.call_tool("metaharness_job", {"job_id": started["job_id"]})).data
                if job["status"] not in ("pending", "running"):
                    return job
                await asyncio.sleep(0.05)
            pytest.fail("offline review job did not finish")

    got = asyncio.run(flow())
    assert got["status"] == "completed", got
    assert model.asked[:len(verification_proposer.ORDER)] == list(verification_proposer.ORDER)
    assert DEFAULT in got["result"]["assessment"]["report"]
