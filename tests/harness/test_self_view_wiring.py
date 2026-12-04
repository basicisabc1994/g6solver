"""Hook delivery uses only session events and the fixed summary template."""
from dataclasses import replace
from types import SimpleNamespace

import pytest

from g6.harness import completion_hook as hook, self_view, session_frame


_REAL_SELF_VIEW = self_view.self_view


def _observed(events, clock):
    """A view in which one inventory was observed (the summary then has something to say)."""
    view = _REAL_SELF_VIEW([], clock=clock)
    return replace(view, not_observed=tuple(name for name in self_view.INVENTORIES if name != "checks"))


def test_fixed_summary_is_written_with_delivery_point(monkeypatch):
    writes = []
    boundary = SimpleNamespace(write=lambda kind, data: writes.append((kind, data)))
    frame = SimpleNamespace(boundary=boundary, _events=lambda: [])
    monkeypatch.setattr(session_frame, "current", lambda: frame)
    monkeypatch.setattr(self_view, "self_view", _observed)
    text = hook._session_summary("stop", "stop_reason")
    assert text == self_view.summary(_observed([], lambda: 0.0)) and len(text) <= 600
    assert writes[0][0] == "self_view" and writes[0][1]["delivered"] == "stop_reason"


def test_a_record_with_nothing_observed_delivers_nothing(monkeypatch):
    # LEAD RULING L4 2026-12-04: an all-"unknown" summary tells the agent nothing and lengthens every prompt and block
    # reason, so the hook delivers (and records) a summary only when the session's record observed something.
    writes = []
    boundary = SimpleNamespace(write=lambda kind, data: writes.append((kind, data)))
    monkeypatch.setattr(session_frame, "current", lambda: SimpleNamespace(boundary=boundary, _events=lambda: []))
    assert hook._session_summary("prompt", "prompt_context") == ""
    assert hook._session_summary("stop", "stop_reason") == ""
    assert writes == []


def test_prompt_hints_off_and_record_off_do_not_read_events(monkeypatch):
    from g6.core import keys
    monkeypatch.setattr(keys, "get", lambda name: "off")
    monkeypatch.setattr(session_frame, "current", lambda: (_ for _ in ()).throw(AssertionError("frame accessed")))
    assert hook._session_summary("prompt", "prompt_context") == ""
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "off")
    assert hook._session_summary("stop", "stop_reason") == ""


@pytest.fixture
def review_rig(tmp_path, monkeypatch):
    """Real review and typed record; only the confined runner is scripted."""
    import hashlib
    from g6.core.ledger import digest
    from g6.core.llm import NoModel
    from g6.harness import patch_review
    from g6.workforce import receipt_store, repo_tests
    from tests.harness.test_patch_review import BAD, GOOD, TEST, ADD, _git, result

    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    root = tmp_path / "repo"
    root.mkdir()
    (root / "calc.py").write_text(BAD, encoding="utf-8")
    (root / "test_calc.py").write_text(TEST, encoding="utf-8", newline="\n")
    _git(root, "init", "-q")
    _git(root, "add", ".")
    _git(root, "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
         "-c", "commit.gpgsign=false", "commit", "-qm", "base")
    (root / "calc.py").write_text(GOOD, encoding="utf-8")
    calls = []
    receipts = {}
    sha = hashlib.sha256(TEST.encode()).hexdigest()

    def run(side, ids):
        found = result([ADD]) if side == "patch" else result(failed=[ADD], messages={ADD: "recorded failure"})
        raw = {**found, "completed": side == "patch", "source_before": "a" * 64}
        # The receipt binds these exact raw fields; no report text supplies events.
        body = {"tests": list(ids), "source_before": raw["source_before"], "source_after": raw["source_before"],
                "check_digests": {"test_calc.py": sha}, "result": {"verdict": raw["verdict"],
                "completed": raw["completed"]}}
        raw["receipt"] = digest(body)
        receipts[raw["receipt"]] = body
        calls.append((side, sha, raw, body))
        return raw

    monkeypatch.setattr(repo_tests, "run", lambda root, ids, **kw: run("patch", ids))
    monkeypatch.setattr(repo_tests, "run_at_base", lambda change, ids, **kw: run("base", ids))
    monkeypatch.setattr(receipt_store, "lookup_learning", lambda receipt, **kw: receipts.get(receipt))
    frame = session_frame.bind("review-checks", root, "Repair addition", "HEAD", client="codex", phase="repair")
    assert frame is not None

    def review():
        # LEAD NOTE 2026-12-04: "kind" is set by G6, never by a request (G6_E_INPUT_VALIDATION); the fixture
        # named it, so the review refused before any run. Only that key is removed.
        return patch_review.review_patch(root, task="Repair addition", requirements=[{
            "id": "R", "text": "Keep addition", "checks": [ADD]}],
            llm=NoModel(), search={"propose": False, "test_adequacy": False})

    return SimpleNamespace(frame=frame, calls=calls, review=review)


@pytest.mark.usefixtures("declared_mcp_grants")
def test_review_records_each_run_and_side_from_the_runner_receipt(review_rig):
    rig = review_rig
    with session_frame.use(rig.frame):
        reply = rig.review()
    assert reply["ok"], reply
    events = rig.frame._events()
    checks = [e for e in events if e.kind == "check_recorded"]
    assert len(checks) == len(rig.calls) > 0
    assert {side for side, *_ in rig.calls} == {"patch", "base"}
    for index, (event, (side, sha, raw, receipt)) in enumerate(zip(checks, rig.calls, strict=True)):
        assert {k: v for k, v in event.data.items() if k not in {
            "w_version", "session_id", "phase", "seq", "invocation_id"}} == {
                "check_sha256": sha, "side": side, "kind": "suite",
                **({"receipt_sha256": raw["receipt"]} if raw["receipt"] else {}),
                "verdict": receipt["result"]["verdict"], "completed": True,
                "source_unchanged": receipt["source_before"] == receipt["source_after"],
                "seconds": raw["seconds"], "run_index": index}
    assert set(self_view.self_view(events, clock=lambda: 0.0).not_observed) == set(self_view.INVENTORIES) - {"checks"}
    assert not any(e.kind.startswith(("authority_", "memory_", "requirement_", "prediction", "hypothesis")) for e in events)


@pytest.mark.usefixtures("declared_mcp_grants")
@pytest.mark.parametrize("mode", ["no-frame", "off", "write-failure"])
def test_recording_unavailable_leaves_review_byte_identical(review_rig, monkeypatch, mode):
    import json
    from g6.harness import patch_review

    rig = review_rig
    # Freeze only the review clock, so byte equality also covers duration fields.
    monkeypatch.setattr(patch_review.time, "monotonic", lambda: 1.0)
    with session_frame.use(None):
        expected = json.dumps(rig.review()["assessment"], sort_keys=True)
    rig.calls.clear()
    if mode == "off":
        monkeypatch.setenv("G6_WORKFLOW_RECORD", "off")
    elif mode == "write-failure":
        def fail(*args, **kwargs):
            raise OSError("record unavailable")
        monkeypatch.setattr(session_frame.typed_writer, "append_typed", fail)
    with session_frame.use(None if mode == "no-frame" else rig.frame):
        actual = json.dumps(rig.review()["assessment"], sort_keys=True)
    assert rig.calls
    assert actual == expected
    assert not any(e.kind == "check_recorded" for e in rig.frame._events())


@pytest.mark.usefixtures("declared_mcp_grants")
def test_mcp_review_outside_a_hook_session_records_no_checks(review_rig, monkeypatch):
    import asyncio
    from fastmcp import Client
    from g6.mcp import build_server
    from tests.core.test_mcp_mission import data, finished

    rig = review_rig
    monkeypatch.setenv("G6_MCP_SENSITIVE", "patch_review.review")
    async def review():
        async with Client(build_server()) as client:
            return await finished(client, data(await client.call_tool("g6_review_patch", {
                "repo": str(rig.frame.repo), "task": rig.frame.task, "requirements": [],
                "search": {"propose": False}})), detail="full")
    with session_frame.use(None):
        reply = asyncio.run(review())
    assert reply["ok"], reply
    assert rig.calls
    assert not any(e.kind == "check_recorded" for e in rig.frame._events())
