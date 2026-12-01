# SPDX-License-Identifier: Apache-2.0
"""Lead's repair-3 ruling P1: a wait the share already refuses is refused before it is taken. Offline: urllib's
opener and llm's sleep are replaced in process and the clock is moved; no model is asked."""
from __future__ import annotations

import io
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
