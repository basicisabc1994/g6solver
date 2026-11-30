# SPDX-License-Identifier: Apache-2.0
"""Lead's repair rulings, using recorded runs and offline model replies only."""
from __future__ import annotations

import io
import json
import time
import urllib.error
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.core import llm
from g6.core.llm import EmptyRetry, NoModel, OllamaCaller
from g6.harness import completion_loop, patch_report, patch_review
from g6.harness import verification_proposer as vp, verification_search as vs
from tests.harness.test_patch_review_off_path import _trial, decided
from tests.harness.test_verification_proposer import (
    CODEC, CODEC_PATCH, RULES, Model, Runs, Tiers, _activities, _repo, result,
)

DEFAULT = "the proposer (default: a model was available)"
LIMIT = ("Limit: a model request that is already sent cannot be interrupted; a request slower than the share it "
         "was admitted under makes the review end late by that request's overrun.")
LATCH = ("Limit: one step has one consent latch. An LLMError that reaches the step's handler after G6's guard told "
         "of a sharing refusal in the same step is reported as that refusal, whatever raised it. This review asks "
         "no model, so it adds no refusal to the latch.")


class Clock:
    def __init__(self, monkeypatch):
        self.offset, real = 0.0, time.monotonic
        monkeypatch.setattr(time, "monotonic", lambda: real() + self.offset)

    def move(self, seconds):
        self.offset += seconds


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.delenv("G6_DISABLE_LLM", raising=False)
    monkeypatch.setattr(vp, "boundary", lambda root: "")
    Tiers(monkeypatch)
    Runs(monkeypatch)
    return _repo(tmp_path, CODEC, {"textcodec.py": CODEC_PATCH})


def review(root, **kwargs):
    return patch_review.review_patch(root, task="Escape newlines.", requirements=RULES, **kwargs)


def default(got):
    return next(a for a in _activities(got) if a["activity"] == DEFAULT)


def stages(got):
    return _activities(got, "proposer stage")


@pytest.mark.parametrize("search", [None, {"propose": True}])
@pytest.mark.parametrize("regress", [False, True])
def test_order(tmp_path, monkeypatch, search, regress):
    turns = []
    monkeypatch.setattr(vp, "boundary", lambda root: "")
    Runs(monkeypatch)
    root = _repo(tmp_path, {**CODEC, "test_other.py": "from textcodec import decode\n"
                           "def test_other():\n    assert decode('a') == 'a'\n"}, {"textcodec.py": CODEC_PATCH})

    def execute(root, ids, *, change=None, **kwargs):
        turns.append("replay" if change is not None else "tier2" if "test_other.py" in ids else "tier1")
        if change is not None:
            return {rel: {**result(failed=["test_other.py::test_other"]), "baseline": "passed", "patched": "failed"}
                    for rel in ids}
        return result(failed=["test_other.py::test_other"]) if regress and "test_other.py" in ids else result(ids)

    monkeypatch.setattr(patch_review, "_execute", execute)
    monkeypatch.setattr(patch_review, "_execute_at_base", lambda change, ids, **kwargs: result(ids))
    # Record the base step even when a reproduced tier-2 defect makes its real implementation skip.
    base = patch_review._at_base

    def at_base(*args, **kwargs):
        turns.append("base")
        return base(*args, **kwargs)

    monkeypatch.setattr(patch_review, "_at_base", at_base)
    model = Model({stage: lambda request: turns.append("model") or {"instances": []} for stage in vp.ORDER})
    got = review(root, llm=model.llm, search=search)
    assert got["assessment"]
    assert {"tier1", "tier2", "base"} | ({"replay"} if regress else set()) <= set(turns)
    assert max(i for i, turn in enumerate(turns) if turn != "model") < turns.index("model"), turns


def test_admit(setup, monkeypatch):
    clock = Clock(monkeypatch)
    model = Model({stage: lambda request: clock.move(75) or {"instances": []} for stage in vp.ORDER})
    got = review(setup, llm=model.llm, timeout_s=300)
    assert len(model.asked) == 3, model.asked
    assert got["assessment"]["scope"]["search"]["model_calls"] == 3
    assert got["assessment"]["scope"]["seconds"] <= 300
    assert all(a["result"] == "skipped" and a["reason"] == vs.OUT_OF_TIME for a in stages(got)[3:])


def test_floor(setup, monkeypatch):
    clock = Clock(monkeypatch)
    monkeypatch.setattr(patch_review, "_execute", lambda root, ids, **kwargs: clock.move(260) or result(ids))
    model = Model()
    got = review(setup, llm=model.llm, timeout_s=300)
    assert model.asked == []
    assert default(got)["result"] == "skipped" and default(got)["reason"] == vs.OUT_OF_TIME


def test_retry(setup, monkeypatch):
    clock = Clock(monkeypatch)
    model = Model({vp.ORDER[0]: lambda request: clock.move(150) or "not json"})
    got = review(setup, llm=model.llm, timeout_s=300)
    assert len(model.asked) == 1, model.asked
    assert stages(got)[0]["result"] == "skipped" and stages(got)[0]["reason"] == vs.OUT_OF_TIME
    assert got["assessment"]["scope"]["search"]["model_calls"] == 1


@pytest.mark.parametrize("raises", [False, True])
def test_timeout(setup, monkeypatch, raises):
    raw = OllamaCaller(base_url="http://127.0.0.1:11434", timeout=600)
    sent = []

    def post(url, body, headers, timeout):
        sent.append(timeout)
        if raises:
            raise llm.LLMError("offline request failure")
        stage = json.loads(json.loads(body["messages"][-1]["content"])["input"])["stage"]
        return {"message": {"content": json.dumps(Model.EMPTY.get(stage, {"instances": []}))}}

    monkeypatch.setattr(llm, "_post_json", post)
    monkeypatch.setattr(vp, "default_caller", lambda: EmptyRetry(raw))
    review(setup, timeout_s=300)
    assert sent and all(0 < value <= 300 - vp.RESERVE_S for value in sent), sent
    assert raw.timeout == 600


def test_nokey(setup, key_file, monkeypatch):
    key_file("G6_LLM_PROVIDER=anthropic\n")
    posted = []
    monkeypatch.setattr(llm, "_post_json", lambda *args: posted.append(args))
    plain = review(setup, search={"propose": False})
    got = review(setup)
    assert got["assessment"]["scope"]["search"]["model_calls"] == 0
    assert decided(got) == decided(plain) and posted == []
    activity = next(a for a in _activities(got) if a["activity"] == "the proposer")
    assert activity["result"] == "skipped" and "ANTHROPIC_API_KEY" in activity["reason"]
    assert "the proposer: skipped (" in got["assessment"]["report"]
    got = review(setup, search={"propose": True}, llm=vp.default_caller())
    assert all(a["result"] == "skipped" and "ANTHROPIC_API_KEY" in a["reason"] for a in stages(got))
    assert got["assessment"]["scope"]["search"]["model_calls"] == 0
    assert not any(e["sent"] for e in got["assessment"]["completion"]["model_exchanges"])


@pytest.mark.parametrize("provider,reason", [("anthropc", "anthropc"), ("openai", "explicit model name")])
def test_unknown(setup, key_file, provider, reason):
    key_file(f"G6_LLM_PROVIDER={provider}\n")
    plain = review(setup, search={"propose": False})
    got = review(setup)
    assert decided(got) == decided(plain)
    assert not any(a.get("stopped") for a in _activities(got))
    activity = next(a for a in _activities(got) if a["activity"] == "the proposer")
    assert activity["result"] == "skipped" and reason in activity["reason"]


@pytest.mark.parametrize("search", [None, {"propose": True}])
def test_nochange(tmp_path, monkeypatch, search):
    Tiers(monkeypatch)
    monkeypatch.setattr(vp, "boundary", lambda root: "")
    root = _repo(tmp_path, CODEC, {})
    model = Model()
    got = review(root, llm=model.llm, search=search)
    assert model.asked == []
    assert "no_change" in {r["code"] for r in got["assessment"]["reasons"]}
    assert all(a["result"] == "skipped" and a["reason"] == patch_review.NO_CHANGE_SKIP for a in stages(got))
    if search is None:
        assert default(got)["reason"] == patch_review.NO_CHANGE_SKIP


def test_trial(monkeypatch):
    Tiers(monkeypatch)
    Runs(monkeypatch)
    monkeypatch.setattr(vp, "boundary", lambda root: "")
    model = Model()
    monkeypatch.setattr(vp, "default_caller", lambda: model.llm)
    record = _trial().run()
    assert model.asked == []
    assert record["model_calls"] == 0


def test_shape(setup):
    got = review(setup, llm=NoModel())
    assert "model_exchanges" not in got["assessment"]["completion"]
    assert any(a["activity"] == "the proposer" and a["result"] == "skipped" for a in _activities(got))
    got = review(setup, llm=NoModel(), search={"propose": True})
    assert got["assessment"]["completion"]["model_exchanges"] == []
    got = review(setup, llm=Model().llm)
    assert len(got["assessment"]["completion"]["model_exchanges"]) == 8


@pytest.mark.parametrize("calls,words", [(8, "Model calls: 8."), (0, "No model was asked."),
                                         (None, "Model calls: not recorded."), (True, "Model calls: not recorded.")])
def test_card(calls, words):
    from g6.harness.workflow import evidence
    from tests.workflow.kit import event

    held = event("a" * 32, "review_finished", data={"checks_run": 1, "stated_checks": 1, "model_calls": calls})
    text = patch_report.card_lines(patch_report.card({"workflow_evidence": evidence.bundle([held])}))[0]
    assert words in text, text


def test_m09(setup, monkeypatch):
    def broken(*args, **kwargs):
        raise ValueError("offline build failure")

    monkeypatch.setattr(vp, "Proposer", broken)
    got = review(setup, llm=Model().llm)
    assert default(got)["result"] == "skipped" and "offline build failure" in default(got)["reason"]
    assert DEFAULT + ": skipped (" in got["assessment"]["report"]


def test_m11(setup, monkeypatch):
    monkeypatch.setattr(vp, "boundary", lambda root: "offline unavailable boundary")
    model = Model()
    got = review(setup, llm=model.llm)
    assert model.asked == []
    assert default(got)["result"] == "skipped" and "no operating-system boundary" in default(got)["reason"]
    assert DEFAULT + ": ran" not in got["assessment"]["report"]


def test_m20(setup):
    got = review(setup, llm=NoModel())
    assert "the proposer: skipped (" in got["assessment"]["report"]


def test_m21(setup, monkeypatch):
    monkeypatch.setattr(vp, "boundary", lambda root: "offline unavailable boundary")
    for caller, name in ((NoModel(), "the proposer"), (Model().llm, DEFAULT)):
        got = review(setup, llm=caller)
        assert name + ": skipped (" in got["assessment"]["report"]
        assert name + ": ran" not in got["assessment"]["report"]


def test_limit():
    assert LIMIT in " ".join(vp.__doc__.split())
    assert LATCH in " ".join(completion_loop._final_review.__doc__.split())


def test_final_review_optout_without_repository(monkeypatch):
    asked = []
    monkeypatch.setattr(completion_loop, "review_patch", lambda *args, **kwargs: asked.append(kwargs) or {})
    completion_loop._final_review(Path.cwd(), "A fixture task", "HEAD")
    assert asked[0].get("search") == {"propose": False}


def unit_proposer(monkeypatch, caller, *, seconds=300):
    """Exercise request admission without repository setup or a provider send."""
    monkeypatch.setattr(vp, "boundary", lambda root: "")
    monkeypatch.setattr(vp, "context", lambda *args, **kwargs: vp.RepositoryContext("{}", (), ()))
    return vp.Proposer(Path.cwd(), None, [SimpleNamespace(id="R1", text="A fixture requirement")],
                       vs.search_config({"propose": True}), llm=caller, deadline=time.monotonic() + seconds, room=20)


def finish(proposer):
    proposer.templates()
    return proposer.rest(set())


def test_admit_without_repository(monkeypatch):
    clock = Clock(monkeypatch)
    model = Model({stage: lambda request: clock.move(75) or {"instances": []} for stage in vp.ORDER})
    found = finish(unit_proposer(monkeypatch, model.llm))
    assert len(model.asked) == found.calls == 3
    assert all(a["result"] == "skipped" and a["reason"] == vs.OUT_OF_TIME
               for a in found.activities if a["activity"] == "proposer stage" and a["stage"] not in vp.ORDER[:3])


def test_floor_without_repository(monkeypatch):
    model = Model()
    found = finish(unit_proposer(monkeypatch, model.llm, seconds=40))
    assert model.asked == [] and found.calls == 0
    assert found.exchanges == []
    assert all(a["reason"] == vs.OUT_OF_TIME for a in found.activities)


@pytest.mark.parametrize("status", [429, 503])
@pytest.mark.parametrize("timeout,wait_s,refused", [(600, 1, True), (20, 1, False), (20, 260, True)])
def test_rate_limit_share_without_repository(monkeypatch, status, timeout, wait_s, refused):
    clock = Clock(monkeypatch)
    raw = OllamaCaller(base_url="http://127.0.0.1:11434", timeout=timeout)
    limits = unit_proposer(monkeypatch, raw).limits
    attempts = []

    def opened(director, request, data=None, timeout=None):
        attempts.append((timeout, limits.deadline - vp.RESERVE_S - time.monotonic()))
        clock.move(1)
        if len(attempts) == 1:
            raise urllib.error.HTTPError(request.full_url, status, "busy", {"Retry-After": "1"}, io.BytesIO())
        return io.BytesIO(b'{"message": {"content": "ok"}}')

    monkeypatch.setattr(llm.urllib.request.OpenerDirector, "open", opened)
    monkeypatch.setattr(llm, "_sleep", lambda seconds: clock.move(wait_s))
    if refused:
        with pytest.raises(vp.BudgetExhausted, match=vs.OUT_OF_TIME):
            limits.complete("s", "u")
        assert len(attempts) == 1
        assert limits.calls[-1]["limit"] == "max_wall_clock_s"
        assert limits.calls[-1]["sent"] is True
    else:
        assert limits.complete("s", "u") == "ok"
        assert len(attempts) == 2
    assert attempts[0][0] <= 280
    assert all(timeout <= share_left for timeout, share_left in attempts[1:])
    assert raw.timeout == timeout


def test_retry_without_repository(monkeypatch):
    clock = Clock(monkeypatch)
    model = Model({vp.ORDER[0]: lambda request: clock.move(150) or "not json"})
    found = finish(unit_proposer(monkeypatch, model.llm))
    assert len(model.asked) == found.calls == 1
    first = next(a for a in found.activities if a["activity"] == "proposer stage")
    assert first["result"] == "skipped" and first["reason"] == vs.OUT_OF_TIME
    assert found.exchanges[-1]["sent"] is False


@pytest.mark.parametrize("raises", [False, True])
def test_timeout_without_repository(monkeypatch, raises):
    raw, sent = OllamaCaller(base_url="http://127.0.0.1:11434", timeout=600), []

    def post(url, body, headers, timeout):
        sent.append(timeout)
        if raises:
            raise llm.LLMError("offline failure")
        stage = json.loads(json.loads(body["messages"][-1]["content"])["input"])["stage"]
        return {"message": {"content": json.dumps(Model.EMPTY.get(stage, {"instances": []}))}}

    monkeypatch.setattr(llm, "_post_json", post)
    finish(unit_proposer(monkeypatch, EmptyRetry(raw)))
    assert sent and all(0 < value <= 280 for value in sent), sent
    assert raw.timeout == 600


def test_reason_mark_without_repository():
    caller = SimpleNamespace(reason="ANTHROPIC_API_KEY is absent", complete=lambda *args: pytest.fail("sent"))
    assert vp.unavailable(caller) == "the configured model cannot be used: ANTHROPIC_API_KEY is absent"


def test_shape_without_repository():
    proposals = vp.Proposals()
    # A default-selection skip is the only construction that suppresses exchanges.
    proposals.built = False
    proposals.activities.append({"activity": "the proposer", "result": "skipped"})
    got = vs.completion([], [], [], [], [], None, artifact="", base_commit="", proposals=proposals)
    assert "model_exchanges" not in got and got["activities"] == proposals.activities
    got = vs.completion([], [], [], [], [], None, artifact="", base_commit="", proposals=vp.Proposals())
    assert got["model_exchanges"] == []


def test_m20_report_without_repository():
    assessment = {"completion": {"activities": [
        {"activity": "the proposer", "result": "skipped", "reason": vp.unavailable(NoModel())}]}}
    assert "the proposer: skipped (" in "\n".join(patch_report._steps(assessment))


@pytest.mark.parametrize("name", ["the proposer", DEFAULT])
def test_m21_report_without_repository(name):
    assessment = {"completion": {"activities": [
        {"activity": name, "result": "skipped", "reason": "no operating-system boundary"}]}}
    text = "\n".join(patch_report._steps(assessment))
    assert name + ": skipped (" in text and name + ": ran" not in text
