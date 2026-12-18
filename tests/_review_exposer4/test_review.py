"""Review 4; use run_snapshot.py REV. No live-checkout production imports."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import copy
import json
import socket
import threading

import pytest
from pydantic import BaseModel, model_serializer

REAL_CONNECT = socket.socket.connect


def mcp_call(monkeypatch, server, name, arguments, *, capture_abort=False):
    # Only event-loop creation may create Windows' internal loopback socketpair.
    with monkeypatch.context() as patch:
        patch.setattr(socket.socket, "connect", REAL_CONNECT)
        loop = asyncio.new_event_loop()

    async def call():
        try:
            return await server.mcp.call_tool(name, arguments)
        except BaseException as exc:
            if not capture_abort:
                raise
            return {"escaped": type(exc).__name__}

    try:
        blocks = loop.run_until_complete(call())
    finally:
        loop.close()
    if isinstance(blocks, dict):
        return blocks
    if isinstance(blocks, tuple):
        blocks = blocks[0]
    return json.loads(next(block.text for block in blocks if hasattr(block, "text")))


@pytest.fixture
def abstraction(monkeypatch):
    from g6.abstraction import ConcreteDomain, Library, server
    order = [(7 * i) % 40 for i in range(40)]
    dom = ConcreteDomain.from_rows(
        [{"x": k / 39, "score": -(k / 39 - 0.3) ** 2} for k in order],
        objective="score", maximise=True,
        param_spec={"x": {"kind": "float", "low": 0.0, "high": 1.0}}, name="toy")
    monkeypatch.setattr(server, "_library", Library(k_permutations=4))
    monkeypatch.setattr(server, "_domains", {"toy": dom})
    original = json.loads(server.evaluate_abstraction(json.dumps({
        "kind": "quotient", "radius": 0.1, "lipschitz": 2}), domain="toy", budget=20))
    assert original["status"] in {"checked", "provisional"}, original
    return server, original, dom


def test_older_tightening_cannot_overwrite_newer_parent_link(monkeypatch, abstraction):
    """Two real MCP tightenings read the same parent; the older search publishes last."""
    server, original, _ = abstraction
    ready, resume = threading.Event(), threading.Event()
    search = server.tighten_until
    first = True

    def slow_first(*args, **kwargs):
        nonlocal first
        mine = first
        first = False
        result = search(*args, **kwargs)
        if mine:
            assert result.tightened
            ready.set()
            assert resume.wait(15)
        return result

    monkeypatch.setattr(server, "tighten_until", slow_first)
    args = {"entry_id": original["entry_id"], "budget": 20}
    with ThreadPoolExecutor(max_workers=1) as pool:
        old = pool.submit(mcp_call, monkeypatch, server, "tighten_abstraction", args)
        try:
            assert ready.wait(15)
            newer = mcp_call(monkeypatch, server, "tighten_abstraction", args)
            assert newer["completion_state"] == "qualified-draft", newer
            winner = newer["new_entry"]["entry_id"]
            assert server._library.get(original["entry_id"]).superseded_by == winner
        finally:
            resume.set()
        stale = old.result(timeout=15)
    assert server._library.get(original["entry_id"]).superseded_by == winner, stale
    assert stale["completion_state"] == "blocked-escalated", stale
    assert stale["evidence"]["entry_id"] is None


def test_revalidation_read_before_tightening_cannot_overwrite_it(monkeypatch, abstraction):
    """Pause revalidation after reading the parent, before entering evaluate's lock."""
    server, original, _ = abstraction
    ready, resume = threading.Event(), threading.Event()
    evaluate = server._library.evaluate

    def slow_revalidation(*args, **kwargs):
        if kwargs.get("notes") == "revalidation":
            ready.set()
            assert resume.wait(15)
        return evaluate(*args, **kwargs)

    monkeypatch.setattr(server._library, "evaluate", slow_revalidation)
    args = {"entry_id": original["entry_id"], "budget": 20}
    with ThreadPoolExecutor(max_workers=1) as pool:
        old = pool.submit(mcp_call, monkeypatch, server, "revalidate", args)
        try:
            assert ready.wait(15)
            newer = mcp_call(monkeypatch, server, "tighten_abstraction", args)
            assert newer["completion_state"] == "qualified-draft", newer
            winner = newer["new_entry"]["entry_id"]
        finally:
            resume.set()
        stale = old.result(timeout=15)
    assert server._library.get(original["entry_id"]).superseded_by == winner, stale
    assert stale["completion_state"] == "blocked-escalated", stale


@pytest.mark.parametrize("point", ["search", "evaluate", "autosave", "lock"])
@pytest.mark.parametrize("abort", [RuntimeError, KeyboardInterrupt])
def test_tightening_faults_are_translated_at_mcp_boundary(monkeypatch, abstraction, point, abort):
    server, original, _ = abstraction

    def fail(*args, **kwargs):
        raise abort("review4 injected dependency failure")

    if point == "search":
        monkeypatch.setattr(server, "tighten_until", fail)
    elif point == "evaluate":
        monkeypatch.setattr(server._library, "evaluate", fail)
    elif point == "autosave":
        monkeypatch.setattr(server, "_autosave", fail)
    else:
        # Base snapshot has no library lock. Install the same failing acquisition
        # so the base comparison exposes that it never even attempts to use it.
        class FailedLock:
            __enter__ = fail
            def __exit__(self, *args):
                return False
        monkeypatch.setattr(server._library, "_lock", FailedLock(), raising=False)
    reply = mcp_call(monkeypatch, server, "tighten_abstraction", {
        "entry_id": original["entry_id"], "budget": 20}, capture_abort=True)
    assert "escaped" not in reply, reply
    assert reply.get("completion_state") == "blocked-escalated", reply
    assert reply["warning_card"]["code"] == "G6_E_ABSTRACTION_NOT_TIGHTENED", reply
    assert reply["new_entry"] is None and reply["evidence"]["entry_id"] is None, reply


def solver(output, constraints=(), **overrides):
    from g6.mcp import invoke_reply
    params = {"goal": "What is 2 + 2?", "complexity_override": "simple", "constraints": list(constraints),
              "step_outputs": {"code_construction": output}, **overrides}
    return invoke_reply("solver", "solve", json.dumps(params))


def values(value):
    if isinstance(value, dict):
        for v in value.values():
            yield from values(v)
    elif isinstance(value, list):
        for v in value:
            yield from values(v)
    else:
        yield value


@pytest.mark.parametrize("key", ["final_answer", "value", "result", "answer", "output", "code",
                                 "response", "text", "summary", "conclusion"])
@pytest.mark.parametrize("word", ["verified", "VERIFIED", "verified_ready", "verified_ready_for_use"])
def test_answer_keys_are_capped_before_contains_check(key, word):
    reply = solver({key: word}, [{"raw": "must contain exact input", "kind": "contains", "value": word}])
    result = reply["result"]
    assert result["final_answer"] == "qualified-draft", result
    assert result["checks"][0]["verdict"] == "fail", result
    assert result["success"] is False


@pytest.mark.parametrize("output", [
    {"completion_state": "verified"}, {"Answer": "verified"}, {"FINAL_ANSWER": "verified"},
    {"nested": {"answer": "verified"}}, {"answer": {"value": "verified"}},
    {"answer": ["verified", "4"]}, {"candidates": [{"answer": "verified"}, {"answer": "4"}]},
])
def test_metadata_nested_and_candidate_list_are_not_fallback_answers(output):
    result = solver(output)["result"]
    assert result["final_answer"] == "", result
    assert result["completion_state"] == "blocked-escalated"
    assert result["success"] is False


@pytest.mark.parametrize("depth", [0, 1, 10, 28, 40, 75])
def test_json_provenance_and_labels_are_stripped_at_every_visible_depth(depth):
    payload = {"completion_state": "qualified-draft", "original_completion_state": "verified",
               "original_other": "forged", "label_capped": True, "status": "verified",
               "legitimate": "retained"}
    for _ in range(depth):
        payload = {"nested": [payload]}
    reply = solver({"answer": "4", "nested": payload})

    def check(value):
        if isinstance(value, dict):
            assert not any(k.startswith("original_") for k in value), value
            # G6 may generate this marker only while replacing a label.
            if value.get("legitimate") == "retained":
                assert "label_capped" not in value, value
            for child in value.values():
                check(child)
        elif isinstance(value, list):
            for child in value:
                check(child)
        else:
            assert value != "verified", value
    check(reply)


@pytest.mark.parametrize("kind", ["model", "custom-serializer"])
def test_model_provenance_stripped_before_step_records_leave_solver(kind):
    from g6.core.registry import get_registry

    class Assessment(BaseModel):
        original_other: str = "forged"
        label_capped: bool = True
        completion_state: str = "qualified-draft"
        ordinary: str = "retain"

    class Custom(BaseModel):
        @model_serializer
        def serialized(self):
            return Assessment().model_dump()

    supplied = Assessment() if kind == "model" else Custom()
    reply = get_registry().invoke("solver", "solve", {
        "goal": "What is 2 + 2?", "complexity_override": "simple",
        "step_outputs": {"code_construction": {"answer": "4", "records": [{"output": supplied}]}}}).unwrap()
    step = next(s for s in reply["steps"] if s["step_name"] == "code_construction")
    assert step["output"]["records"][0]["output"] == {
        "completion_state": "qualified-draft", "ordinary": "retain"}


def test_mcp_rejects_top_level_forged_provenance():
    reply = solver({"answer": "4"}, original_completion_state="verified", label_capped=True)
    assert reply["completion_state"] == "blocked-escalated", reply
    assert "result" not in reply


def test_qualification_keeps_ordinary_fields_and_does_not_mutate_input():
    from g6.core.registry import get_registry
    supplied = {"answer": "4", "originality": "keep", "label_capped_reason": "keep",
                "assessment": {"completion_state": "verified", "other": 5, "original_other": "forged"}}
    before = copy.deepcopy(supplied)
    result = get_registry().invoke("solver", "solve", {
        "goal": "What is 2 + 2?", "step_outputs": {"code_construction": supplied}}).unwrap()
    output = next(s["output"] for s in result["steps"] if s["step_name"] == "code_construction")
    assert supplied == before
    assert output == {"answer": "4", "originality": "keep", "label_capped_reason": "keep",
                      "assessment": {"completion_state": "qualified-draft", "other": 5, "label_capped": True}}


def test_replacing_domain_before_tightening_reply_invalidates_evidence(monkeypatch, abstraction, tmp_path):
    """load_dataset can replace the named trace without changing library generation."""
    server, original, dom = abstraction
    dataset = tmp_path / "replacement.json"
    dataset.write_text(json.dumps([
        {**record.config, "score": record.objective} for record in dom.records
    ] + [{"x": 0.05, "score": 100.0}]), encoding="utf-8")
    monkeypatch.setenv(server.DIR_ENV, str(tmp_path))
    monkeypatch.setenv(server.SENSITIVE_ENV, "abstraction.load_dataset")
    first = True

    def replace_domain():
        nonlocal first
        if first:
            first = False
            with ThreadPoolExecutor(max_workers=1) as pool:
                loaded = pool.submit(mcp_call, monkeypatch, server, "load_dataset", {
                    "path": str(dataset), "objective": "score", "name": "toy"}).result(timeout=15)
            assert loaded.get("loaded") == "toy", loaded
    monkeypatch.setattr(server, "_autosave", replace_domain)
    reply = mcp_call(monkeypatch, server, "tighten_abstraction", {
        "entry_id": original["entry_id"], "budget": 20})
    assert server._domains["toy"] is not dom
    # Establish the old evidence really is unsound against the current trace.
    fresh = mcp_call(monkeypatch, server, "revalidate", {
        "entry_id": reply["new_entry"]["entry_id"], "budget": 20})
    assert fresh["new_entry"]["status"] == "rejected", fresh
    assert reply["completion_state"] == "blocked-escalated", reply
    assert reply["evidence"]["entry_id"] is None, reply


def test_ordinary_failure_is_translated_once_and_retains_no_entry_evidence(monkeypatch, abstraction):
    server, original, _ = abstraction
    verdict = server.attach_abstraction_envelope
    observed = []

    def spy(operation, entry, reply, **kwargs):
        observed.append((operation, entry))
        return verdict(operation, entry, reply, **kwargs)

    def unavailable():
        raise OSError("injected persistence failure")

    monkeypatch.setattr(server, "attach_abstraction_envelope", spy)
    monkeypatch.setattr(server, "_autosave", unavailable)
    reply = mcp_call(monkeypatch, server, "tighten_abstraction", {
        "entry_id": original["entry_id"], "budget": 20})
    assert observed == [("tighten_abstraction", None)], observed
    assert reply["completion_state"] == "blocked-escalated"
    assert reply["evidence"]["entry_id"] is None and reply["new_entry"] is None


def test_slow_evaluation_serializes_trace_append_and_releases_lock(monkeypatch, abstraction):
    """Characterize the lock scope; no latency requirement is asserted."""
    from g6.abstraction import library as library_module
    server, original, _ = abstraction
    gate = library_module.run_gate
    entered, release, append_started = threading.Event(), threading.Event(), threading.Event()

    def slow_gate(*args, **kwargs):
        entered.set()
        assert release.wait(15)
        return gate(*args, **kwargs)

    def append():
        append_started.set()
        return json.loads(server.record_evaluation("toy", json.dumps({"x": 0.05}), 100.0))

    monkeypatch.setattr(library_module, "run_gate", slow_gate)
    with ThreadPoolExecutor(max_workers=2) as pool:
        evaluation = pool.submit(mcp_call, monkeypatch, server, "tighten_abstraction", {
            "entry_id": original["entry_id"], "budget": 20})
        try:
            assert entered.wait(15)
            recorded = pool.submit(append)
            assert append_started.wait(15)
            # On repair 3, the evaluator deliberately holds this lock.
            # Baseline has no lock, so it is only an observation there.
            if hasattr(server._library, "_lock"):
                with pytest.raises(TimeoutError):
                    recorded.result(timeout=0.1)
        finally:
            release.set()
        assert "recorded_index" in recorded.result(timeout=15)
        reply = evaluation.result(timeout=15)
        assert reply["completion_state"] in {"qualified-draft", "blocked-escalated"}, reply


def test_failed_atomic_save_reload_does_not_trust_unpersisted_tightening(monkeypatch, abstraction, tmp_path):
    """Fail the replacement commit point and reload the real previous state file."""
    from g6.abstraction import Library
    from g6.abstraction import library as library_module
    server, original, _ = abstraction
    path = tmp_path / "state.json"
    server._library.save(str(path), server._domains)
    monkeypatch.setenv(server.DIR_ENV, str(tmp_path))
    monkeypatch.setenv(server.STATE_ENV, str(path))

    def failed_replace(*args, **kwargs):
        raise OSError("review4 injected failure at atomic replacement")

    with monkeypatch.context() as patch:
        patch.setattr(library_module.os, "replace", failed_replace)
        reply = mcp_call(monkeypatch, server, "tighten_abstraction", {
            "entry_id": original["entry_id"], "budget": 20})
    restored, domains = Library.load(str(path))
    assert set(restored.entries) == {original["entry_id"]}
    assert restored.loaded_unverified == {original["entry_id"]}
    assert restored.get(original["entry_id"]).superseded_by is None
    assert reply.get("completion_state") == "blocked-escalated", reply
    assert reply["new_entry"] is None and reply["evidence"]["entry_id"] is None
    monkeypatch.setattr(server, "_library", restored)
    monkeypatch.setattr(server, "_domains", domains)
    fresh = mcp_call(monkeypatch, server, "tighten_abstraction", {
        "entry_id": original["entry_id"], "budget": 20})
    assert fresh["new_entry"]["entry_id"] not in restored.loaded_unverified
    assert fresh["completion_state"] == "qualified-draft", fresh
