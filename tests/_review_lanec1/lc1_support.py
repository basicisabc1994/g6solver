"""Shared stand-ins for the lane-c1 review tests. No network, no real model, no host program.

``configured`` stands in for "the person has a model configured": it replaces what ``g6.core.llm.provider_from_env``
builds (the one door every default model in G6 comes through, on the base and on the review tree) with a recording
``FakeLLM``. Nothing is injected into any component: a test then calls the component exactly as a hook, a reply or a
library user would, and reads whether that stand-in was asked.
"""
from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace


def configured(monkeypatch, answers=None, default="OK"):
    """A recording FakeLLM as the configured model. ``answers``: reply by the semantic question's ``kind``."""
    from g6.core import llm

    answers = dict(answers or {})

    def responder(system: str, user: str) -> str:
        try:
            kind = json.loads(user).get("kind")
        except (ValueError, AttributeError):
            kind = None
        reply = answers.get(kind, answers.get("*", default))
        return reply if isinstance(reply, str) else json.dumps(reply)

    fake = llm.FakeLLM(responder)
    monkeypatch.setattr(llm, "provider_from_env", lambda *args, **kwargs: fake)
    return fake


def kinds(fake) -> list[str]:
    """The semantic question kinds the stand-in was asked, in order ("?" for a prompt of another shape)."""
    out = []
    for _, user in fake.calls:
        try:
            out.append(str(json.loads(user).get("kind", "?")))
        except (ValueError, AttributeError):
            out.append("?")
    return out


def grant(source: str, provider: str) -> None:
    """One grant through the release's own accepting-dialog path (as the tree's ``accepted_cloud_dialog`` fixture)."""
    from g6.mcp.cloud_consent import request_grant

    class Session:
        async def elicit_form(self, **kwargs):
            assert "cannot be recalled" in kwargs["message"]
            return SimpleNamespace(action="accept", content={"value": "Fixture person"})

    result = asyncio.run(request_grant(SimpleNamespace(session=Session(), request_id="lc1-dialog"), source, provider))
    assert result["status"] == "granted", result
