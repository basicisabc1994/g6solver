# SPDX-License-Identifier: Apache-2.0
"""Repair 2: stage evidence, then atomically compare and publish through MCP."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import importlib.util
import json
import socket
import threading

import pytest


REAL_CONNECT = socket.socket.connect


def call(monkeypatch, server, operation, arguments):
    with monkeypatch.context() as patch:
        patch.setattr(socket.socket, "connect", REAL_CONNECT)
        loop = asyncio.new_event_loop()

    async def dispatch():
        try:
            return await server.mcp.call_tool(operation, arguments)
        except (KeyboardInterrupt, SystemExit, GeneratorExit) as exc:
            return exc

    try:
        blocks = loop.run_until_complete(dispatch())
    finally:
        loop.close()
    if isinstance(blocks, (KeyboardInterrupt, SystemExit, GeneratorExit)):
        return blocks
    if isinstance(blocks, tuple):
        blocks = blocks[0]
    return json.loads(next(block.text for block in blocks if hasattr(block, "text")))


@pytest.fixture
def setup(monkeypatch):
    from g6.abstraction import ConcreteDomain, Library, server

    dom = ConcreteDomain.from_rows(
        [{"x": k / 39, "score": -(k / 39 - .3) ** 2} for k in [(7 * i) % 40 for i in range(40)]],
        objective="score", param_spec={"x": {"kind": "float", "low": 0., "high": 1.}}, name="toy")
    monkeypatch.setattr(server, "_library", Library(k_permutations=4))
    monkeypatch.setattr(server, "_domains", {"toy": dom})
    monkeypatch.delenv(server.STATE_ENV, raising=False)
    original = call(monkeypatch, server, "evaluate_abstraction", {
        "spec_json": json.dumps({"kind": "quotient", "radius": .1, "lipschitz": 2}),
        "domain": "toy", "budget": 20})
    assert original["status"] in {"checked", "provisional"}, original
    return server, original, dom


# LEAD NOTE 2026-12-10 (expose-fu3 r2c): a missing saved library under a confirmed generation is LIBRARY_CORRUPT with its own text
CORRUPT_CAUSES = (
    "Saved library content changed without a new generation",
    "invalid saved library generation",
    "Saved library missing",
)


# LEAD NOTE 2026-12-10 (expose-fu3 r2): the expected code comes from the test's known cause.
def expected_code(cause=None):
    if cause in CORRUPT_CAUSES:
        return "G6_E_LIBRARY_CORRUPT"
    return "G6_E_ABSTRACTION_NOT_TIGHTENED"


def blocked(reply, operation, *, cause=None):
    assert isinstance(reply, dict), repr(reply)
    assert reply["completion_state"] == "blocked-escalated", reply
    # LEAD NOTE 2026-12-10 (expose-inert-fu3 GREEN): NOT_TIGHTENED everywhere except the three corrupt causes.
    assert reply["warning_card"]["code"] == expected_code(cause), reply
    assert reply["request_id"] and reply["run_id"]
    assert reply["evidence"]["entry_id"] is None
    assert reply["evidence"]["module_status"] == ""
    assert reply["verification_report"]["operation"] == operation
    assert reply["human_review_required"] is True
    assert reply["claims_ledger"] == {} and reply["grounding_quality"] == {}


def state(monkeypatch, server, folder):
    path = folder / "state.json"
    monkeypatch.setenv(server.DIR_ENV, str(folder))
    monkeypatch.setenv(server.STATE_ENV, str(path))
    monkeypatch.setenv(server.SENSITIVE_ENV, "abstraction")
    server._library.save(str(path), server._domains)
    return path


def test_two_servers_preserve_saved_lineage(monkeypatch, setup, tmp_path):
    """Removing the disk CAS lets an older independent instance erase a child."""
    from g6.abstraction import Library

    server, original, _ = setup
    path = state(monkeypatch, server, tmp_path)
    spec = importlib.util.spec_from_file_location("g6.abstraction.repair2_other", server.__file__)
    other = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(other)
    other._library, other._domains = Library.load(str(path))
    ready, resume = threading.Event(), threading.Event()
    search = other.tighten_until

    def pause(*args, **kwargs):
        result = search(*args, **kwargs)
        ready.set()
        assert resume.wait(15)
        return result

    monkeypatch.setattr(other, "tighten_until", pause)
    args = {"entry_id": original["entry_id"], "budget": 20}
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(call, monkeypatch, other, "tighten_abstraction", args)
        try:
            assert ready.wait(15)
            winner = call(monkeypatch, server, "revalidate", args)
            assert winner["completion_state"] == "qualified-draft", winner
            saved = path.read_bytes()
        finally:
            resume.set()
        stale = pending.result(timeout=15)
    blocked(stale, "tighten_abstraction")
    assert path.read_bytes() == saved
    restored, _ = Library.load(str(path))
    assert restored.get(original["entry_id"]).superseded_by == winner["new_entry"]["entry_id"]
    # LEAD NOTE 2026-12-09 (expose-fu2 r1, self-heal ruling): the live facade heals to the durable disk successor; the reply stays blocked (stale facade never served as current)
    assert other._library.get(original["entry_id"]).superseded_by == winner["new_entry"]["entry_id"]


@pytest.mark.parametrize("operation", ["revalidate", "lift_abstraction"])
def test_domain_change_before_commit_publishes_nothing(monkeypatch, setup, tmp_path, operation):
    """A pre-evaluation pause must never expose staged entries or domains."""
    server, original, dom = setup
    if operation == "lift_abstraction":
        for radius in (.12, .15, .2):
            call(monkeypatch, server, "evaluate_abstraction", {
                "spec_json": json.dumps({"kind": "quotient", "radius": radius, "lipschitz": 2}),
                "domain": "toy", "budget": 20})
    path = state(monkeypatch, server, tmp_path)
    replacement = tmp_path / "replacement.json"
    replacement.write_text(json.dumps([{**r.config, "score": r.objective} for r in dom.records]
                                      + [{"x": .05, "score": 100.}]), encoding="utf-8")
    ready, resume = threading.Event(), threading.Event()
    evaluate = server._library.evaluate

    def pause(*args, **kwargs):
        if kwargs.get("notes") in {"revalidation", "lifted to meta-domain"}:
            ready.set()
            assert resume.wait(15)
        return evaluate(*args, **kwargs)

    monkeypatch.setattr(server._library, "evaluate", pause)
    arguments = {"entry_id": original["entry_id"]}
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(call, monkeypatch, server, operation, arguments)
        try:
            assert ready.wait(15)
            # Lift's staged domain must remain invisible even while evaluation waits.
            assert "meta(toy)" not in server._domains
            loaded = call(monkeypatch, server, "load_dataset", {
                "path": str(replacement), "objective": "score", "name": "toy"})
            assert loaded["loaded"] == "toy", loaded
            saved = path.read_bytes()
            entries = set(server._library.entries)
            generation = server._library._generation
        finally:
            resume.set()
        reply = pending.result(timeout=15)
    blocked(reply, operation)
    assert set(server._library.entries) == entries
    assert server._library._generation == generation
    assert server._library.get(original["entry_id"]).superseded_by is None
    assert "meta(toy)" not in server._domains
    assert path.read_bytes() == saved


def test_trace_append_before_revalidation_reads_remains_fresh(monkeypatch, setup):
    """The evaluator reads all 41 records; pre-read trace growth is not stale evidence."""
    server, original, _ = setup
    ready, resume = threading.Event(), threading.Event()
    evaluate = server._library.evaluate

    def pause(*args, **kwargs):
        if kwargs.get("notes") == "revalidation":
            ready.set()
            assert resume.wait(15)
        return evaluate(*args, **kwargs)

    monkeypatch.setattr(server._library, "evaluate", pause)
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(call, monkeypatch, server, "revalidate", {
            "entry_id": original["entry_id"], "budget": 20})
        try:
            assert ready.wait(15)
            recorded = call(monkeypatch, server, "record_evaluation", {
                "domain": "toy", "config_json": json.dumps({"x": .3}), "objective": 0.})
            assert recorded["n_records"] == 41, recorded
        finally:
            resume.set()
        reply = pending.result(timeout=15)
    assert reply["completion_state"] == "qualified-draft", reply
    assert reply["new_entry"]["trace_len"] == 41


@pytest.mark.parametrize("search_fault", [RuntimeError, KeyboardInterrupt])
@pytest.mark.parametrize("envelope_fault", [RuntimeError, KeyboardInterrupt])
def test_failure_envelope_has_precomputed_fallback(monkeypatch, setup, search_fault, envelope_fault):
    from g6.abstraction import g6_adapter

    server, original, _ = setup

    def search(*args, **kwargs):
        raise search_fault("search failed")

    def envelope(*args, **kwargs):
        raise envelope_fault("envelope failed")

    monkeypatch.setattr(server, "tighten_until", search)
    monkeypatch.setattr(g6_adapter, "_build_envelope", envelope)
    reply = call(monkeypatch, server, "tighten_abstraction", {"entry_id": original["entry_id"]})
    blocked(reply, "tighten_abstraction")


@pytest.mark.parametrize("abort", [SystemExit, GeneratorExit])
@pytest.mark.parametrize("point", ["search", "failure-envelope"])
def test_shutdown_propagates(monkeypatch, setup, abort, point):
    from g6.abstraction import g6_adapter

    server, original, _ = setup
    injected = abort("shutdown")

    def shutdown(*args, **kwargs):
        raise injected

    if point == "search":
        monkeypatch.setattr(server, "tighten_until", shutdown)
    else:
        def failed(*args, **kwargs):
            raise RuntimeError("search failed")

        monkeypatch.setattr(server, "tighten_until", failed)
        monkeypatch.setattr(g6_adapter, "_build_envelope", shutdown)
    assert call(monkeypatch, server, "tighten_abstraction", {"entry_id": original["entry_id"]}) is injected


def test_legacy_state_without_generation_loads(monkeypatch, setup, tmp_path):
    from g6.abstraction import Library

    server, original, _ = setup
    path = tmp_path / "legacy.json"
    legacy = server._library.to_state(server._domains)
    legacy.pop("generation", None)
    legacy["library"].pop("generation", None)
    path.write_text(json.dumps(legacy), encoding="utf-8")
    lib, domains = Library.load(str(path))
    assert original["entry_id"] in lib.entries
    lib.save(str(path), domains)
    assert isinstance(json.loads(path.read_text())["generation"], int)
