"""Text that the release masks before any model sees it now reaches the configured model as it was written.

The release's rules: the exemplar bank's "each text passes through ``g6.context.scrub``" (module docstring); the
completion loop's "What looks like a secret is masked before it is sent" (``run_critic``) and the note it sends with a
masked pack, "none of them left this machine" (``MASKED_NOTE``).

The value below is made up and matches the built-in masker's token rule; each test first checks that it does.
"""
from __future__ import annotations

from types import SimpleNamespace

from lc1_support import configured

TOKEN = "ghp_" + "0123456789abcdefghijABCDEFGHIJ012345"      # not a real credential


def _masked_by_the_release_rule() -> None:
    from g6.context import scrub

    assert TOKEN not in scrub(f"rotate token {TOKEN} for billing")


def test_exemplars_are_masked_before_any_model_reads_them(monkeypatch):
    from g6.metaharness.exemplars import Bank

    _masked_by_the_release_rule()
    fake = configured(monkeypatch, {})
    bank = Bank([SimpleNamespace(input=f"rotate token {TOKEN} for billing", expected="ops"),
                 SimpleNamespace(input="refund the duplicate invoice for billing", expected="finance"),
                 SimpleNamespace(input="reset the tenant cache", expected="ops")])
    shown = bank.render("who handles the billing invoice", 2, 4000)
    assert TOKEN not in shown                                    # what the workflow's own model is shown: masked
    leaked = [user for _, user in fake.calls if TOKEN in user]
    assert not leaked, f"{len(leaked)} request(s) to the configured model carry the example unmasked"


def test_the_agents_stop_reply_is_not_sent_to_a_model_unmasked(monkeypatch):
    from g6.harness.completion_loop import asks

    _masked_by_the_release_rule()
    fake = configured(monkeypatch, {})
    asks(f"I could not finish: the deploy step wants {TOKEN} and I do not have it.")
    leaked = [user for _, user in fake.calls if TOKEN in user]
    assert not leaked, f"{len(leaked)} request(s) to the configured model carry the agent's reply unmasked"


def test_a_critics_reply_is_not_passed_on_to_another_model_unmasked(monkeypatch):
    """A reviewer's reply with no verdict, quoting a value from the repository it read. The reply goes, whole and
    unmasked, to the model the person configured, which is not the reviewer."""
    from g6.harness.completion_loop import critic_report

    _masked_by_the_release_rule()
    fake = configured(monkeypatch, {})
    proof = "review 0123456789abcdef0123456789abcdef"
    critic_report(f"READ: {proof}\nRULE: settings must not hold {TOKEN}\nI stopped before a verd", proof=proof)
    leaked = [user for _, user in fake.calls if TOKEN in user]
    assert not leaked, f"{len(leaked)} request(s) to the configured model carry the reviewer's reply unmasked"
