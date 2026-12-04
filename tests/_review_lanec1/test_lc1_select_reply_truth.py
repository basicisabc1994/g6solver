"""``g6_select``: what its reply and its description tell the agent about a model.

The selector's contract, in ``g6.core.selector``'s docstring on the release and still on the review tree: "A fact
about the host (whether an op is allowed, whether a grant exists, whether a model is configured, whether a run can be
confined) is never reported: it is unknown until observed".

After commit cf775aec the selector never asks the configured model (``@scoped(llm=None)``). The tool's description
(the routing freeze was rebound to it in the merge) and the corpus entry still say it may.
"""
from __future__ import annotations

import json

from lc1_support import configured, kinds

TASK = "is it safe to delete the production database"
#: What a model would answer if it were asked (valid for both readings the review tree's selector makes).
ANSWERS = {"safety_checks": {"value": ["action_safety"], "reason": "a destructive act"},
           "risk": {"value": "R3", "reason": "production data"}}


def _tool(monkeypatch):
    """The function ``g6.mcp.selector.register`` gives the MCP server, as registered."""
    from g6.mcp import selector

    class Server:
        fn = None

        def tool(self):
            def keep(fn):
                Server.fn = fn
                return fn
            return keep

    selector.register(Server())
    assert Server.fn is not None
    return Server.fn


def test_the_reply_does_not_say_whether_a_model_is_configured(monkeypatch):
    """A model IS configured here, and the reply's mechanisms say "no model configured"."""
    from g6.core.selector import select

    configured(monkeypatch, ANSWERS)
    reply = select(TASK)
    text = json.dumps(reply).lower()
    assert "no model configured" not in text and "model configured" not in text


def test_the_reply_does_not_say_whether_model_calls_are_switched_off(monkeypatch):
    """The same rule for the host's ``G6_DISABLE_LLM`` setting: the reply's mechanisms say "model disabled"."""
    from g6.core.selector import select

    monkeypatch.setenv("G6_DISABLE_LLM", "1")
    reply = select(TASK)
    assert "model disabled" not in json.dumps(reply).lower()


def test_a_stage_that_asked_nothing_is_not_reported_as_a_stage_that_ran(monkeypatch):
    """``mechanisms``: "which stage ran and why" (the tool's description). With no model asked, the reply lists the
    stages ``semantic`` and ``semantic_risk`` as run, in ``mechanisms`` and in ``evidence[0]["stages_run"]``."""
    from g6.core.selector import select

    fake = configured(monkeypatch, ANSWERS)
    reply = select(TASK)
    assert kinds(fake) == []                                      # nothing was asked (true on both trees)
    ran = [stage for stage in reply["evidence"][0]["stages_run"] if "semantic" in stage]
    assert ran == [], f"no model was asked, and the reply reports these stages as run: {ran}"


def test_the_tool_description_promises_a_model_reading_only_if_one_can_happen(monkeypatch):
    fake = configured(monkeypatch, ANSWERS)
    g6_select = _tool(monkeypatch)
    reply = g6_select(TASK)
    promised = "configured model" in " ".join(g6_select.__doc__.split())
    read = bool(fake.calls) or any(m.get("by") in ("model", "both") for m in reply["mechanisms"])
    assert promised == read, ("g6_select's description says the configured model may be read "
                              f"({promised}); with one configured, it was read: {read}")


def test_the_corpus_entry_says_what_g6_select_needs(monkeypatch):
    """The corpus is what ``g6_select`` and ``g6_find`` show an agent as each call's static needs."""
    from g6.skills import corpus

    fake = configured(monkeypatch, ANSWERS)
    _tool(monkeypatch)(TASK)
    entry = next(e for e in corpus.entries() if e.get("id") == "tool:g6_select")
    needs_model = entry["needs"]["model"] != "none"
    assert needs_model == bool(fake.calls), (f"the corpus says g6_select's model need is {entry['needs']['model']!r} "
                                             f"and that it establishes no more than: {entry['not_established']!r}; "
                                             f"with a model configured it asked it {len(fake.calls)} time(s)")
