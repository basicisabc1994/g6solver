"""The reviewer of the completion loop is sent the shipped instructions, and those alone.

The release binds this in tests/harness/test_completion_loop.py (``assert system == loop.harness().critic`` in
``test_the_critic_reads_the_finished_patch_once_and_its_failing_test_goes_back`` and
``test_a_review_sees_the_task_and_the_patch_and_none_of_the_agents_reasoning``); both fail on the review tree. The
shipped text (``src/g6/harness/data/completion_harness.json``, generation L9) is what was measured, and it ends with
its own reply contract ("In this exact form: READ: ... RULE: ... VERDICT: ..."). The merge appends a second,
different contract after it ("Return one JSON object matching this schema ...").

``run_critic`` is called as tests/harness/test_cloud_consent_k.py calls it, with a FakeLLM as the reviewer.
"""
from __future__ import annotations

from types import SimpleNamespace

from g6.core.llm import FakeLLM


def _review(tmp_path, monkeypatch, reply: str):
    from g6.harness import completion_loop as loop

    monkeypatch.setattr(loop, "_shown", lambda *a: loop.Shown("THE PATCH", "THE PATCH", False))
    monkeypatch.setattr(loop, "_pack", lambda *a: "THE PATCH")
    monkeypatch.setattr(loop, "_masked_pack", lambda *a: ("THE PATCH", False))
    critic = FakeLLM(default=reply)
    shipped = loop.harness()
    found = loop.run_critic(SimpleNamespace(repo=tmp_path, sources=("code.py",)), "the task", critic, shipped.critic,
                            tmp_path / "review", patch="THE PATCH", system_sources=())
    return loop, shipped, critic, found


def test_the_reviewer_is_sent_the_shipped_instructions_and_nothing_more(tmp_path, monkeypatch):
    loop, shipped, critic, _ = _review(tmp_path, monkeypatch, "VERDICT: none")
    assert len(critic.calls) == 1
    system = critic.calls[0][0]
    assert system == shipped.critic, f"{len(system) - len(shipped.critic)} characters were added after the shipped text"


def test_the_reviewer_is_given_one_reply_contract(tmp_path, monkeypatch):
    loop, shipped, critic, _ = _review(tmp_path, monkeypatch, "VERDICT: none")
    system = critic.calls[0][0]
    assert "In this exact form" in shipped.critic and "VERDICT:" in shipped.critic      # the shipped contract
    assert "Return one JSON object" not in system
