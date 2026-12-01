# SPDX-License-Identifier: Apache-2.0
"""S-8a: the caller's debate judge retains the release send outside the semantic seam."""
import json

from g6.core import semantic
from g6.core.llm import FakeLLM
from g6.debate import Exchange, Transcript, judge_agreement
from g6.debate.agreement import _JUDGE_SYSTEM


def test_s8a_supplied_judge_owns_the_release_send_outside_the_seam():
    class Mine:
        def __init__(self):
            self.calls = []

        def complete(self, system, user, *, max_tokens):
            self.calls.append((system, json.loads(user), max_tokens))
            return '{"agreement_level":"strong","dominant_position":"Adopt",' \
                   '"dissenting_views":[],"rationale":"Both agree"}'

    transcript = Transcript("Keep password=example123?", context="release context", exchanges=tuple(
        Exchange(name, "proposer", 1, "The migration plan reduces downtime and cost.") for name in ("Ada", "Bo")))
    caller, other = Mine(), FakeLLM(default="unasked")
    with semantic.request(llm=other, budget=0) as scope:
        result = judge_agreement(transcript, caller, max_tokens=300)
    assert result.judge == "applied", result.error
    assert caller.calls == [(_JUDGE_SYSTEM, {
        "question": transcript.question, "context": transcript.context,
        "positions": [{"agent": name, "role": "proposer",
                       "position": "The migration plan reduces downtime and cost."} for name in ("Ada", "Bo")],
    }, 300)]
    assert not other.calls and scope.mechanisms == []
