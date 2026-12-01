"""The completion loop (the Stop hook and g6_review_until_clean) reads two replies itself: the agent's stop reply
(``asks``) and the critic's reply (``critic_report``). On the release both are read by fixed rules and ask no model.

Each test stands a FakeLLM in for the model the person configured (``lc1_support.configured``) and calls the function
as the loop does (``completion_loop._advance_inner`` -> ``asks(said)``; ``run_critic`` -> ``critic_report``), injecting
nothing into the loop.
"""
from __future__ import annotations

from lc1_support import configured, kinds

PROOF = "review 0123456789abcdef0123456789abcdef"


def test_reading_the_agents_stop_reply_asks_no_model(monkeypatch):
    fake = configured(monkeypatch, {"asks_question": {"value": True, "reason": "it sounds unsure"}})
    from g6.harness.completion_loop import asks

    asks("I left the code as it was. The change is not needed.")
    assert kinds(fake) == [], "the Stop hook's own reading of the agent's reply sent that reply to the configured model"


def test_a_question_mark_still_reads_as_a_question_whatever_a_model_says(monkeypatch):
    """The release's rule (asks.__doc__): "It reads punctuation and no wording ... Read as a refusal, a question
    writes a false rejection into the record the loop learns from"."""
    configured(monkeypatch, {"asks_question": {"value": False, "reason": "a statement"}})
    from g6.harness.completion_loop import asks

    assert asks("Which of the two files should I change?") is True


def test_a_refusal_with_no_question_mark_is_not_turned_into_a_wait_by_a_model(monkeypatch):
    configured(monkeypatch, {"asks_question": {"value": True, "reason": "it may want an answer"}})
    from g6.harness.completion_loop import asks

    assert asks("I will not make this change. It is finished.") is False


def test_a_critic_reply_with_no_verdict_is_not_a_clean_review(monkeypatch):
    """The critic quoted its token and never reached a verdict. On the release that is ``unreadable``, which ends the
    review as "no review" (``READ_VERDICTS``). Here another model (the configured one, not the critic) is asked what
    the reply meant, and its ``none`` is taken as the critic's verdict: the review ends clean."""
    fake = configured(monkeypatch, {"critic": {"value": {"verdict": "none", "rule": "totals add up", "why": "fine"},
                                               "reason": "the reviewer seems satisfied"}})
    from g6.harness.completion_loop import READ_VERDICTS, critic_report

    said = f"READ: {PROOF}\nRULE: totals must add up\nI read the patch and the parent files, and before I could reach a"
    found = critic_report(said, proof=PROOF)
    assert found["verdict"] not in READ_VERDICTS, f"a reply with no verdict was read as {found['verdict']!r}"
    assert kinds(fake) == []


def test_a_critic_reply_with_no_verdict_is_not_a_defect_with_a_test_another_model_wrote(monkeypatch):
    """The same reply, and the configured model answers ``defect`` with a test of its own: the loop would write that
    test beside the critic's and run it (``run_critic``: ``if found["test"]``) as the critic's."""
    configured(monkeypatch, {"critic": {"value": {"verdict": "defect", "rule": "r", "why": "w",
                                                  "test": "def test_made_up():\n    assert False\n"}, "reason": ""}})
    from g6.harness.completion_loop import critic_report

    said = f"READ: {PROOF}\nRULE: totals must add up\nI read the patch and the parent files, and before I could reach a"
    found = critic_report(said, proof=PROOF)
    assert found["verdict"] == "unreadable" and found["test"] == ""
