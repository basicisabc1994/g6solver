"""The improvement prompt wrapper guards the exact prefixed send without contacting a model."""
import pytest

from g6.core import llm
from g6.harness import improvement
from g6.harness.improvement import _Prompted


def test_an_unknown_improvement_caller_is_refused_before_its_send():
    class Unknown:
        def complete(self, *args, **kwargs):
            pytest.fail("an unidentifiable improvement caller was sent source text")

    with pytest.raises(llm.LLMError):
        _Prompted(Unknown(), "profile").complete("instructions", "source")


def test_an_offline_improvement_caller_keeps_the_prefixed_request_and_token_limit(monkeypatch):
    from types import SimpleNamespace

    seen = []
    caller = object()
    def complete(system, user, *, max_tokens):
        seen.append((system, user, max_tokens))
        return "answer"
    def guard(inner):
        assert inner is caller
        return SimpleNamespace(complete=complete)
    monkeypatch.setattr(improvement, "guard", guard)
    assert _Prompted(caller, "profile").complete("instructions", "source", max_tokens=17) == "answer"
    assert seen == [("profile\n\ninstructions", "source", 17)]
