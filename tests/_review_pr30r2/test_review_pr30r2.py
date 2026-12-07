# SPDX-License-Identifier: Apache-2.0
"""Review 2 of draft PR #30 (d4c6b648): the repair of review 1's findings.

Self-contained (importlib mode): the helpers are copies of tests/_review_pr30/test_review_pr30.py. No model, no
network, no host program: every model is a FakeLLM or a recorded transport; every run is a recorded result."""
from __future__ import annotations

import email.message
import io
import json
import subprocess
import sys
import time
import urllib.error
from pathlib import Path

import pytest

from g6.core import llm
from g6.core.llm import FakeLLM
from g6.harness import patch_review, verification_proposer, verification_search
from g6.harness.patch_review import review_patch

DEFAULT = "the proposer (default: a model was available)"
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


def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                           "-c", "commit.gpgsign=false", *args], check=True, capture_output=True, text=True).stdout.strip()


def _repo(tmp_path: Path, files: dict[str, str], patch: dict[str, str]) -> Path:
    root = tmp_path / "repo"
    root.mkdir(parents=True)
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")
    _git(root, "init", "-q")
    _git(root, "add", ".")
    _git(root, "commit", "-qm", "base")
    for rel, text in patch.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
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
    monkeypatch.setattr(verification_search, "_run_check",
                        lambda change, placed, source, node, *, at_base, timeout_s, **_: result([node]))


def _stage_of(user: str) -> str:
    return json.loads(json.loads(user)["input"])["stage"]


class Clock:
    """``time.monotonic`` with an offset a test moves on (a request that takes seconds without waiting them)."""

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
    monkeypatch.setattr(verification_proposer, "boundary", lambda root: "")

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
    """Ollama's HTTP endpoint as the transport sees it (``urllib``'s opener and ``llm._sleep``), recorded: each attempt
    takes ``attempt_s(timeout)`` seconds on the moved clock, within the timeout it was given; with ``rate_limited``
    the first attempt of each request ends in HTTP 429 asking for ``wait_s`` seconds. Nothing leaves the process."""

    def __init__(self, monkeypatch, clock: Clock, *, rate_limited: bool, wait_s: float = 1.0):
        self.clock, self.rate_limited, self.wait_s = clock, rate_limited, wait_s
        self.attempts: list[dict] = []
        wire = self

        class Opener:
            def open(self, req, data=None, timeout=None):
                user = json.loads(req.data)["messages"][-1]["content"]
                stage = _stage_of(user)
                first = not wire.attempts or wire.attempts[-1].get("answered", True)
                taken = max(0.0, timeout - 1.0)   # slow, but inside the time limit G6 gave this attempt
                wire.attempts.append({"stage": stage, "timeout": timeout, "taken": taken})
                wire.clock.move(taken)
                if wire.rate_limited and first:
                    wire.attempts[-1]["answered"] = False
                    headers = email.message.Message()
                    headers["Retry-After"] = str(wire.wait_s)
                    raise urllib.error.HTTPError(req.full_url, 429, "Too Many Requests", headers, io.BytesIO(b""))
                wire.attempts[-1]["answered"] = True
                text = json.dumps(EMPTY.get(stage, {"instances": []}))
                return _Reply(json.dumps({"message": {"content": text}}).encode())

        # only the send: urllib_destination still builds the real opener to find the first hop (loopback)
        monkeypatch.setattr(llm.urllib.request.OpenerDirector, "open",
                            lambda director, req, data=None, timeout=None: Opener().open(req, data, timeout))
        monkeypatch.setattr(llm, "_sleep", lambda seconds: wire.clock.move(seconds))


# --- N1: the time limit G6 gives the provider holds per attempt, not per request ---------------------------------------

def test_n1_a_rate_limited_request_holds_the_review_past_its_own_time_limit(tmp_path, home, monkeypatch):
    """vp's docstring: "A provider that takes a time limit (its `timeout`) is given the share left as that limit";
    D-2: the proposer "starts no request it cannot finish inside that share". ``_post_json`` (core/llm.py 405-439)
    re-sends a request answered with 429/503 up to MAX_RATE_LIMIT_WAITS (3) times, each attempt with the whole
    ``timeout``, after waits of up to RETRY_AFTER_CAP_S (30 s). The local model here keeps inside every limit G6 gave
    each attempt, yet the one admitted request takes about twice the share."""
    home(OLLAMA)
    root = _repo(tmp_path, CODEC, {"textcodec.py": CODEC_PATCH})
    tiers(monkeypatch)
    clock = Clock(monkeypatch)
    wire = Wire(monkeypatch, clock, rate_limited=True)
    got = review_patch(root, task=TASK, requirements=RULES, timeout_s=300)
    seconds = got["assessment"]["scope"]["seconds"]
    assert wire.attempts, [(a.get("stage"), a.get("result"), a.get("reason")) for a in _activities(got) if "proposer" in a["activity"]][:3]
    assert all(a["timeout"] <= 300 - verification_proposer.RESERVE_S for a in wire.attempts)
    assert seconds <= 300, (seconds, wire.attempts)


def test_n1_control_the_same_slow_model_without_a_rate_limit_ends_in_time(tmp_path, home, monkeypatch):
    home(OLLAMA)
    root = _repo(tmp_path, CODEC, {"textcodec.py": CODEC_PATCH})
    tiers(monkeypatch)
    clock = Clock(monkeypatch)
    wire = Wire(monkeypatch, clock, rate_limited=False)
    got = review_patch(root, task=TASK, requirements=RULES, timeout_s=300)
    assert len(wire.attempts) == 1, [a for a in _activities(got) if "proposer" in a["activity"] or a["activity"] == "model call"]   # the admission rule refused every later request
    assert got["assessment"]["scope"]["seconds"] <= 300, (got["assessment"]["scope"]["seconds"], wire.attempts)
    assert got["assessment"]["scope"]["search"]["model_calls"] == 1


# --- sound checks of the repair, observed --------------------------------------------------------------------------------

class Model:
    def __init__(self, on_call=None):
        self.asked: list[str] = []

        def respond(system, user):
            stage = _stage_of(user)
            self.asked.append(stage)
            if on_call is not None:
                on_call()
            return json.dumps(EMPTY.get(stage, {"instances": []}))

        self.llm = FakeLLM(respond)


def _activities(got) -> list[dict]:
    return got["assessment"]["completion"]["activities"]


def test_sound_a_proposer_that_cannot_be_built_adds_no_model_exchanges_key(tmp_path, home, monkeypatch):
    """R-S2: ``model_exchanges`` only where a Proposer was built; the default activity still says skipped."""
    root = _repo(tmp_path, CODEC, {"textcodec.py": CODEC_PATCH})
    tiers(monkeypatch)

    def broken(*args, **kwargs):
        raise ValueError("offline build failure")

    monkeypatch.setattr(verification_proposer, "Proposer", broken)
    got = review_patch(root, task=TASK, requirements=RULES, llm=Model().llm)
    assert "model_exchanges" not in got["assessment"]["completion"]
    default = next(a for a in _activities(got) if a["activity"] == DEFAULT)
    assert default["result"] == "skipped" and "offline build failure" in default["reason"]


PYPROJECT = ('[tool.importlinter]\nroot_package = "app"\n\n[[tool.importlinter.contracts]]\n'
             'name = "core never imports web"\ntype = "forbidden"\nsource_modules = ["app.core"]\n'
             'forbidden_modules = ["app.web"]\n')
CORE = {"pyproject.toml": PYPROJECT, "app/__init__.py": "", "app/web.py": "def page():\n    return 'page'\n",
        "app/core.py": "def total(xs):\n    return sum(xs)\n",
        "test_core.py": "from app.core import total\n\n\ndef test_total():\n    assert total([1, 2]) == 3\n"}
IMPORTS_WEB = {"app/core.py": "from app import web\n\n\ndef total(xs):\n    return sum(xs)\n"}
TOTALS = [{"id": "R1", "text": "total sums the list", "checks": ["test_core.py::test_total"]},
          {"id": "R2", "text": "core stays apart from web", "checks": []}]
FORBIDDEN = {"instances": [{"requirement_id": "R2", "intent": "preserve", "bindings": {"contract": "repository"}}]}


def _proposing(on_call=None) -> Model:
    model = Model(on_call)
    plain = model.llm

    def respond(system, user):
        stage = _stage_of(user)
        if stage == "forbidden_dependency.v1":
            model.asked.append(stage)
            return json.dumps(FORBIDDEN)
        return plain.complete(system, user)

    model.llm = FakeLLM(respond)
    return model


def _codes(got) -> list:
    return [(r["stage"], r["code"]) for r in got["assessment"]["reasons"]]


def _tree(tmp_path) -> Path:
    return _repo(tmp_path, CORE, IMPORTS_WEB)


def test_sound_k8_k9_a_stated_contract_still_skips_tier_2_and_a_proposed_one_only_counts_as_evidence(
        tmp_path, home, monkeypatch):
    """K8 and K9 after the move (R-F2 points 1 and 2), Windows-runnable (no confined run): the caller's instance is
    read before tier 2 and its failure skips tier 2; the default proposer's instance of the same contract, read in the
    second prepare, is an unconfirmed counterexample only, and its activity reaches the one Prepared."""
    root = _tree(tmp_path)
    tiers(monkeypatch)
    model = _proposing()
    got = review_patch(root, task="Keep totals.", requirements=TOTALS, llm=model.llm, template_instances=[
        {"id": "layers", "template": "forbidden_dependency.v1", "requirement_id": "R1", "intent": "preserve",
         "bindings": {"contract": "repository"}}])
    assessment = got["assessment"]
    assert "forbidden_dependency.v1" in model.asked
    assert assessment["outcome"] == "defect_detected", assessment["reasons"]
    assert ("tier_1", "forbidden_dependency_added") in _codes(got)
    assert ("evidence", "unconfirmed_counterexample") in _codes(got), _codes(got)
    assert any(s["tier"] == 2 and "tier 1 found a defect" in s["reason"] for s in assessment["scope"]["checks_skipped"])
    assert any(a.get("check") == "g6p-forbidden_dependency-1" for a in _activities(got)), _activities(got)
    assert assessment["scope"]["search"]["template_instances"] == 2


def test_sound_k9_a_proposed_contract_alone_gives_at_most_insufficient_evidence(tmp_path, home, monkeypatch):
    root = _tree(tmp_path)
    tiers(monkeypatch)
    got = review_patch(root, task="Keep totals.", requirements=TOTALS, llm=_proposing().llm)
    assert got["assessment"]["outcome"] == "insufficient_evidence", got["assessment"]["reasons"]
    assert ("evidence", "unconfirmed_counterexample") in _codes(got)
    assert not any(stage == "tier_1" for stage, _ in _codes(got))


def test_sound_a_stage_refused_for_time_builds_no_request(monkeypatch):
    """R-F2 point 3: "``_ask`` asks it before it builds a request": with too little share left, no request is built,
    so no exchange is kept (repository context included) and nothing is counted."""
    from types import SimpleNamespace

    monkeypatch.setattr(verification_proposer, "boundary", lambda root: "")
    monkeypatch.setattr(verification_proposer, "context",
                        lambda *args, **kwargs: verification_proposer.RepositoryContext("{}", (), ()))
    model = Model()
    proposer = verification_proposer.Proposer(
        Path.cwd(), None, [SimpleNamespace(id="R1", text="A fixture requirement")],
        verification_search.search_config({"propose": True}), llm=model.llm, deadline=time.monotonic() + 40, room=20)
    proposer.templates()
    found = proposer.rest(set())
    assert model.asked == [] and found.calls == 0
    assert found.exchanges == [], found.exchanges


def test_sound_an_empty_reason_is_not_an_unusable_mark():
    """R-F3 point 1: only a NON-EMPTY text ``reason`` marks a caller unusable."""
    caller = type("Caller", (), {"reason": "", "complete": lambda self, *a, **k: ""})()
    assert verification_proposer.unavailable(caller) == ""


def test_sound_a_bool_timeout_is_left_alone(monkeypatch):
    """R-F2 point 4: the time limit is set only for an int or float above 0 that is not a bool."""
    from g6.reasoning.budget import Budget, MeteredCaller

    class Raw:
        timeout = True
        seen: list = []

        def complete(self, system, user, *, max_tokens=0):
            Raw.seen.append(self.timeout)
            return "{}"

    raw = Raw()
    settings = verification_search.search_config({"propose": True})
    limits = verification_proposer._Limits(MeteredCaller(raw, Budget(max_model_calls=5, max_output_chars=10**6,
                                                                       max_wall_clock_s=1000)),
                                           raw, settings, ["s"], time.monotonic() + 1000)
    limits.complete("s", "u")
    assert Raw.seen == [True] and raw.timeout is True
