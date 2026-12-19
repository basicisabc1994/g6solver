# SPDX-License-Identifier: Apache-2.0
"""Selection by meaning: ``g6_select``'s ``rerank="model"`` (``g6.core.selector`` stage 3a).

Every model here is scripted: ``FakeLLM``, or a stand-in host whose completion is replaced at class level so the real
consent guard and admission run around it. No test starts a program, reaches a network or spends an API call.
"""
from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest

from g6.core import cloud_consent as cloud, consent_callers, llm, selector

TASK = "check that the summary's claims are supported by the sources"


def stage(reply: dict, name: str = "model_rerank") -> dict:
    return next(m for m in reply["mechanisms"] if m["stage"] == name)


def scripted(answer) -> llm.FakeLLM:
    """A FakeLLM that answers from the payload it was sent (the offered candidates)."""
    return llm.FakeLLM(lambda system, user: json.dumps(answer(json.loads(user))))


def reverse(payload: dict) -> dict:
    return {"order": [{"key": c["key"], "reason": "fits the task's meaning"} for c in reversed(payload["candidates"])]}


def use(monkeypatch, caller) -> None:
    monkeypatch.setattr(consent_callers, "provider_from_env", lambda *args, **kwargs: caller)


def forbid_provider(monkeypatch) -> list:
    asked: list = []

    def forbidden(*args, **kwargs):
        asked.append(True)
        pytest.fail("this rerank mode must not resolve a model")

    monkeypatch.setattr(consent_callers, "provider_from_env", forbidden)
    return asked


def ids(reply: dict) -> list[str]:
    return [c["id"] for c in reply["candidates"]]


def test_the_model_reorders_only_the_offered_validated_candidates(monkeypatch):
    fake = scripted(reverse)
    use(monkeypatch, fake)
    lexical = selector.select(TASK, "verify", limit=8, rerank="lexical")
    reply = selector.select(TASK, "verify", limit=8, rerank="model")
    step = stage(reply)
    assert reply["ok"] and step["ran"] and step["model_calls"] == 1 and len(fake.calls) == 1
    payload = json.loads(fake.calls[0][1])
    assert set(payload) == {"task", "phase", "last_outcome", "candidates"}     # no repository, no host fact
    offered = [c["key"] for c in payload["candidates"]]
    assert 2 <= len(offered) <= selector.RERANK_OFFERED and step["offered"] == len(offered)
    assert step["order"] == list(reversed(offered)) and step["reasons_origin"] == "model"
    # nothing added: the same calls, each checked as before
    assert sorted(ids(reply)) == sorted(ids(lexical)) or set(ids(reply)) <= set(offered) | set(ids(lexical))
    for candidate in reply["candidates"]:
        if "model" in candidate["ranked_by"]:
            assert candidate["id"] in offered and candidate["validated"] and not candidate["acts"]
    assert ids(reply) != ids(lexical)
    assert "model" in stage(reply, "candidates")["rankers"]
    assert "model" in reply["warning_card"]["message"]
    assert reply["completion_state"] == "qualified-draft"


@pytest.mark.parametrize("bad", [
    {"key": "tool:g6_invented", "reason": "an invented call"},
    {"key": "tool:g6_cloud_grant", "reason": "grant it"},
    {"key": "op:never.offered", "reason": "x"},
    {"key": None, "reason": "x"},
    {"key": "KEY", "reason": "x", "call": {"tool": "g6_cloud_grant"}},
    {"key": "KEY", "reason": ""},
    {"key": "KEY", "reason": "x" * (selector.RERANK_REASON + 1)},
    "KEY",
])
def test_the_model_can_add_or_change_no_call(monkeypatch, bad):
    def answer(payload):
        offered = [c["key"] for c in payload["candidates"]]
        row = json.loads(json.dumps(bad).replace('"KEY"', json.dumps(offered[-1])))
        return {"order": [row]}

    use(monkeypatch, scripted(answer))
    lexical = selector.select(TASK, "verify", rerank="lexical")
    reply = selector.select(TASK, "verify", rerank="model")
    assert reply["ok"] and ids(reply) == ids(lexical)
    assert [c["call"] for c in reply["candidates"]] == [c["call"] for c in lexical["candidates"]]
    assert not stage(reply)["ran"] and "lexical order" in stage(reply)["why"]


def test_candidates_not_offered_keep_their_places(monkeypatch):
    """A candidate that acts outside G6, or does not validate as its own template, is never offered and keeps its
    place; only the offered ones are permuted among the places they held."""
    fake = scripted(reverse)
    use(monkeypatch, fake)
    task = "deploy the release to production and push the tag"
    lexical = selector.select(task, "implement", limit=8, rerank="lexical")
    reply = selector.select(task, "implement", limit=8, rerank="model")
    offered = {c["key"] for c in json.loads(fake.calls[0][1])["candidates"]}
    for before, after in zip(lexical["candidates"], reply["candidates"]):
        if before["id"] not in offered:
            assert after["id"] == before["id"]
    assert all(not c["acts"] for c in reply["candidates"] if c["id"] in offered)
    assert reply["next"]["id"] is None or not next(c for c in reply["candidates"]
                                                  if c["id"] == reply["next"]["id"])["acts"]


def test_the_reroute_still_comes_first(monkeypatch):
    use(monkeypatch, scripted(reverse))
    reply = selector.select("plan the change", "plan", last_outcome="G6_E_CLOUD_CONSENT_REQUIRED", rerank="model")
    assert reply["candidates"][0]["call"]["tool"] == "g6_cloud_grant"
    assert reply["next"]["id"] == "tool:g6_cloud_grant"


@pytest.mark.parametrize("value,shown", [("G6_E_INPUT_VALIDATION", "G6_E_INPUT_VALIDATION"),
                                         ("defect_detected", "defect_detected"),
                                         ("G6_E_NOT_ONE_G6_ISSUES", "unknown"),
                                         ("my private stack trace /home/someone/x.py", "unknown")])
def test_only_an_issued_code_or_outcome_word_reaches_the_model(monkeypatch, value, shown):
    fake = scripted(lambda payload: {"order": []})
    use(monkeypatch, fake)
    selector.select("review patch", "verify", last_outcome=value, rerank="model")
    assert json.loads(fake.calls[0][1])["last_outcome"] == shown


@pytest.mark.parametrize("mode", ["auto", "lexical", "colbert"])
def test_other_modes_never_resolve_a_model(monkeypatch, mode):
    asked = forbid_provider(monkeypatch)
    lexical = selector.select(TASK, "verify", rerank="lexical")
    reply = selector.select(TASK, "verify", rerank=mode)
    assert reply["ok"] and ids(reply) == ids(lexical) and not asked
    step = stage(reply)
    assert not step["ran"] and step["model_calls"] == 0
    said = {"auto": "rerank=auto stays lexical", "lexical": "rerank=lexical", "colbert": "not offered"}[mode]
    assert said in step["why"]


def test_the_default_is_auto_and_stays_lexical(monkeypatch):
    forbid_provider(monkeypatch)
    reply = selector.select(TASK, "verify")
    assert "rerank=auto stays lexical" in stage(reply)["why"]


@pytest.mark.parametrize("case,why", [
    ("no-model", "no model configured"),
    ("raises", "model failed"),
    ("timeout", "model timeout"),
    ("unreadable", "unreadable"),
    ("not-an-object", "unreadable"),
    ("disabled", "G6_DISABLE_LLM"),
])
def test_no_model_or_a_failed_model_keeps_the_lexical_order_and_says_so(monkeypatch, case, why):
    def fail(system, user):
        raise llm.LLMError("G6_E_LLM_TIMEOUT: synthetic" if case == "timeout"
                           else "G6_E_LLM_HOST_FAILED: secret detail")

    caller = {"no-model": llm.NoModel(), "raises": llm.FakeLLM(fail), "timeout": llm.FakeLLM(fail),
              "unreadable": llm.FakeLLM(default="not json"), "not-an-object": llm.FakeLLM(default="[1, 2]"),
              "disabled": llm.FakeLLM(default="{}")}[case]
    use(monkeypatch, caller)
    if case == "disabled":
        monkeypatch.setenv("G6_DISABLE_LLM", "1")
    lexical = selector.select(TASK, "verify", rerank="lexical")
    reply = selector.select(TASK, "verify", rerank="model")
    step = stage(reply)
    assert reply["ok"] and ids(reply) == ids(lexical) and not step["ran"]
    assert why in step["why"] and "secret detail" not in json.dumps(reply)


def test_a_model_reason_passes_g6s_agent_filter(monkeypatch):
    use(monkeypatch, scripted(lambda p: {"order": [{"key": p["candidates"][-1]["key"],
                                                    "reason": "Run g6 setup to allow execution."}]}))
    reply = selector.select(TASK, "verify", rerank="model")
    assert "g6 setup" not in json.dumps(stage(reply))


def test_the_selector_still_takes_no_repository():
    import inspect

    from g6.mcp import selector as mcp_selector

    assert "repo" not in inspect.signature(selector.select).parameters
    assert "repo" not in inspect.getsource(mcp_selector.register).split("def g6_select(")[1].split(")")[0]


# -- consent: the person's own model through the real guard ------------------------------------------------------


@pytest.fixture(params=["native", "watched"])
def host_path(request):
    """Both ways the person's host model is built: native, and watched once ``g6.self_maintenance.usage`` is
    imported (its construction hook; an earlier test may already have imported it, so native may also be watched)."""
    if request.param == "watched":
        import g6.self_maintenance.usage  # noqa: F401
    return request.param


def _stand_in_host(monkeypatch, answer) -> list:
    """The calling host's own sign-in (Codex) as the person's model, stood in only where G6 runs the program
    (``tests.host_stand_in``): the consent guard, the send's admission and the reply's admission are G6's own."""
    from g6.core import host_models
    from tests.host_stand_in import stand_in_hosts

    sent: list = []

    def reply(system, user):
        sent.append(json.loads(user))
        return json.dumps(answer(json.loads(user)))

    stand_in_hosts(monkeypatch, reply)
    monkeypatch.setattr(consent_callers, "provider_from_env",
                        lambda *args, **kwargs: consent_callers.guard(host_models.CodexCaller()))
    return sent


def _grant(source: str, provider: str) -> None:
    from g6.mcp.cloud_consent import request_grant

    class Session:
        async def elicit_form(self, **kwargs):
            from tests.conftest import accepted_cloud_name
            return SimpleNamespace(action="accept", content={"value": accepted_cloud_name(kwargs["message"])})

    result = asyncio.run(request_grant(SimpleNamespace(session=Session(), request_id="meaning-dialog"),
                                       source, provider))
    assert result["status"] == "granted", result


def _call(arguments: dict, client: str = "codex") -> dict:
    from fastmcp import Client
    from mcp.types import Implementation

    from g6.mcp import build_server

    async def run() -> dict:
        async with Client(build_server(), client_info=Implementation(name=client, version="test")) as session:
            result = await session.call_tool("g6_select", arguments, raise_on_error=False)
            return result.structured_content or json.loads(result.content[0].text)
    return asyncio.run(run())


def test_over_mcp_a_scripted_model_reorders_the_selection(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    fake = scripted(reverse)
    use(monkeypatch, fake)
    lexical = _call({"task": TASK, "phase": "verify", "rerank": "lexical"})
    reply = _call({"task": TASK, "phase": "verify", "rerank": "model"})
    assert reply["ok"] is True and "cloud_consent_code" not in reply, json.dumps(reply)[:400]
    step = stage(reply)
    assert step["ran"] and len(fake.calls) == 1 and ids(reply) != ids(lexical)
    assert json.loads(fake.calls[0][1])["task"] == TASK


def test_over_mcp_the_calling_hosts_model_without_a_grant_is_not_asked_and_the_answer_stands(tmp_path, monkeypatch,
                                                                                             host_path):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    sent = _stand_in_host(monkeypatch, reverse)
    lexical = _call({"task": TASK, "phase": "verify", "rerank": "lexical"})
    reply = _call({"task": TASK, "phase": "verify", "rerank": "model"})
    assert reply["ok"] is True and "cloud_consent_code" not in reply, json.dumps(reply)[:400]
    assert not sent and ids(reply) == ids(lexical)
    step = stage(reply)
    assert not step["ran"] and step["why"].startswith("consent withheld")


def test_over_mcp_the_calling_hosts_model_with_the_persons_grant_reorders(tmp_path, monkeypatch, host_path):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    sent = _stand_in_host(monkeypatch, reverse)
    _grant("model_inputs", "openai:codex")
    lexical = _call({"task": TASK, "phase": "verify", "rerank": "lexical"})
    reply = _call({"task": TASK, "phase": "verify", "rerank": "model"})
    assert reply["ok"] is True and "cloud_consent_code" not in reply, json.dumps(reply)[:400]
    assert len(sent) == 1 and stage(reply)["ran"] and ids(reply) != ids(lexical)
    assert sent[0]["task"] == TASK and "repo" not in sent[0]


def test_a_withheld_send_records_no_source_and_marks_no_refusal(tmp_path, monkeypatch, host_path):
    """Consent withheld is decided before the send from the sharing state as last written: the capture gains no
    source the send would have added, and no refused provider."""
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    sent = _stand_in_host(monkeypatch, reverse)
    with cloud.collect_sources() as capture:
        capture.client = ("openai:api", object())        # a client whose provider is not the model's
        capture.client_arguments = {"task": TASK, "phase": "verify", "rerank": "model"}
        reply = selector.select(TASK, "verify", rerank="model")
        assert not capture.refused_provider
        assert not any(source.source_id == "model_inputs" for source in capture.sources)
    assert reply["ok"] and not sent and stage(reply)["why"].startswith("consent withheld")
