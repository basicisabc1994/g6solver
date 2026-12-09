# SPDX-License-Identifier: Apache-2.0
"""Follow-up repair 1: stale publications, replaced domains and MCP aborts."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
import threading

import pytest


def mcp_call(server, name, arguments):
    async def dispatch():
        # Capture shutdown exceptions inside the coroutine so they cannot stop
        # pytest's event loop; the caller asserts their identity below.
        try:
            return await server.mcp.call_tool(name, arguments)
        except (KeyboardInterrupt, SystemExit, GeneratorExit) as exc:
            return exc

    blocks = asyncio.run(dispatch())
    if isinstance(blocks, (KeyboardInterrupt, SystemExit, GeneratorExit)):
        return blocks
    if isinstance(blocks, tuple):
        blocks = blocks[0]
    return json.loads(next(block.text for block in blocks if hasattr(block, "text")))


@pytest.fixture
def abstraction(monkeypatch):
    from g6.abstraction import ConcreteDomain, Library, server

    domain = ConcreteDomain.from_rows(
        [{"x": k / 39, "score": -(k / 39 - 0.3) ** 2} for k in [(7 * i) % 40 for i in range(40)]],
        objective="score", maximise=True,
        param_spec={"x": {"kind": "float", "low": 0.0, "high": 1.0}}, name="toy")
    monkeypatch.setattr(server, "_library", Library(k_permutations=4))
    monkeypatch.setattr(server, "_domains", {"toy": domain})
    monkeypatch.delenv(server.STATE_ENV, raising=False)
    original = mcp_call(server, "evaluate_abstraction", {
        "spec_json": json.dumps({"kind": "quotient", "radius": 0.1, "lipschitz": 2}),
        "domain": "toy", "budget": 20})
    assert original["status"] in {"checked", "provisional"}
    return server, original, domain


def assert_blocked(reply, operation):
    assert isinstance(reply, dict), f"exception escaped: {reply!r}"
    assert reply["completion_state"] == "blocked-escalated", reply
    assert reply["warning_card"]["code"] == "G6_E_ABSTRACTION_NOT_TIGHTENED"
    assert reply["request_id"] and reply["run_id"]
    assert reply["human_review_required"] is True
    assert reply["evidence"]["entry_id"] is None
    assert reply["evidence"]["module_status"] == ""
    assert reply["verification_report"]["operation"] == operation
    assert reply["verification_report"]["module_status"] == ""
    assert reply["claims_ledger"] == {} and reply["grounding_quality"] == {}


@pytest.mark.parametrize("older_operation", ["tighten_abstraction", "revalidate"])
def test_stale_publication_preserves_newer_successor(monkeypatch, abstraction, older_operation):
    """An unconditional successor assignment breaks this real MCP interleaving."""
    server, original, _ = abstraction
    ready, resume = threading.Event(), threading.Event()
    if older_operation == "tighten_abstraction":
        search = server.tighten_until
        first = True

        def paused_search(*args, **kwargs):
            nonlocal first
            mine, first = first, False
            result = search(*args, **kwargs)
            if mine:
                assert result.tightened
                ready.set()
                assert resume.wait(15), "newer tightening did not finish"
            return result

        monkeypatch.setattr(server, "tighten_until", paused_search)
    else:
        evaluate = server._library.evaluate

        def paused_evaluate(*args, **kwargs):
            if kwargs.get("notes") == "revalidation":
                ready.set()
                assert resume.wait(15), "newer tightening did not finish"
            return evaluate(*args, **kwargs)

        monkeypatch.setattr(server._library, "evaluate", paused_evaluate)

    arguments = {"entry_id": original["entry_id"], "budget": 20}
    with ThreadPoolExecutor(max_workers=1) as pool:
        older = pool.submit(mcp_call, server, older_operation, arguments)
        try:
            assert ready.wait(15), "older operation did not reach its read barrier"
            newer = mcp_call(server, "tighten_abstraction", arguments)
            assert newer["completion_state"] == "qualified-draft", newer
            winner = newer["new_entry"]["entry_id"]
            entries_after_winner = set(server._library.entries)
        finally:
            resume.set()
        stale = older.result(timeout=15)
    assert server._library.get(original["entry_id"]).superseded_by == winner, stale
    assert_blocked(stale, older_operation)
    assert stale["new_entry"] is None
    assert set(server._library.entries) == entries_after_winner


@pytest.mark.parametrize("boundary", ["search", "autosave"])
def test_replaced_domain_invalidates_tightening(monkeypatch, abstraction, tmp_path, boundary):
    """Missing generation invalidation lets old-domain evidence reach the caller."""
    server, original, domain = abstraction
    dataset = tmp_path / "replacement.json"
    dataset.write_text(json.dumps([
        {**record.config, "score": record.objective} for record in domain.records
    ] + [{"x": 0.05, "score": 100.0}]), encoding="utf-8")
    monkeypatch.setenv(server.DIR_ENV, str(tmp_path))
    monkeypatch.setenv(server.SENSITIVE_ENV, "abstraction.load_dataset")
    ready, resume = threading.Event(), threading.Event()
    search = server.tighten_until
    first = True

    def barrier():
        nonlocal first
        if first:
            first = False
            ready.set()
            assert resume.wait(15), "domain replacement did not finish"

    if boundary == "search":
        def paused_search(*args, **kwargs):
            result = search(*args, **kwargs)
            barrier()
            return result

        monkeypatch.setattr(server, "tighten_until", paused_search)
    else:
        monkeypatch.setattr(server, "_autosave", barrier)

    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(mcp_call, server, "tighten_abstraction", {
            "entry_id": original["entry_id"], "budget": 20})
        try:
            assert ready.wait(15), "tightening did not reach the barrier"
            loaded = mcp_call(server, "load_dataset", {
                "path": str(dataset), "objective": "score", "name": "toy"})
            assert loaded["loaded"] == "toy", loaded
        finally:
            resume.set()
        reply = pending.result(timeout=15)
    assert server._domains["toy"] is not domain
    assert_blocked(reply, "tighten_abstraction")


@pytest.mark.parametrize("point", ["search", "evaluate", "autosave", "lock"])
@pytest.mark.parametrize("abort", [KeyboardInterrupt, SystemExit, GeneratorExit])
def test_tightening_interrupt_envelope_and_shutdown_propagation(monkeypatch, abstraction, point, abort):
    """Catch KeyboardInterrupt explicitly; catching BaseException breaks shutdown."""
    server, original, _ = abstraction
    injected = abort("injected dependency abort")

    def fail(*args, **kwargs):
        raise injected

    if point == "search":
        monkeypatch.setattr(server, "tighten_until", fail)
    elif point == "evaluate":
        monkeypatch.setattr(server._library, "evaluate", fail)
    elif point == "autosave":
        monkeypatch.setattr(server, "_autosave", fail)
    else:
        class FailedLock:
            __enter__ = fail

            def __exit__(self, *args):
                return False

        monkeypatch.setattr(server._library, "_lock", FailedLock())

    reply = mcp_call(server, "tighten_abstraction", {"entry_id": original["entry_id"], "budget": 20})
    if abort is KeyboardInterrupt:
        assert_blocked(reply, "tighten_abstraction")
        assert reply["new_entry"] is None
        assert "KeyboardInterrupt" in reply["error"]
    else:
        assert reply is injected
