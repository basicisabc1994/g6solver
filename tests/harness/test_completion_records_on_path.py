# SPDX-License-Identifier: Apache-2.0
"""A completion record that is malformed, partial or torn is an explicit error on the paths a person uses
(``g6_review_until_clean`` over MCP and the Stop hook), never a clean review; and the records the 0.4.0 loop wrote still
load and repeat as they ended. These tests import nothing new, so they run against the 0.4.0 code as well, where the
damaged-record ones fail (deferral 8, typed completion records; port of wire-typed-fu-4)."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from g6.core import cloud_consent as cloud
from g6.core.storage import state_path
from g6.harness import completion_hook as hook
from g6.harness import completion_loop as loop
from g6.mcp import review_loop
from tests.core.test_mcp_review_loop import TASK, Rig, reviewer
from tests.harness.test_completion_hook import hooked, prompt, recorded, repo, stop  # noqa: F401 - repo is a fixture

pytestmark = pytest.mark.usefixtures("declared_mcp_grants")
UNREADABLE = "cannot read this run's retained completion record"
BASE_RECORDS = Path(__file__).parent / "fixtures" / "completion_records_a9f8d8cb.json"


def republished(folder: Path, body: bytes) -> bytes:
    """``body`` as the run's state with a receipt that matches it: the bytes are read, then judged by their shape."""
    cloud.write_retained(folder / "state.json", body)
    return body


def edited(body: bytes, change) -> bytes:
    state = json.loads(body)
    change(state)
    return json.dumps(state).encode("utf-8")


#: Records a reader past their shape would take for a clean review (each from a run that ended clean).
DAMAGES = {
    "a settled run with no code": lambda body: edited(body, lambda s: s.pop("code")),
    "a settled run with no ending": lambda body: edited(body, lambda s: s.pop("ending")),
    "a code that is not text": lambda body: edited(body, lambda s: s.update(code=None)),
    "done that is not true or false": lambda body: edited(body, lambda s: s.update(done="yes")),
    "an ending the loop never gives": lambda body: edited(body, lambda s: s.update(ending="great")),
    "a review with no verdict": lambda body: edited(body, lambda s: s["reviews"][-1].pop("verdict")),
    "a review whose results are not a mapping": lambda body: edited(body, lambda s: s["reviews"][-1].update(results=[])),
    # json keeps the last of a key given twice, so a reader that allows it reads this as clean
    "a code given twice": lambda body: b'{"code": "G6_E_NO_CLEAN_REVIEW", ' + body[1:],
}


def test_a_damaged_record_over_mcp_is_no_clean_review_and_stays_as_it_is(tmp_path, monkeypatch):
    rig = Rig(tmp_path, monkeypatch)
    rig.approve(reviewer("none"))
    rig.failing = set()
    rig.edit()
    first = rig.step()
    assert (first["ok"], first["ending"]) == (True, "clean")
    folder = hook.folder("mcp:one")
    clean = (folder / "state.json").read_bytes()
    for name, damage in DAMAGES.items():
        body = republished(folder, damage(clean))
        got = rig.step()
        assert (got["ok"], got["completion_state"], got["ending"], got["warning_card"]["code"]) == (
            False, "blocked-escalated", "untested", loop.NO_CLEAN_REVIEW), name
        # Its origin is unknown, so this client gets the withheld reply, which still says what to do.
        assert got.get("recovery") == review_loop.NEW_SESSION, name
        assert first["report"] not in json.dumps(got), name      # nothing of a record it cannot read is repeated
        assert (folder / "state.json").read_bytes() == body, name     # and nothing is written over it
    republished(folder, clean)
    again = rig.step()
    assert (again["ok"], again["ending"], again["note"]) == (True, "clean", loop.ALREADY_ENDED)


def test_the_stop_hook_says_it_cannot_read_a_partial_record_and_the_next_prompt_starts_anew(repo, monkeypatch, capsys):  # noqa: F811
    hooked(monkeypatch, capsys, "prompt", prompt(repo, "the task"))
    run = hook.current("s1", recorded())
    loop._finish(run, {}, "THE CLEAN REPORT", ending="clean")
    body = republished(run, DAMAGES["a settled run with no code"]((run / "state.json").read_bytes()))
    code, out, _ = hooked(monkeypatch, capsys, "stop", stop(repo))
    said = json.loads(out)["systemMessage"]
    assert code == 0 and UNREADABLE in said and "no review of it counts as clean" in said
    assert loop.ALREADY_ENDED not in said and "THE CLEAN REPORT" not in said
    assert (run / "state.json").read_bytes() == body
    hooked(monkeypatch, capsys, "prompt", prompt(repo, "the next task"))
    assert recorded()["run"] == 1 and hook.current("s1", recorded()) != run     # a loop of its own, past the torn one
    assert (run / "state.json").read_bytes() == body


def test_unreadable_state_is_not_reported_as_a_sharing_refusal(tmp_path):
    session = tmp_path / "run"
    session.mkdir()
    (session / "state.json").write_bytes(b'{}')
    state = loop._load(session)
    assert state["code"] not in (cloud.REQUIRED, cloud.STATE_UNAVAILABLE, loop.CONSENT_STATE_AFTER_SEND)
    assert state["code"] == loop.NO_CLEAN_REVIEW and state["ending"] == "untested"
    assert "g6_cloud_grant" not in state["stop"] and UNREADABLE in state["stop"]
    assert cloud.UNKNOWN in loop.source_refs(state)


@pytest.mark.parametrize("orphan", ["state.sha256", "state.json.new", "state.sha256.new"])
def test_an_incomplete_first_publication_is_not_a_fresh_run(tmp_path, orphan):
    session = tmp_path / "run"
    session.mkdir()
    target = session / orphan
    target.write_bytes(b"unfinished publication")
    state = loop._load(session)
    assert state.get("done") is True and state["code"] == loop.NO_CLEAN_REVIEW and UNREADABLE in state["stop"]
    assert target.read_bytes() == b"unfinished publication" and not (session / "state.json").exists()


def test_receipt_replace_failure_leaves_an_unreadable_publication(tmp_path, monkeypatch):
    session = tmp_path / "run"
    loop._save(session, {"started": 1.0}, sources=())
    replace = os.replace

    def held_receipt(source, target):
        if Path(target) == session / "state.sha256":
            raise PermissionError("receipt held by a reader")
        return replace(source, target)

    monkeypatch.setattr(os, "replace", held_receipt)
    with pytest.raises(PermissionError, match="receipt held"):
        loop._save(session, {"started": 2.0}, sources=())
    state = loop._load(session)
    assert state["code"] == loop.NO_CLEAN_REVIEW and "started" not in state


def test_settlement_keeps_the_owing_mark_of_an_unreadable_run(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    session = state_path("completion_loop", "torn")
    session.mkdir(parents=True)
    (session / "state.json").write_bytes(b"{}")
    mark = state_path(*loop.OWING, session.name)
    mark.parent.mkdir(parents=True)
    mark.touch()
    loop.settle()
    assert mark.is_file() and (session / "state.json").read_bytes() == b"{}"


@pytest.mark.parametrize("state", [{"done": True}, {"done": True, "code": "", "ending": "clean", "reviews": [{}]},
                                   {"started": "now"}], ids=["settled-with-no-code", "review-with-nothing", "started-text"])
def test_the_loop_never_writes_a_record_it_could_not_read_back(tmp_path, state):
    with pytest.raises(ValueError):
        loop._save(tmp_path / "run", state, sources=())
    assert not (tmp_path / "run" / "state.json").exists()


def test_the_loop_never_writes_over_a_record_it_could_not_read(tmp_path):
    session = tmp_path / "run"
    session.mkdir()
    (session / "state.json").write_bytes(b"{}")
    with pytest.raises(ValueError):
        loop._save(session, loop._load(session), sources=())
    assert (session / "state.json").read_bytes() == b"{}"


# The records the base wrote: tests/harness/fixtures/completion_records_a9f8d8cb.json says how they were made.


def base_runs() -> dict:
    return json.loads(BASE_RECORDS.read_text(encoding="utf-8"))["runs"]


def installed(folder: Path, run: dict, scratch: Path) -> bytes:
    """The run's record in ``folder``, written as the base wrote it (``json.dumps`` of the state) with its scratch folder
    put back, so its paths name this test's folders (the base wrote them on Windows; here they take this system's
    separator); its receipt as ``cloud.write_retained`` makes it."""
    def back(value):
        if isinstance(value, str):
            return str(scratch) + value.removeprefix("<scratch>").replace("\\", os.sep) if value.startswith(
                "<scratch>") else value
        if isinstance(value, list):
            return [back(one) for one in value]
        return {back(k): back(v) for k, v in value.items()} if isinstance(value, dict) else value

    state = back(json.loads(run["state"]))
    body = json.dumps(state).encode("utf-8")
    folder.mkdir(parents=True, exist_ok=True)
    cloud.write_retained(folder / "state.json", body)
    for one in state.get("reviews", ()):      # each reviewer's test, where the base's loop left it in the run's folder
        if one.get("test") and Path(one["test_path"]).is_relative_to(folder):
            Path(one["test_path"]).parent.mkdir(parents=True, exist_ok=True)
            Path(one["test_path"]).write_text(one["test"] + "\n", encoding="utf-8")
    if run["report"] is not None:
        (folder / "report.md").write_bytes(run["report"].encode("utf-8"))
    return body


@pytest.mark.parametrize("name", sorted(base_runs()))
def test_a_record_the_base_wrote_loads_as_it_was_written(tmp_path, name):
    run = base_runs()[name]
    body = installed(tmp_path / "run", run, tmp_path)
    state = loop._load(tmp_path / "run")
    assert UNREADABLE not in str(state.get("stop", ""))
    assert dict(state) == json.loads(body)
    assert json.dumps(state).encode("utf-8") == body       # written again, it is the same bytes
    if run["report"] is not None:
        assert loop.read_report(tmp_path / "run", state) == run["report"]


@pytest.mark.parametrize("name", sorted(set(base_runs()) - {"continuing"}))
def test_a_run_the_base_ended_repeats_as_it_ended(tmp_path, monkeypatch, name):
    run = base_runs()[name]
    rig = Rig(tmp_path, monkeypatch)
    rig.edit(run["edit"])
    folder = hook.folder("mcp:one")
    folder.mkdir(parents=True)
    with loop._held(folder):
        review_loop._asked(str(rig.repo), TASK, rig.base, folder)
    installed(folder, run, tmp_path)
    got = review_loop.step(str(rig.repo), TASK, "one", rig.base)
    was = run["reply"]
    assert (got["ok"], got["completion_state"], got["action"], got["ending"], got["warning_card"]["code"]) == (
        was["ok"], was["completion_state"], was["action"], was["ending"], was["code"])
    assert got["note"] == loop.ALREADY_ENDED and "recovery" not in got


def test_a_run_the_base_left_going_goes_on_to_its_end(tmp_path, monkeypatch):
    run = base_runs()["continuing"]
    rig = Rig(tmp_path, monkeypatch)
    rig.approve(reviewer("none"))
    rig.failing = set()
    rig.edit(run["edit"])
    folder = hook.folder("mcp:one")
    folder.mkdir(parents=True)
    with loop._held(folder):
        review_loop._asked(str(rig.repo), TASK, rig.base, folder)
    installed(folder, run, tmp_path)
    monkeypatch.setattr(loop, "LOOP_S", 10**10)    # the loop's time runs from the record's start, which was long ago
    rig.edit("def double(x):\n    return 2 * x\n")
    got = rig.step()
    # The reply carries the base run's origins, which this test's client was never granted, so over MCP it is withheld
    # (ok False); what the loop did is read from the run itself.
    state = loop._load(folder)
    assert got["ending"] == "fixed" and (state["done"], state["code"], state["ending"]) == (True, "", "fixed")
    first = json.loads(run["state"])["reviews"][0]      # the base's review is read as the first of the run
    assert len(state["reviews"]) == 2 and all(state["reviews"][0][key] == first[key] for key in ("n", "verdict", "patch"))
