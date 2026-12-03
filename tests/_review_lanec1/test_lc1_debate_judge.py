"""``g6.debate.judge_agreement``: a model judge the release already had, moved onto the semantic reader by the merge.

On the release it asks ``llm`` once (``llm.complete(system, payload, max_tokens=max_tokens)``) and reads the first
JSON object in the reply (``g6.core.llm.extract_json``: "tolerates code fences and prose"). Each test below passes on
the release.
"""
from __future__ import annotations

import json

from g6.core.llm import FakeLLM, TimingLLMCaller
from g6.debate import Exchange, Transcript, judge_agreement

AGREEING = {"Ada": "The migration plan reduces downtime and the migration plan reduces cost.",
            "Bo": "The migration plan reduces downtime, so adopt the migration plan.",
            "Cy": "Adopt the migration plan because the migration plan reduces downtime and cost."}
VERDICT = {"agreement_level": "strong", "dominant_position": "Adopt the migration plan.", "dissenting_views": [],
           "rationale": "All three back the plan."}


def transcript() -> Transcript:
    return Transcript("Adopt the migration plan?",
                      exchanges=tuple(Exchange(name, "proposer", 1, text) for name, text in AGREEING.items()))


def test_a_judges_reply_in_a_code_fence_is_still_read():
    """What a real model commonly returns for "reply with JSON": the object inside a ```json fence."""
    judge = FakeLLM(default="```json\n" + json.dumps(VERDICT) + "\n```")
    result = judge_agreement(transcript(), judge)
    assert len(judge.calls) == 1
    assert (result.judge, result.level) == ("applied", "strong"), result.error


def test_a_judges_reply_with_a_sentence_before_the_object_is_still_read():
    judge = FakeLLM(default="Here is my reading.\n" + json.dumps(VERDICT))
    result = judge_agreement(transcript(), judge)
    assert (result.judge, result.level) == ("applied", "strong"), result.error


def test_a_callers_own_model_object_is_asked():
    """``g6.core.llm``: "a coding agent driving G6 can pass its own caller". A caller of a class G6 does not know is no
    longer asked at all: the judge is reported as failed with "consent not given", and nothing was sent anywhere."""
    class Mine:
        def __init__(self):
            self.calls = 0

        def complete(self, system, user, *, max_tokens=2048):
            self.calls += 1
            return json.dumps(VERDICT)

    mine = Mine()
    result = judge_agreement(transcript(), mine)
    assert mine.calls == 1
    assert result.judge == "applied", result.error


def test_max_tokens_reaches_the_model(monkeypatch):
    """``judge_agreement(transcript, llm, *, max_tokens=...)`` is still in the signature; the value is now dropped
    (the reader always asks for 2048). The judge is a plain FakeLLM, whose class method is wrapped to record it."""
    seen = []
    original = FakeLLM.complete

    def recording(self, system, user, *, max_tokens=2048):
        seen.append(max_tokens)
        return original(self, system, user, max_tokens=max_tokens)

    monkeypatch.setattr(FakeLLM, "complete", recording)
    result = judge_agreement(transcript(), FakeLLM(default=json.dumps(VERDICT)), max_tokens=300)
    assert result.judge == "applied", result.error
    assert seen == [300]


def test_a_judge_with_a_blank_rationale_leaves_the_floor_standing():
    """``judge_agreement``'s docstring, on both trees: "a failed call or a malformed reply leaves the floor standing,
    marked ``degraded``". A rationale of one space passes the new reply schema (``min_length=1``) and then
    ``_read_reply`` raises outside any handler: the call raises ValueError."""
    judge = FakeLLM(default=json.dumps({**VERDICT, "rationale": " "}))
    result = judge_agreement(transcript(), judge)
    assert (result.judge, result.level) == ("degraded", result.floor.level)


def test_a_judge_that_cannot_be_called_still_says_why():
    """A provider with no key "fails by name, says where the key goes" (``g6.core.llm``). The release puts that in
    the result's ``error`` and so on the warning card ("The model judge failed (...)"). Here it is "model failed"."""
    from g6.core.llm import UnusableModel

    result = judge_agreement(transcript(), UnusableModel("G6_E_NO_MODEL: ANTHROPIC_API_KEY is not in the key file"))
    assert result.judge == "degraded"
    assert "ANTHROPIC_API_KEY" in result.error, result.error


def test_an_offline_judge_behind_a_wrapper_still_answers_with_model_calls_switched_off(monkeypatch):
    """Commit cf775aec: "Preserve offline FakeLLM examples while the disable switch still blocks real backends".
    It preserves only a bare FakeLLM: the same stand-in behind one of G6's own wrappers (a timer here) is refused."""
    monkeypatch.setenv("G6_DISABLE_LLM", "1")
    inner = FakeLLM(default=json.dumps(VERDICT))
    result = judge_agreement(transcript(), TimingLLMCaller(inner, lambda seconds: None))
    assert len(inner.calls) == 1
    assert result.judge == "applied", result.error
