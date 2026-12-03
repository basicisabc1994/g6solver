# SPDX-License-Identifier: Apache-2.0
"""Review 3 of draft PR #30 (04e8b8f3): the repair that bounds a rate-limited request by the review's share.

Self-contained (importlib mode): helpers are copies of tests/_review_pr30r2/test_review_pr30r2.py. No model, no
network, no host program: the transport is urllib's opener replaced in process, the clock is moved, every run of a
check is a recorded result."""
from __future__ import annotations

import email.message
import io
import json
import subprocess
import sys
import time
import urllib.error
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.core import llm
from g6.core.consent_callers import CallerWrapper
from g6.core.llm import OllamaCaller
from g6.harness import patch_review, verification_proposer as vp, verification_search as vs
from g6.harness.patch_review import review_patch

CODEC_BASE = ('def encode(text):\n    return text.replace("%", "%25").replace(",", "%2C")\n\n\n'
              'def decode(text):\n    return text.replace("%2C", ",").replace("%25", "%")\n')
CODEC_PATCH = ('def encode(text):\n    return text.replace("%", "%25").replace(",", "%2C").replace("\\n", "%0A")\n\n\n'
               'def decode(text):\n    return text.replace("%25", "%").replace("%2C", ",").replace("%0A", "\\n")\n')
CODEC_TESTS = 'from textcodec import decode, encode\n\n\ndef test_plain():\n    assert decode(encode("plain")) == "plain"\n'
CODEC = {"textcodec.py": CODEC_BASE, "test_textcodec.py": CODEC_TESTS}
RULES = [{"id": "R1", "text": "text survives encoding", "checks": ["test_textcodec.py::test_plain"]},
         {"id": "R2", "text": "a newline survives encoding", "checks": []}]
TASK = "Escape newlines in the codec."
OLLAMA = "G6_HINTS=off\nG6_LLM_PROVIDER=ollama\nOLLAMA_BASE_URL=http://127.0.0.1:11434\n"
EMPTY = {"scenarios": {"questions": []}, "free_form": {"checks": []}}
LOOPBACK = "http://127.0.0.1:11434"


def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                           "-c", "commit.gpgsign=false", *args], check=True, capture_output=True, text=True).stdout.strip()


def _repo(tmp_path: Path, files: dict[str, str], patch: dict[str, str]) -> Path:
    root = tmp_path / "repo"
    root.mkdir(parents=True)
    for rel, text in files.items():
        (root / rel).write_text(text, encoding="utf-8")
    _git(root, "init", "-q")
    _git(root, "add", ".")
    _git(root, "commit", "-qm", "base")
    for rel, text in patch.items():
        (root / rel).write_text(text, encoding="utf-8")
    return root


def result(passed=(), failed=()):
    from g6.workforce.repo_tests import probe_observations
    outcomes = {**{node: {"setup": "passed", "call": "passed", "teardown": "passed"} for node in passed},
                **{node: {"setup": "passed", "call": "failed", "teardown": "passed"} for node in failed}}
    return {"verdict": "failed" if failed else "passed", "said": "", "passed": len(passed), "failed": len(failed),
            "not_passed": 0, "total": len(passed) + len(failed), "deselected": 0, "test_outcomes": outcomes,
            "collected_ids": sorted(outcomes), "omitted_ids": [], "changed": [], "output": "", "seconds": 0.25,
            "probe_observations": probe_observations(""),
            "python": sys.executable, "interpreter_source": "g6", "command": "pytest",
            "isolation": {"backend": "synthetic-unit-fixture", "why": ""}, "failed_ids": list(failed),
            "setup_errors": {}, "degraded": False, "receipt": "", "rootdir": ""}


def tiers(monkeypatch) -> None:
    monkeypatch.setattr(patch_review, "_execute", lambda root, ids, *, timeout_s, change=None, **_: result(ids))
    monkeypatch.setattr(patch_review, "_execute_at_base",
                        lambda change, ids, *, timeout_s, **_: {"verdict": "not_run", "said": "not recorded"})
    monkeypatch.setattr(vs, "_run_check",
                        lambda change, placed, source, node, *, at_base, timeout_s, **_: result([node]))


def _stage_of(content: str) -> str:
    try:
        return json.loads(json.loads(content)["input"])["stage"]
    except (ValueError, KeyError, TypeError):
        return ""   # a request made straight through ``_Limits.complete`` in a unit test


class Clock:
    def __init__(self, monkeypatch):
        self.offset, real = 0.0, time.monotonic
        monkeypatch.setattr(time, "monotonic", lambda: real() + self.offset)

    def move(self, seconds: float) -> None:
        self.offset += seconds


@pytest.fixture
def home(tmp_path, monkeypatch):
    folder = tmp_path / "g6-home"
    folder.mkdir()
    monkeypatch.setenv("G6_HOME", str(folder))
    for name in ("G6_LLM_PROVIDER", "G6_LLM_MODEL", "G6_DISABLE_LLM", "OLLAMA_BASE_URL", "OPENAI_BASE_URL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(vp, "boundary", lambda root: "")

    def write(text: str) -> None:
        (folder / ".env").write_text(text, encoding="utf-8")

    write("G6_HINTS=off\n")
    return write


class _Reply:
    def __init__(self, body: bytes):
        self._body = io.BytesIO(body)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self, n=-1):
        return self._body.read(n)


class Wire:
    """Ollama's endpoint as urllib's opener sees it, recorded, on a moved clock. ``taken(timeout, n)`` is how long
    attempt ``n`` (0-based, over the whole run) takes; ``limited(n)`` says whether it is answered ``status`` with
    ``Retry-After: wait_s``. Each sleep G6 takes is recorded and moves the clock by what it asked."""

    def __init__(self, monkeypatch, clock: Clock, *, taken, limited, wait_s: float = 1.0, status: int = 429,
                 deadline: float | None = None):
        self.clock, self.attempts, self.slept = clock, [], []
        wire = self

        def opened(director, req, data=None, timeout=None):
            content = json.loads(req.data)["messages"][-1]["content"]
            stage = _stage_of(content)
            n = len(wire.attempts)
            spent = taken(timeout, n)
            wire.attempts.append({"stage": stage, "timeout": timeout, "taken": spent})
            clock.move(spent)
            if limited(n):
                headers = email.message.Message()
                headers["Retry-After"] = str(wait_s)
                raise urllib.error.HTTPError(req.full_url, status, "busy", headers, io.BytesIO(b""))
            text = json.dumps(EMPTY.get(stage, {"instances": []}))
            return _Reply(json.dumps({"message": {"content": text}}).encode())

        def sleep(seconds):
            wire.slept.append(seconds)
            clock.move(seconds)

        monkeypatch.setattr(llm.urllib.request.OpenerDirector, "open", opened)
        monkeypatch.setattr(llm, "_sleep", sleep)


def _activities(got) -> list[dict]:
    return got["assessment"]["completion"]["activities"]


def unit_proposer(monkeypatch, caller, *, seconds=300):
    monkeypatch.setattr(vp, "boundary", lambda root: "")
    monkeypatch.setattr(vp, "context", lambda *args, **kwargs: vp.RepositoryContext("{}", (), ()))
    return vp.Proposer(Path.cwd(), None, [SimpleNamespace(id="R1", text="A fixture requirement")],
                       vs.search_config({"propose": True}), llm=caller, deadline=time.monotonic() + seconds, room=20)


def finish(proposer):
    proposer.templates()
    return proposer.rest(set())


# --- P1: the back-off wait itself runs the review past its time limit ----------------------------------------------------

def _kept(monkeypatch, timeout: float | None = None) -> list:
    kept = []

    class Kept(vp.Proposer):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            if timeout is not None:   # the provider's own timeout, below the share (the default is 600 s)
                self.limits.raw.timeout = timeout
            kept.append(self)

    monkeypatch.setattr(vp, "Proposer", Kept)
    return kept


def _request_end_past_checks_deadline(tmp_path, home, monkeypatch, status, wait_s, timeout=None):
    home(OLLAMA)
    root = _repo(tmp_path, CODEC, {"textcodec.py": CODEC_PATCH})
    tiers(monkeypatch)
    clock = Clock(monkeypatch)
    kept = _kept(monkeypatch, timeout)
    wire = Wire(monkeypatch, clock, taken=lambda timeout, n: max(0.0, timeout - 1.0), limited=lambda n: n == 0,
                wait_s=wait_s, status=status)
    # LEAD NOTE 2026-12-01 (ruling P1): a wait that does not fit the share is refused before its sleep, so the end of
    # a sleep no longer marks the end of the request. Each proposer request's end is taken when ``complete`` returns
    # or raises, whatever ended it; the first is the rate-limited one.
    ends = []
    complete = vp._Limits.complete

    def timed(self, *args, **kwargs):
        try:
            return complete(self, *args, **kwargs)
        finally:
            ends.append(time.monotonic())

    monkeypatch.setattr(vp._Limits, "complete", timed)
    got = review_patch(root, task=TASK, requirements=RULES, timeout_s=300)
    # LEAD NOTE 2026-12-01 (ruling P1): the precondition no longer asks for a sleep (``ends`` held only sleeps); it asks
    # for the first stage's request to have ended and returns that stage's attempts and its record.
    assert kept and ends
    first = [a for a in wire.attempts if a["stage"] == vp.ORDER[0]]
    deadline = kept[0].deadline   # the review's checks deadline: patch_review's ``deadline``
    return ends[0] - deadline, got, wire, first, kept[0].limits.calls[0]


@pytest.mark.parametrize("status", [429, 503])
def test_p1_a_rate_limit_wait_past_the_share_is_refused_before_the_wait_and_ends_inside_the_deadline(
        tmp_path, home, monkeypatch, status):
    """Ruling N1: "the share bounds the whole request, every attempt included". Every attempt keeps inside the
    timeout G6 gave it; the server's back-off (30 s, within RETRY_AFTER_CAP_S) is recorded by llm.py
    (``found.append``) before it is taken. Ruling P1: a wait the share would refuse is refused there, before the
    sleep, so the request ends inside the share (deadline - RESERVE_S) and inside the review's checks deadline."""
    past, got, wire, first, record = _request_end_past_checks_deadline(tmp_path, home, monkeypatch, status, wait_s=30)
    # LEAD NOTE 2026-12-01 (ruling P1): no sleep is taken and the resend is refused before it (one attempt, the
    # refused-resend record); the request still ends inside the share, as this node asserted before.
    assert wire.slept == [] and len(first) == 1, (wire.slept, wire.attempts)
    assert record["refused_resend"] is True and record["sent"] is True, record
    assert record["limit"] == "max_wall_clock_s" and record["error"] == vs.OUT_OF_TIME, record
    assert past <= -vp.RESERVE_S, (round(past, 1), wire.attempts, wire.slept, got["assessment"]["scope"]["seconds"])


@pytest.mark.parametrize("status", [429, 503])
def test_p1_control_a_short_wait_ends_inside_the_share(tmp_path, home, monkeypatch, status):
    past, got, wire, first, record = _request_end_past_checks_deadline(tmp_path, home, monkeypatch, status,
                                                                       wait_s=0.5)
    # LEAD NOTE 2026-12-01 (ruling P1): the attempt used its whole timeout, which is the share it was admitted under,
    # so even a 0.5 s wait does not fit and is refused before its sleep; the request still ends inside the share.
    assert wire.slept == [] and len(first) == 1, (wire.slept, wire.attempts)
    assert record["refused_resend"] is True and record["error"] == vs.OUT_OF_TIME, record
    assert past <= -vp.RESERVE_S + 0.5, (round(past, 1), wire.attempts)


@pytest.mark.parametrize("status", [429, 503])
def test_p1_control_a_short_wait_that_fits_is_taken_and_the_request_ends_inside_the_share(
        tmp_path, home, monkeypatch, status):
    # LEAD NOTE 2026-12-01 (ruling P1): a new control. The provider's own timeout is lowered to 20 s, so the captured
    # timeout (min(20, share)) leaves room in the share after the 19 s attempt: the 0.5 s wait is taken, the resend
    # goes out with the same timeout and is answered, and the request still ends inside the share.
    past, got, wire, first, record = _request_end_past_checks_deadline(tmp_path, home, monkeypatch, status,
                                                                       wait_s=0.5, timeout=20)
    assert wire.slept == [0.5] and [a["timeout"] for a in first] == [20, 20], (wire.slept, wire.attempts)
    assert "limit" not in record and "refused_resend" not in record and record["sent"] is True, record
    assert past <= -vp.RESERVE_S + 0.5, (round(past, 1), wire.attempts)


def test_p1_unit_one_request_and_its_wait_stay_inside_the_share_it_was_admitted_under(monkeypatch):
    clock = Clock(monkeypatch)
    raw = OllamaCaller(base_url=LOOPBACK, timeout=600)
    limits = unit_proposer(monkeypatch, raw).limits
    share = limits.admission()[1]
    wire = Wire(monkeypatch, clock, taken=lambda timeout, n: timeout - 1.0, limited=lambda n: n == 0, wait_s=30)
    with pytest.raises(vp.BudgetExhausted):
        limits.complete("s", "u")
    assert len(wire.attempts) == 1
    assert limits.calls[-1]["seconds"] <= share + 0.5, (limits.calls[-1]["seconds"], share, wire.slept)


def test_p1_unit_control_a_quick_refusal_stays_inside_the_share(monkeypatch):
    clock = Clock(monkeypatch)
    raw = OllamaCaller(base_url=LOOPBACK, timeout=600)
    limits = unit_proposer(monkeypatch, raw).limits
    share = limits.admission()[1]
    Wire(monkeypatch, clock, taken=lambda timeout, n: 1.0, limited=lambda n: n == 0, wait_s=30)
    with pytest.raises(vp.BudgetExhausted):
        limits.complete("s", "u")
    assert limits.calls[-1]["seconds"] <= share + 0.5


# --- P2: a wait is taken for a resend that is already certain to be refused ----------------------------------------------

def test_p2_no_wait_is_taken_for_a_resend_the_share_already_refuses(monkeypatch):
    """With the default provider timeout (600 s, above any share of a 300 s review) the captured timeout never fits
    the share left after a wait, so ``woke`` refuses every resend; the wait before it is still taken in full."""
    clock = Clock(monkeypatch)
    raw = OllamaCaller(base_url=LOOPBACK, timeout=600)
    limits = unit_proposer(monkeypatch, raw).limits
    wire = Wire(monkeypatch, clock, taken=lambda timeout, n: 1.0, limited=lambda n: n == 0, wait_s=20)
    with pytest.raises(vp.BudgetExhausted):
        limits.complete("s", "u")
    assert len(wire.attempts) == 1
    assert wire.slept == [], wire.slept


def test_p2_control_a_wait_whose_resend_fits_is_taken(monkeypatch):
    clock = Clock(monkeypatch)
    raw = OllamaCaller(base_url=LOOPBACK, timeout=20)
    limits = unit_proposer(monkeypatch, raw).limits
    wire = Wire(monkeypatch, clock, taken=lambda timeout, n: 1.0, limited=lambda n: n == 0, wait_s=20)
    assert limits.complete("s", "u") == '{"instances": []}'
    assert wire.slept == [20.0] and len(wire.attempts) == 2


# --- P3: one brief rate limit with most of the share left stops every later stage "for time" -------------------------

def test_p3_a_refused_resend_stops_later_stages_as_out_of_time_with_most_of_the_share_left(monkeypatch):
    """The default provider (timeout 600), a 300 s review: the first stage's request is answered 429 asking for 1 s.
    Its resend is refused (fail closed, as built) and recorded with ``limit``; ``_ask`` then sets ``stopped`` and every
    later stage is skipped with "the review's time budget would be passed", although each would be admitted on its
    own (about 277 s left, longest request about 2 s) and would be given a timeout that fits."""
    clock = Clock(monkeypatch)
    raw = OllamaCaller(base_url=LOOPBACK, timeout=600)
    proposer = unit_proposer(monkeypatch, raw)
    wire = Wire(monkeypatch, clock, taken=lambda timeout, n: 1.0, limited=lambda n: n == 0, wait_s=1)
    found = finish(proposer)
    left = proposer.limits.admission()[1]
    stages = [a for a in found.activities if a["activity"] == "proposer stage"]
    assert stages[0]["reason"] == vs.OUT_OF_TIME
    assert left > 250
    later_for_time = [a["stage"] for a in stages[1:] if a.get("reason") == vs.OUT_OF_TIME]
    assert later_for_time == [], (later_for_time, round(left, 1), len(wire.attempts))


def test_p3_control_without_a_rate_limit_every_stage_is_asked(monkeypatch):
    clock = Clock(monkeypatch)
    raw = OllamaCaller(base_url=LOOPBACK, timeout=600)
    proposer = unit_proposer(monkeypatch, raw)
    wire = Wire(monkeypatch, clock, taken=lambda timeout, n: 1.0, limited=lambda n: False)
    found = finish(proposer)
    stages = [a for a in found.activities if a["activity"] == "proposer stage"]
    assert not any(a.get("reason") == vs.OUT_OF_TIME for a in stages)
    assert len(wire.attempts) == len(vp.ORDER) + 2


# --- sound checks of the repair (each pins one term of ``woke``) -----------------------------------------------------------

def test_sound_the_floor_alone_refuses_a_resend(monkeypatch):
    """``not admitted``: 28 s left after the wait is above the 20 s captured timeout and above the 22 s spent, but under
    the 30 s floor (REQUEST_MIN_S)."""
    clock = Clock(monkeypatch)
    raw = OllamaCaller(base_url=LOOPBACK, timeout=20)
    limits = unit_proposer(monkeypatch, raw, seconds=50 + vp.RESERVE_S).limits
    wire = Wire(monkeypatch, clock, taken=lambda timeout, n: 1.0, limited=lambda n: n == 0, wait_s=21)
    with pytest.raises(vp.BudgetExhausted):
        limits.complete("s", "u")
    assert len(wire.attempts) == 1


def test_sound_the_time_already_spent_refuses_a_resend_of_a_caller_without_a_timeout(monkeypatch):
    """``left < time.monotonic() - started``: a wrapper G6 cannot lower the timeout of (CallerWrapper around Ollama);
    the first attempt took 150 s, 129 s are left after the wait."""
    clock = Clock(monkeypatch)

    class Wrapper(CallerWrapper):
        pass

    raw = Wrapper(OllamaCaller(base_url=LOOPBACK, timeout=600))
    limits = unit_proposer(monkeypatch, raw).limits
    wire = Wire(monkeypatch, clock, taken=lambda timeout, n: 150.0, limited=lambda n: n == 0, wait_s=1)
    with pytest.raises(vp.BudgetExhausted):
        limits.complete("s", "u")
    assert len(wire.attempts) == 1
    assert wire.attempts[0]["timeout"] == 600   # G6 could not lower it: the stated Limit


def test_sound_control_a_caller_without_a_timeout_is_resent_when_it_fits(monkeypatch):
    clock = Clock(monkeypatch)

    class Wrapper(CallerWrapper):
        pass

    raw = Wrapper(OllamaCaller(base_url=LOOPBACK, timeout=600))
    limits = unit_proposer(monkeypatch, raw).limits
    wire = Wire(monkeypatch, clock, taken=lambda timeout, n: 5.0, limited=lambda n: n == 0, wait_s=1)
    assert limits.complete("s", "u") == '{"instances": []}'
    assert len(wire.attempts) == 2


def test_sound_a_refusal_leaves_no_wait_record_and_restores_the_timeout(monkeypatch):
    clock = Clock(monkeypatch)
    raw = OllamaCaller(base_url=LOOPBACK, timeout=600)
    limits = unit_proposer(monkeypatch, raw).limits
    Wire(monkeypatch, clock, taken=lambda timeout, n: 1.0, limited=lambda n: n == 0, wait_s=1)
    with pytest.raises(vp.BudgetExhausted, match=vs.OUT_OF_TIME):
        limits.complete("s", "u")
    assert llm._WAITS.get() == ()
    assert raw.timeout == 600
    call = limits.calls[-1]
    assert call["sent"] is True and call["limit"] == "max_wall_clock_s" and call["error"] == vs.OUT_OF_TIME


def test_sound_an_outer_wait_record_still_sees_the_wait(monkeypatch):
    """The repair pushes its own record on top of the open ones; a component's outer ``llm.waits()`` still gets it."""
    clock = Clock(monkeypatch)
    raw = OllamaCaller(base_url=LOOPBACK, timeout=20)
    limits = unit_proposer(monkeypatch, raw).limits
    Wire(monkeypatch, clock, taken=lambda timeout, n: 1.0, limited=lambda n: n == 0, wait_s=2)
    with llm.waits() as outer:
        limits.complete("s", "u")
    assert [w["retry_after_s"] for w in outer] == [2.0]


def test_sound_a_refused_resend_is_a_time_activity_and_a_sent_model_call_and_stops_only_its_own_stage(monkeypatch):
    clock = Clock(monkeypatch)
    raw = OllamaCaller(base_url=LOOPBACK, timeout=600)
    proposer = unit_proposer(monkeypatch, raw)
    Wire(monkeypatch, clock, taken=lambda timeout, n: 1.0, limited=lambda n: n == 0, wait_s=1)
    found = finish(proposer)
    first = next(a for a in found.activities if a["activity"] == "proposer stage")
    assert first["result"] == "skipped" and first["reason"] == vs.OUT_OF_TIME and first["model_calls"] == 1
    calls = [a for a in found.activities if a["activity"] == "model call"]
    # LEAD NOTE 2026-12-01 (ruling P2): a refused resend stops only its own stage. Its one sent call is still the
    # first model call, an error for time; the 7 later stages are still asked, one sent call each (8 in all).
    assert calls[0]["result"] == "error" and calls[0]["reason"] == vs.OUT_OF_TIME
    assert len(calls) == len(vp.ORDER) + 2 == 8, [(c["stage"], c["result"]) for c in calls]
    assert [c["stage"] for c in calls[1:]] == [*vp.ORDER[1:], vp.SCENARIOS, vp.FREE]
    assert all(c["result"] != "error" for c in calls[1:]), calls
    assert found.calls == 8 and [e["sent"] for e in found.exchanges] == [True] * 8
