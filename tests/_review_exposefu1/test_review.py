"""Follow-up adversarial review 1. Import production only via run_snapshot.py."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import importlib.util
import json
import socket
import threading

import pytest

REAL_CONNECT = socket.socket.connect

def mcp_call(monkeypatch, server, name, arguments):
    # Windows event-loop construction uses an internal loopback socketpair.
    with monkeypatch.context() as patch:
        patch.setattr(socket.socket, "connect", REAL_CONNECT)
        loop = asyncio.new_event_loop()
    async def dispatch():
        try:
            return await server.mcp.call_tool(name, arguments)
        except BaseException as exc:
            return {"escaped": type(exc).__name__, "message": str(exc)}
    try:
        blocks = loop.run_until_complete(dispatch())
    finally:
        loop.close()
    if isinstance(blocks, dict):
        return blocks
    if isinstance(blocks, tuple):
        blocks = blocks[0]
    return json.loads(next(block.text for block in blocks if hasattr(block, "text")))

def nested_mcp(monkeypatch, server, name, arguments):
    """Callbacks run inside MCP's loop; dispatch the second MCP call on its own thread."""
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(mcp_call, monkeypatch, server, name, arguments).result(timeout=15)

@pytest.fixture
def abstraction(monkeypatch):
    from g6.abstraction import ConcreteDomain, Library, server
    dom = ConcreteDomain.from_rows(
        [{"x": k / 39, "score": -(k / 39 - 0.3) ** 2} for k in [(7 * i) % 40 for i in range(40)]],
        objective="score", param_spec={"x": {"kind": "float", "low": 0., "high": 1.}}, name="toy")
    monkeypatch.setattr(server, "_library", Library(k_permutations=4))
    monkeypatch.setattr(server, "_domains", {"toy": dom})
    original = mcp_call(monkeypatch, server, "evaluate_abstraction", {
        "spec_json": json.dumps({"kind": "quotient", "radius": .1, "lipschitz": 2}),
        "domain": "toy", "budget": 20})
    assert original["status"] in {"checked", "provisional"}, original
    return server, original, dom

def blocked(reply, operation="tighten_abstraction"):
    assert "escaped" not in reply, reply
    assert reply["completion_state"] == "blocked-escalated", reply
    assert reply["warning_card"]["code"] == "G6_E_ABSTRACTION_NOT_TIGHTENED", reply
    assert reply["request_id"] and reply["run_id"]
    assert reply["evidence"]["entry_id"] is None
    assert reply["evidence"]["module_status"] == ""
    assert reply["verification_report"]["operation"] == operation
    assert reply["human_review_required"] is True
    assert reply["claims_ledger"] == {} and reply["grounding_quality"] == {}

def replacement(monkeypatch, server, dom, tmp_path):
    path = tmp_path / "replacement.json"
    path.write_text(json.dumps([{**r.config, "score": r.objective} for r in dom.records]
                               + [{"x": .05, "score": 100.}]), encoding="utf-8")
    monkeypatch.setenv(server.DIR_ENV, str(tmp_path))
    monkeypatch.setenv(server.SENSITIVE_ENV, "abstraction")
    reply = mcp_call(monkeypatch, server, "load_dataset", {
        "path": str(path), "objective": "score", "name": "toy"})
    assert reply.get("loaded") == "toy", reply

def test_revalidation_domain_replacement_cannot_publish_stale_child(monkeypatch, abstraction, tmp_path):
    """Replacement happens after the read but before the real evaluation lock."""
    server, original, dom = abstraction
    state_path = tmp_path / "state.json"
    monkeypatch.setenv(server.DIR_ENV, str(tmp_path))
    monkeypatch.setenv(server.STATE_ENV, str(state_path))
    server._library.save(str(state_path), server._domains)
    ready, resume = threading.Event(), threading.Event()
    evaluate = server._library.evaluate
    def paused(*args, **kwargs):
        if kwargs.get("notes") == "revalidation":
            ready.set()
            assert resume.wait(15)
        return evaluate(*args, **kwargs)
    monkeypatch.setattr(server._library, "evaluate", paused)
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(mcp_call, monkeypatch, server, "revalidate", {
            "entry_id": original["entry_id"], "budget": 20})
        try:
            assert ready.wait(15)
            replacement(monkeypatch, server, dom, tmp_path)
            before = set(server._library.entries)
        finally:
            resume.set()
        reply = pending.result(timeout=15)
    # Independently demonstrate that the child published from the saved domain
    # is unsound on the domain now registered under the same name.
    stale_child = reply.get("new_entry")
    if stale_child:
        from g6.abstraction import Library
        saved, saved_domains = Library.load(str(state_path))
        assert saved.get(original["entry_id"]).superseded_by == stale_child["entry_id"]
        assert saved.get(stale_child["entry_id"]).trace_len == 40
        assert len(saved_domains["toy"].records) == 41
        assert stale_child["status"] in {"checked", "provisional"}, reply
        fresh = mcp_call(monkeypatch, server, "revalidate", {
            "entry_id": stale_child["entry_id"], "budget": 20})
        assert fresh["new_entry"]["status"] == "rejected", fresh
    assert server._library.get(original["entry_id"]).superseded_by is None, reply
    assert set(server._library.entries) == before, reply
    blocked(reply, "revalidate")

@pytest.mark.parametrize("initial_fault", [RuntimeError, KeyboardInterrupt])
def test_interrupt_in_failure_envelope_still_returns_full_reply(monkeypatch, abstraction, initial_fault):
    """One interrupt in the real envelope builder while translating a failed search."""
    from g6.abstraction import g6_adapter
    server, original, _ = abstraction
    build = g6_adapter._build_envelope
    fired = []
    def interrupted(*args, **kwargs):
        if not fired:
            fired.append(True)
            raise KeyboardInterrupt("interrupt while building blocked reply")
        return build(*args, **kwargs)
    def failed_search(*args, **kwargs):
        raise initial_fault("search failed")
    monkeypatch.setattr(g6_adapter, "_build_envelope", interrupted)
    monkeypatch.setattr(server, "tighten_until", failed_search)
    reply = mcp_call(monkeypatch, server, "tighten_abstraction", {
        "entry_id": original["entry_id"], "budget": 20})
    assert fired
    blocked(reply)

def server_instance(original, name):
    """Load the named revision's real server into a second independent instance."""
    spec = importlib.util.spec_from_file_location("g6.abstraction." + name, original.__file__)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

def test_shared_state_stale_instance_cannot_erase_newer_successor(monkeypatch, abstraction, tmp_path):
    """Two real MCP servers load one file; an older in-memory writer saves last."""
    from g6.abstraction import Library
    server, original, _ = abstraction
    path = tmp_path / "state.json"
    server._library.save(str(path), server._domains)
    other = server_instance(server, "review_other_server")
    other._library, other._domains = Library.load(str(path))
    monkeypatch.setenv(server.DIR_ENV, str(tmp_path))
    monkeypatch.setenv(server.STATE_ENV, str(path))
    first = mcp_call(monkeypatch, server, "tighten_abstraction", {
        "entry_id": original["entry_id"], "budget": 20})
    assert first["completion_state"] == "qualified-draft", first
    newest = mcp_call(monkeypatch, server, "revalidate", {
        "entry_id": original["entry_id"], "budget": 20})
    assert newest["completion_state"] == "qualified-draft", newest
    winner = newest["new_entry"]["entry_id"]
    before, _ = Library.load(str(path))
    assert before.get(original["entry_id"]).superseded_by == winner
    stale = mcp_call(monkeypatch, other, "tighten_abstraction", {
        "entry_id": original["entry_id"], "budget": 20})
    restored, _ = Library.load(str(path))
    assert restored.get(original["entry_id"]).superseded_by == winner, stale
    assert winner in restored.entries, stale
    blocked(stale)

@pytest.mark.parametrize("point", ["verdict", "lock-release"])
def test_single_interrupt_returns_envelope_and_releases_lock(monkeypatch, abstraction, point):
    server, original, _ = abstraction
    real_lock = server._library._lock
    fired = []
    if point == "verdict":
        ordinary = server.attach_abstraction_envelope
        def once(*args, **kwargs):
            if not fired:
                fired.append(True)
                raise KeyboardInterrupt("verdict interrupted")
            return ordinary(*args, **kwargs)
        monkeypatch.setattr(server, "attach_abstraction_envelope", once)
    else:
        class InterruptAfterRelease:
            def __enter__(self):
                return real_lock.__enter__()
            def __exit__(self, *args):
                real_lock.__exit__(*args)
                if not fired:
                    fired.append(True)
                    raise KeyboardInterrupt("release interrupted")
        monkeypatch.setattr(server._library, "_lock", InterruptAfterRelease())
    reply = mcp_call(monkeypatch, server, "tighten_abstraction", {
        "entry_id": original["entry_id"], "budget": 20})
    def acquire():
        got = real_lock.acquire(timeout=2)
        if got:
            real_lock.release()
        return got
    with ThreadPoolExecutor(max_workers=1) as pool:
        assert pool.submit(acquire).result(timeout=4), "library lock retained after interrupt"
    blocked(reply)

def test_direct_record_append_during_search_invalidates_reply(monkeypatch, abstraction):
    """Public Python domain mutation, consumed through the real MCP tightening surface."""
    server, original, dom = abstraction
    search = server.tighten_until
    def append_after_search(*args, **kwargs):
        result = search(*args, **kwargs)
        dom.append({"x": .05}, 100.)
        return result
    monkeypatch.setattr(server, "tighten_until", append_after_search)
    reply = mcp_call(monkeypatch, server, "tighten_abstraction", {
        "entry_id": original["entry_id"], "budget": 20})
    # This path is a candidate only: the real evaluator may reject the changed trace.
    assert reply["completion_state"] == "blocked-escalated", reply

def test_revalidation_fresh_after_trace_append_is_not_refused(monkeypatch, abstraction):
    """All evaluation reads occur after a real MCP append, so its evidence is fresh."""
    server, original, _ = abstraction
    evaluate = server._library.evaluate
    first = True
    def append_before_evaluation(*args, **kwargs):
        nonlocal first
        if first:
            first = False
            recorded = nested_mcp(monkeypatch, server, "record_evaluation", {
                "domain": "toy", "config_json": json.dumps({"x": .3}), "objective": 0.})
            assert recorded.get("n_records") == 41, recorded
        return evaluate(*args, **kwargs)
    monkeypatch.setattr(server._library, "evaluate", append_before_evaluation)
    reply = mcp_call(monkeypatch, server, "revalidate", {
        "entry_id": original["entry_id"], "budget": 20})
    assert reply["new_entry"]["trace_len"] == 41, reply
    assert reply["new_entry"]["status"] in {"checked", "provisional"}, reply
    assert reply["completion_state"] == "qualified-draft", reply

@pytest.mark.parametrize("operation", ["tighten_abstraction", "revalidate"])
@pytest.mark.parametrize("has_successor", [False, True])
def test_current_successor_is_captured_for_fresh_work(monkeypatch, abstraction, operation, has_successor):
    server, original, _ = abstraction
    args = {"entry_id": original["entry_id"], "budget": 20}
    if has_successor:
        previous = mcp_call(monkeypatch, server, "revalidate", args)
        assert previous["completion_state"] == "qualified-draft", previous
    fresh = mcp_call(monkeypatch, server, operation, args)
    assert fresh["completion_state"] == "qualified-draft", fresh
    assert server._library.get(original["entry_id"]).superseded_by == fresh["new_entry"]["entry_id"]

def test_other_parent_publication_cannot_be_overwritten(monkeypatch, abstraction):
    server, original, _ = abstraction
    other = mcp_call(monkeypatch, server, "evaluate_abstraction", {
        "spec_json": json.dumps({"kind": "quotient", "radius": .12, "lipschitz": 2}),
        "domain": "toy", "budget": 20})
    search = server.tighten_until
    ready, resume = threading.Event(), threading.Event()
    first = True
    def paused(*args, **kwargs):
        nonlocal first
        mine, first = first, False
        result = search(*args, **kwargs)
        if mine:
            ready.set()
            assert resume.wait(15)
        return result
    monkeypatch.setattr(server, "tighten_until", paused)
    with ThreadPoolExecutor(max_workers=1) as pool:
        older = pool.submit(mcp_call, monkeypatch, server, "tighten_abstraction", {
            "entry_id": original["entry_id"], "budget": 20})
        try:
            assert ready.wait(15)
            winner = mcp_call(monkeypatch, server, "tighten_abstraction", {
                "entry_id": other["entry_id"], "budget": 20})
            assert winner["completion_state"] == "qualified-draft", winner
        finally:
            resume.set()
        reply = older.result(timeout=15)
    assert server._library.get(other["entry_id"]).superseded_by == winner["new_entry"]["entry_id"]
    # Conservative global generation: even another parent cancels this search.
    blocked(reply)

def test_same_name_reload_is_detected_before_publication(monkeypatch, abstraction, tmp_path):
    server, original, dom = abstraction
    path = tmp_path / "identical.json"
    path.write_text(json.dumps([{**r.config, "score": r.objective} for r in dom.records]), encoding="utf-8")
    monkeypatch.setenv(server.DIR_ENV, str(tmp_path))
    monkeypatch.setenv(server.SENSITIVE_ENV, "abstraction")
    search = server.tighten_until
    def reload_after_search(*args, **kwargs):
        result = search(*args, **kwargs)
        loaded = nested_mcp(monkeypatch, server, "load_dataset", {
            "path": str(path), "objective": "score", "name": "toy"})
        assert loaded.get("loaded") == "toy", loaded
        return result
    monkeypatch.setattr(server, "tighten_until", reload_after_search)
    reply = mcp_call(monkeypatch, server, "tighten_abstraction", {
        "entry_id": original["entry_id"], "budget": 20})
    blocked(reply)
    assert server._library.get(original["entry_id"]).superseded_by is None

class ReviewAbort(BaseException):
    pass

@pytest.mark.parametrize("abort", [SystemExit, GeneratorExit, ReviewAbort])
def test_other_baseexceptions_propagate_deliberately(monkeypatch, abstraction, abort):
    server, original, _ = abstraction
    def fail(*args, **kwargs):
        raise abort("deliberate propagation")
    monkeypatch.setattr(server, "tighten_until", fail)
    reply = mcp_call(monkeypatch, server, "tighten_abstraction", {
        "entry_id": original["entry_id"], "budget": 20})
    assert reply == {"escaped": abort.__name__, "message": "deliberate propagation"}

def test_mcp_load_state_aba_is_guarded_by_library_identity(monkeypatch, abstraction, tmp_path):
    server, original, _ = abstraction
    monkeypatch.setenv(server.DIR_ENV, str(tmp_path))
    monkeypatch.setenv(server.SENSITIVE_ENV, "abstraction")
    path = tmp_path / "before_successor.json"
    saved = mcp_call(monkeypatch, server, "save_state", {"path": str(path)})
    assert "saved" in saved, saved
    search = server.tighten_until
    def aba_after_search(*args, **kwargs):
        result = search(*args, **kwargs)
        published = nested_mcp(monkeypatch, server, "revalidate", {
            "entry_id": original["entry_id"], "budget": 20})
        first_successor = published["new_entry"]["entry_id"]
        loaded = nested_mcp(monkeypatch, server, "load_state", {"path": str(path)})
        assert "loaded" in loaded, loaded
        assert server._library.get(original["entry_id"]).superseded_by is None
        again = nested_mcp(monkeypatch, server, "revalidate", {
            "entry_id": original["entry_id"], "budget": 20})
        assert again["new_entry"]["entry_id"] == first_successor
        return result
    monkeypatch.setattr(server, "tighten_until", aba_after_search)
    reply = mcp_call(monkeypatch, server, "tighten_abstraction", {
        "entry_id": original["entry_id"], "budget": 20})
    blocked(reply)
    assert len(server._library.entries) == 2

# LEAD NOTE 2026-12-09 (commit-point ruling): the review's original expectation (meta(toy) already replaced while
# lift's evaluator is paused) is superseded. Every state change happens in one commit step after evaluation, so:
# (a) while lift evaluates, meta(toy) still shows the OLD domain and the staged meta-domain is invisible;
# (b) a competing replacement that commits first makes the lift refuse: nothing published, nothing autosaved, and
#     the generation is not advanced by the lift;
# (c) with no competitor, the lift commits once after evaluation and the generation advances exactly once.
@pytest.mark.parametrize("competitor", [True, False])
def test_lift_domain_replacement_is_versioned_before_evaluation(monkeypatch, abstraction, tmp_path, competitor):
    """A real MCP lift publishes its meta-domain only at the commit point, after evaluation."""
    server, original, dom = abstraction
    for radius in (.12, .15, .2):
        entry = mcp_call(monkeypatch, server, "evaluate_abstraction", {
            "spec_json": json.dumps({"kind": "quotient", "radius": radius, "lipschitz": 2}),
            "domain": "toy", "budget": 20})
        assert "entry_id" in entry, entry
    # Domain handles are caller-selected. Pre-existing data under a meta-domain
    # name makes lift's replacement observable without any fake domain.
    state_path = tmp_path / "state.json"
    monkeypatch.setenv(server.STATE_ENV, str(state_path))
    path = tmp_path / "meta.json"
    path.write_text(json.dumps([{**r.config, "score": r.objective} for r in dom.records]), encoding="utf-8")
    monkeypatch.setenv(server.DIR_ENV, str(tmp_path))
    monkeypatch.setenv(server.SENSITIVE_ENV, "abstraction")
    loaded = mcp_call(monkeypatch, server, "load_dataset", {
        "path": str(path), "objective": "score", "name": "meta(toy)"})
    assert loaded.get("loaded") == "meta(toy)", loaded
    old_domain = server._domains["meta(toy)"]
    start_generation = server._library._generation
    ready, resume = threading.Event(), threading.Event()
    evaluate = server._library.evaluate
    def held_lift(*args, **kwargs):
        if kwargs.get("notes") == "lifted to meta-domain":
            ready.set()
            assert resume.wait(15)
        return evaluate(*args, **kwargs)
    monkeypatch.setattr(server._library, "evaluate", held_lift)
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(mcp_call, monkeypatch, server, "lift_abstraction", {
            "entry_id": original["entry_id"], "domain": "toy"})
        try:
            assert ready.wait(15)
            # (a) the staged meta-domain is invisible; nothing has committed.
            assert server._domains["meta(toy)"] is old_domain
            assert server._library._generation == start_generation
            if competitor:
                other = tmp_path / "other.json"
                other.write_text(json.dumps([{**r.config, "score": r.objective} for r in dom.records[:5]]),
                                 encoding="utf-8")
                won = mcp_call(monkeypatch, server, "load_dataset", {
                    "path": str(other), "objective": "score", "name": "meta(toy)"})
                assert won.get("loaded") == "meta(toy)", won
                competing_domain = server._domains["meta(toy)"]
                competing_generation = server._library._generation
                entries_before = set(server._library.entries)
                saved_before = state_path.read_bytes()
        finally:
            resume.set()
        lifted = pending.result(timeout=15)
    if competitor:
        # (b) the lift refuses; nothing published or autosaved; generation not advanced by the lift.
        assert "escaped" not in lifted, lifted
        assert lifted["completion_state"] == "blocked-escalated", lifted
        assert lifted.get("lifted_entry") is None, lifted
        assert set(server._library.entries) == entries_before
        assert server._domains["meta(toy)"] is competing_domain
        assert len(competing_domain.records) == 5
        assert server._library._generation == competing_generation
        assert state_path.read_bytes() == saved_before
    else:
        # (c) one commit after evaluation: the lifted entry and meta-domain are live, generation +1 exactly.
        assert "lifted_entry" in lifted and lifted["lifted_entry"], lifted
        assert lifted["lifted_entry"]["entry_id"] in server._library.entries
        assert server._domains["meta(toy)"] is not old_domain
        assert len(server._domains["meta(toy)"].records) == 4
        assert server._library._generation == start_generation + 1
