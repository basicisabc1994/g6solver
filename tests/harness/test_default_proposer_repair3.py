# SPDX-License-Identifier: Apache-2.0
"""Lead's repair-3 ruling P1: a wait the share already refuses is refused before it is taken. Offline: urllib's
opener and llm's sleep are replaced in process and the clock is moved; no model is asked."""
from __future__ import annotations

import io
import json
import time
import urllib.error
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.core import llm
from g6.core.llm import OllamaCaller
from g6.harness import verification_proposer as vp, verification_search as vs


class Clock:
    def __init__(self, monkeypatch):
        self.offset, real = 0.0, time.monotonic
        monkeypatch.setattr(time, "monotonic", lambda: real() + self.offset)

    def move(self, seconds):
        self.offset += seconds


def unit_proposer(monkeypatch, caller, *, seconds):
    """Exercise request admission without repository setup or a provider send."""
    monkeypatch.setattr(vp, "boundary", lambda root: "")
    monkeypatch.setattr(vp, "context", lambda *args, **kwargs: vp.RepositoryContext("{}", (), ()))
    return vp.Proposer(Path.cwd(), None, [SimpleNamespace(id="R1", text="A fixture requirement")],
                       vs.search_config({"propose": True}), llm=caller, deadline=time.monotonic() + seconds, room=20)


@pytest.mark.parametrize("status", [429, 503])
@pytest.mark.parametrize("wait_s,refused", [(25, True), (10, False)])
def test_wait_only_refusal_without_repository(monkeypatch, status, wait_s, refused):
    """A 60 s share, a provider timeout of 40 s and a 1 s attempt: the time spent plus the captured timeout fit the
    share (1 + 40 <= 60) and so does the floor. Adding a 25 s wait does not (1 + 25 + 40 > 60), so only the wait term
    refuses the resend, before the sleep; a 10 s wait fits and is taken."""
    clock = Clock(monkeypatch)
    raw = OllamaCaller(base_url="http://127.0.0.1:11434", timeout=40)
    limits = unit_proposer(monkeypatch, raw, seconds=60 + vp.RESERVE_S).limits
    attempts, slept = [], []

    def opened(director, request, data=None, timeout=None):
        attempts.append((timeout, limits.deadline - vp.RESERVE_S - time.monotonic()))
        clock.move(1)
        if len(attempts) == 1:
            raise urllib.error.HTTPError(request.full_url, status, "busy", {"Retry-After": str(wait_s)}, io.BytesIO())
        return io.BytesIO(b'{"message": {"content": "ok"}}')

    monkeypatch.setattr(llm.urllib.request.OpenerDirector, "open", opened)
    monkeypatch.setattr(llm, "_sleep", lambda seconds: slept.append(seconds) or clock.move(seconds))
    if refused:
        with pytest.raises(vp.BudgetExhausted, match=vs.OUT_OF_TIME):
            limits.complete("s", "u")
        timeout, share = attempts[0]
        # The captured timeout fits without the wait and not with it; the floor and the time spent fit with it.
        assert 1 + timeout <= share < 1 + wait_s + timeout, (timeout, share)
        assert share - 1 - wait_s >= max(vp.REQUEST_MIN_S, 1 + wait_s), share
        assert slept == [] and len(attempts) == 1
        record = limits.calls[-1]
        assert record["refused_resend"] is True and record["sent"] is True and record["limit"] == "max_wall_clock_s"
    else:
        assert limits.complete("s", "u") == "ok"
        assert slept == [float(wait_s)] and [t for t, _ in attempts] == [40, 40]
    assert raw.timeout == 40


LOOPBACK = "http://127.0.0.1:11434"
REPLIES = {vp.SCENARIOS: {"questions": []}, vp.FREE: {"checks": []}}


def wire(monkeypatch, clock, *, taken, limited, wait_s, overrun=0.0):
    """Ollama's endpoint on a moved clock: each attempt takes ``taken`` seconds and attempt ``n`` is answered 429
    asking for ``wait_s`` when ``limited(n)``; each sleep is recorded and runs ``overrun`` seconds longer than asked."""
    attempts, slept = [], []

    def opened(director, request, data=None, timeout=None):
        try:
            stage = json.loads(json.loads(json.loads(request.data)["messages"][-1]["content"])["input"])["stage"]
        except (ValueError, KeyError, TypeError):
            stage = ""
        attempts.append(stage)
        clock.move(taken)
        if limited(len(attempts) - 1):
            raise urllib.error.HTTPError(request.full_url, 429, "busy", {"Retry-After": str(wait_s)}, io.BytesIO())
        text = json.dumps(REPLIES.get(stage, {"instances": []}))
        return io.BytesIO(json.dumps({"message": {"content": text}}).encode())

    monkeypatch.setattr(llm.urllib.request.OpenerDirector, "open", opened)
    monkeypatch.setattr(llm, "_sleep", lambda seconds: slept.append(seconds) or clock.move(seconds + overrun))
    return attempts, slept


# review 4 (2026-12-02), Q1: committed so CI blocks on it
def test_a_refused_resend_stops_only_its_own_stage_with_most_of_the_share_left(monkeypatch):
    """Ruling P2 (review 3's P3 node): the default provider timeout (600 s), a 300 s review, the first stage answered
    429 asking for 1 s. Its resend is refused and marked, and no later stage is skipped for time."""
    clock = Clock(monkeypatch)
    proposer = unit_proposer(monkeypatch, OllamaCaller(base_url=LOOPBACK, timeout=600), seconds=300)
    wire(monkeypatch, clock, taken=1.0, limited=lambda n: n == 0, wait_s=1)
    proposer.templates()
    found = proposer.rest(set())
    left = proposer.limits.admission()[1]
    stages = [a for a in found.activities if a["activity"] == "proposer stage"]
    assert stages[0]["reason"] == vs.OUT_OF_TIME and left > 250, (stages[0], left)
    assert [a["stage"] for a in stages[1:] if a.get("reason") == vs.OUT_OF_TIME] == []


# review 4 (2026-12-02), Q1: committed so CI blocks on it
def test_a_sleep_that_overran_past_the_share_is_refused_after_it_and_marked(monkeypatch):
    """``woke``: a 1 s wait fits and is taken, the sleep runs 285 s, and the resend is refused after it, marked as a
    refused resend."""
    clock = Clock(monkeypatch)
    limits = unit_proposer(monkeypatch, OllamaCaller(base_url=LOOPBACK, timeout=20), seconds=300).limits
    attempts, slept = wire(monkeypatch, clock, taken=1.0, limited=lambda n: n == 0, wait_s=1, overrun=284.0)
    with pytest.raises(vp.BudgetExhausted, match=vs.OUT_OF_TIME):
        limits.complete("s", "u")
    assert slept == [1.0] and len(attempts) == 1
    assert limits.calls[-1]["refused_resend"] is True


# review 4 (2026-12-02), Q1: committed so CI blocks on it
def test_the_floor_alone_refuses_the_wait_before_it_is_taken(monkeypatch):
    """``append``'s floor: a 50 s share, timeout 20, a 1 s attempt, a 21 s wait. The 28 s left after the wait hold the
    captured timeout (20) and the time spent with the wait (22), but not REQUEST_MIN_S (30): refused before the
    sleep."""
    clock = Clock(monkeypatch)
    limits = unit_proposer(monkeypatch, OllamaCaller(base_url=LOOPBACK, timeout=20), seconds=50 + vp.RESERVE_S).limits
    attempts, slept = wire(monkeypatch, clock, taken=1.0, limited=lambda n: n == 0, wait_s=21)
    with pytest.raises(vp.BudgetExhausted, match=vs.OUT_OF_TIME):
        limits.complete("s", "u")
    assert len(attempts) == 1 and slept == [], slept


# review 4 (2026-12-02), Q1: committed so CI blocks on it
def test_the_time_spent_alone_refuses_the_wait_before_it_is_taken(monkeypatch):
    """``append``'s time-spent term: a caller G6 cannot give a timeout (a CallerWrapper around Ollama), a 300 s review,
    a 135 s attempt and a 15 s wait. The 130 s left after the wait hold the floor and the time spent less the wait
    (120), with no captured timeout, but not the 150 s spent with the wait: refused before the sleep."""
    from g6.core.consent_callers import CallerWrapper

    class Wrapper(CallerWrapper):
        pass

    clock = Clock(monkeypatch)
    limits = unit_proposer(monkeypatch, Wrapper(OllamaCaller(base_url=LOOPBACK, timeout=600)), seconds=300).limits
    attempts, slept = wire(monkeypatch, clock, taken=135.0, limited=lambda n: n == 0, wait_s=15)
    with pytest.raises(vp.BudgetExhausted, match=vs.OUT_OF_TIME):
        limits.complete("s", "u")
    assert len(attempts) == 1 and slept == [], slept


# review 4 (2026-12-02), Q1: committed so CI blocks on it
def test_control_each_term_fits_and_the_wait_is_taken(monkeypatch):
    clock = Clock(monkeypatch)
    limits = unit_proposer(monkeypatch, OllamaCaller(base_url=LOOPBACK, timeout=20), seconds=60 + vp.RESERVE_S).limits
    attempts, slept = wire(monkeypatch, clock, taken=1.0, limited=lambda n: n == 0, wait_s=21)
    assert limits.complete("s", "u") == '{"instances": []}'
    assert slept == [21.0] and len(attempts) == 2


# review 4 (2026-12-02): Limit wording corrected (W1/W2/W4)
WORDING = ("A wait G6's own HTTP callers take for a rate-limited request is never taken past the review's share; "
           "after a sleep that ran longer than asked, the resend is refused when the share no longer holds it.",
           "Limit: a caller that catches LLMError itself, as FallbackCaller does, may send after a refusal.")


def test_the_limit_sentences_say_what_the_proposer_does():
    text = " ".join(vp.__doc__.split())
    assert [sentence for sentence in WORDING if sentence not in text] == []
    assert "a sleep that ran longer than asked is refused after it" not in text
