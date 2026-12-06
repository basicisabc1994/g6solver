# SPDX-License-Identifier: Apache-2.0
"""G6 says a review was "not sent" only when no request was counted in its scope: a consent refusal that comes after a
request went out is a review refused part way, never one that was not sent (review 1 of claude/wire-typed-fix, the
coordinator's ruling on its ruling 1). Ported from wire-typed-fu-4 for the workflow record's readers (0.5.0 typed); the
loop's own side is tests/harness/test_completion_consent_signals.py."""
from types import SimpleNamespace

from g6.core import cloud_consent as cloud


def test_a_loop_reply_after_a_counted_request_is_not_an_unsent_review():
    from g6.harness.workflow import obstacle as ob

    loop_reply = {"ending": "untested", "run_id": "f" * 32, "report": "The review was refused part way.",
                  "error": "[G6_E_CLOUD_CONSENT_REQUIRED] Results were withheld", "requests_sent": 1}
    (found,) = ob.obstacles(None, loop_reply, ())
    assert found.kind == "refused_run"


def test_recorded_loop_ends_after_a_counted_request_are_not_unsent_reviews():
    from g6.harness.workflow import diagnose

    def event(kind, run, at, **data):
        return SimpleNamespace(kind=kind, run=run, at=at, data=data, refs=())

    events = []
    for n, run in enumerate(("r1", "r2")):
        events += [event("run_started", run, 10 * n, origin_kind="loop_session"),
                   event("loop_ended", run, 10 * n + 1, ending="untested", code=cloud.REQUIRED, requests_sent=1)]
    fired = diagnose._g6_setup_blocks(events, None, None, ())
    assert [one[0].kind for one in fired] == ["refused_run"]
