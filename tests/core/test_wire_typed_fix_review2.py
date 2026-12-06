# SPDX-License-Identifier: Apache-2.0
"""Review 2 of claude/wire-typed-fix: three trust paths, each a case that failed on efa43a2a."""
from g6.core import cloud_consent as cloud


def test_exception_instance_keeps_message_based_review_gate():
    from g6.triage import classify

    error = ValueError("permission denied: /etc/shadow")
    explicit = classify(type(error), str(error))
    assert explicit.posture == "review"
    actual = classify(error)
    assert actual.posture == explicit.posture, (
        f"typed exception lost its message: posture={actual.posture}, reasons={actual.reasons}"
    )


# --- recognising a consent refusal never depends on the count; the count decides only the wording -------------------

def _watch(counted):
    from g6.core.refusals import ConsentWatch

    watch = ConsentWatch((cloud.REQUIRED, cloud.STATE_UNAVAILABLE))
    watch.counted = lambda: counted
    return watch


def test_a_told_refusal_is_recognised_after_a_counted_send_and_is_not_withheld():
    from g6.core.llm import LLMError

    watch = _watch(1)
    watch.tell(LLMError(f"{cloud.REQUIRED}: not shared"))
    opaque = LLMError("providers unavailable")
    assert watch.refused(opaque) == cloud.REQUIRED and watch.withheld(opaque) == ""
    assert _watch(0).refused(opaque) == ""


def test_carried_fallback_errors_or_a_wrapped_cause_name_the_consent_refusal():
    from g6.core.llm import LLMError

    # review 3: a fallback summary's joined text is never re-parsed (a provider's words could forge an entry); the
    # per-caller errors it carries as data are read
    summary = LLMError(f"every caller failed: shared: HTTP 500; fallback: {cloud.STATE_UNAVAILABLE}: state unread")
    assert _watch(1).refused(summary) == ""
    summary.failures = (("shared", LLMError("HTTP 500")),
                        ("fallback", LLMError(f"{cloud.STATE_UNAVAILABLE}: state unread")))
    assert _watch(1).refused(summary) == cloud.STATE_UNAVAILABLE
    try:
        try:
            raise LLMError(f"[{cloud.REQUIRED}] not shared")
        except LLMError as inner:
            raise LLMError("providers unavailable") from inner
    except LLMError as wrapped:
        assert _watch(2).refused(wrapped) == cloud.REQUIRED
    assert _watch(0).refused(LLMError(f"a provider's words name {cloud.REQUIRED} in passing")) == ""


def test_an_exception_and_a_message_both_feed_the_hints():
    from g6.triage import classify

    assert classify(ValueError("bad value"), "permission denied: /etc/shadow").posture == "review"
    assert classify(ValueError("permission denied: /etc/shadow"), "while saving").posture == "review"
    assert classify(ValueError("bad value")).posture == "auto_heal"
