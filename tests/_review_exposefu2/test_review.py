"""Adversarial FU review 2. Run only with this directory's snapshot runner."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import importlib.util
import json
import os
from pathlib import Path
import socket
import sys

import pytest

REAL_CONNECT = socket.socket.connect


def call(monkeypatch, server, name, arguments):
    with monkeypatch.context() as patch:
        # Only event-loop construction needs Windows' internal socketpair.
        patch.setattr(socket.socket, "connect", REAL_CONNECT)
        loop = asyncio.new_event_loop()

    async def dispatch():
        try:
            return await server.mcp.call_tool(name, arguments)
        except BaseException as exc:
            # Test-only capture, so an escaped interrupt does not kill pytest.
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


def nested(monkeypatch, server, name, arguments):
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(call, monkeypatch, server, name, arguments).result(timeout=15)


def other_instance(server):
    spec = importlib.util.spec_from_file_location("g6.abstraction.fu2_other", server.__file__)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# LEAD NOTE 2026-12-10 (expose-inert-fu3 GREEN): only the two corrupt causes carry LIBRARY_CORRUPT.
CORRUPT_CAUSES = ("Saved library content changed without a new generation", "invalid saved library generation")


def expected_code(reply):
    error = str(reply.get("error") or "")
    if any(cause in error for cause in CORRUPT_CAUSES):
        return "G6_E_LIBRARY_CORRUPT"
    return "G6_E_ABSTRACTION_NOT_TIGHTENED"


def blocked(reply, operation="tighten_abstraction"):
    assert "escaped" not in reply, reply
    assert reply["completion_state"] == "blocked-escalated", reply
    # LEAD NOTE 2026-12-10 (expose-inert-fu3 GREEN): NOT_TIGHTENED everywhere except the two corrupt causes.
    assert reply["warning_card"]["code"] == expected_code(reply), reply
    assert reply["request_id"] and reply["run_id"]
    assert reply["evidence"]["entry_id"] is None
    assert reply["evidence"]["module_status"] == ""
    assert reply["verification_report"]["operation"] == operation


@pytest.fixture
def setup(monkeypatch):
    from g6.abstraction import ConcreteDomain, Library, server
    dom = ConcreteDomain.from_rows(
        [{"x": k / 39, "score": -(k / 39 - .3) ** 2} for k in [(7 * i) % 40 for i in range(40)]],
        objective="score", param_spec={"x": {"kind": "float", "low": 0., "high": 1.}}, name="toy")
    monkeypatch.setattr(server, "_library", Library(k_permutations=4))
    monkeypatch.setattr(server, "_domains", {"toy": dom})
    original = call(monkeypatch, server, "evaluate_abstraction", {
        "spec_json": json.dumps({"kind": "quotient", "radius": .1, "lipschitz": 2}),
        "domain": "toy", "budget": 20})
    assert original["status"] in {"checked", "provisional"}, original
    return server, original, dom


def persistence(monkeypatch, server, folder):
    path = folder / "state.json"
    monkeypatch.setenv(server.DIR_ENV, str(folder))
    monkeypatch.setenv(server.STATE_ENV, str(path))
    monkeypatch.setenv(server.SENSITIVE_ENV, "abstraction")
    server._library.save(str(path), server._domains)
    return path


def test_disk_successor_between_save_and_live_publication_invalidates_reply(monkeypatch, setup, tmp_path):
    """Real server B supersedes A's saved child before A publishes/replies."""
    from g6.abstraction import Library
    server, original, _ = setup
    path = persistence(monkeypatch, server, tmp_path)
    other = other_instance(server)
    save = Library.save
    seen = []

    # LEAD NOTE 2026-12-11 (exfu5 doubles): forward save()'s keywords (named_paths=); nothing else changes.
    def after_save(library, target, domains, **kwargs):
        save(library, target, domains, **kwargs)
        if not seen:
            seen.append(True)
            other._library, other._domains = Library.load(str(path))
            child = other._library.get(original["entry_id"]).superseded_by
            assert child is not None
            winner = nested(monkeypatch, other, "revalidate", {"entry_id": child, "budget": 20})
            assert winner["completion_state"] == "qualified-draft", winner
            seen.append((child, winner["new_entry"]["entry_id"], path.read_bytes()))

    monkeypatch.setattr(Library, "save", after_save)
    reply = call(monkeypatch, server, "tighten_abstraction", {"entry_id": original["entry_id"], "budget": 20})
    child, winner, saved = seen[1]
    restored, _ = Library.load(str(path))
    assert restored.get(child).superseded_by == winner
    assert path.read_bytes() == saved
    # LEAD NOTE 2026-12-09 (expose-fu2 r1, self-heal ruling): the live facade heals to the durable disk successor; the reply stays blocked (stale facade never served as current)
    assert server._library.get(child).superseded_by == winner
    blocked(reply)


@pytest.mark.parametrize("operation", ["revalidate", "refine_abstraction", "evaluate_abstraction", "lift_abstraction", "load_dataset", "record_evaluation", "save_state", "load_state", "tighten_abstraction"])
def test_two_interrupts_while_reporting_real_stale_refusal(monkeypatch, setup, tmp_path, operation):
    """A builder interrupt followed by a serializer interrupt must stay blocked."""
    from g6.abstraction import Library, g6_adapter
    server, original, dom = setup
    if not hasattr(server, "_commit_locked"):
        pytest.skip("baseline has no staged commit/disk CAS refusal to exercise")
    # Lift requires several observations on the abstraction search domain.
    if operation == "lift_abstraction":
        for radius in (.12, .15, .2):
            call(monkeypatch, server, "evaluate_abstraction", {
                "spec_json": json.dumps({"kind": "quotient", "radius": radius, "lipschitz": 2}),
                "domain": "toy", "budget": 20})
    path = persistence(monkeypatch, server, tmp_path)
    other = other_instance(server)
    other._library, other._domains = Library.load(str(path))
    winner = call(monkeypatch, other, "revalidate", {"entry_id": original["entry_id"], "budget": 20})
    assert winner["completion_state"] == "qualified-draft", winner
    saved = path.read_bytes()
    fired = []
    serialize = server._j

    def builder(*args, **kwargs):
        fired.append("builder")
        raise KeyboardInterrupt("first interrupt in full envelope")

    def serializer(value):
        if isinstance(value, dict) and value.get("completion_state") == "blocked-escalated":
            fired.append("serializer")
            raise KeyboardInterrupt("second interrupt serializing fallback")
        return serialize(value)

    monkeypatch.setattr(g6_adapter, "_build_envelope", builder)
    monkeypatch.setattr(server, "_j", serializer)
    arguments = {"entry_id": original["entry_id"], "budget": 20}
    if operation == "evaluate_abstraction":
        arguments = {"spec_json": json.dumps(original["spec"]), "domain": "toy", "budget": 20}
    elif operation == "load_dataset":
        dataset = tmp_path / "data.json"
        dataset.write_text(json.dumps([{**r.config, "score": r.objective} for r in dom.records]))
        arguments = {"path": str(dataset), "objective": "score", "name": "toy"}
    elif operation == "save_state":
        arguments = {"path": str(path)}
    elif operation == "record_evaluation":
        arguments = {"domain": "toy", "config_json": json.dumps({"x": .3}), "objective": 0.}
    elif operation == "load_state":
        # A nested genuine restore wins after the outer restore's read.
        # The outer operation must refuse because its library identity changed.
        load = Library.load
        loading = []
        def load_then_restore(cls, target):
            restored = load(target)
            if not loading:
                loading.append(True)
                result = nested(monkeypatch, server, "load_state", {"path": str(path)})
                assert result.get("loaded") == str(path), result
            return restored
        monkeypatch.setattr(Library, "load", classmethod(load_then_restore))
        arguments = {"path": str(path)}
    elif operation == "lift_abstraction":
        arguments = {"entry_id": original["entry_id"]}
    reply = call(monkeypatch, server, operation, arguments)
    assert fired == ["builder", "serializer"], reply
    assert path.read_bytes() == saved
    blocked(reply, operation)


# LEAD NOTE 2026-12-09 (expose-fu r3, ruling FU2-2 (a)): repair 3 replaced the field-by-field publication loop
# (frame local name == "_counter") with one snapshot swap, so the original hook could no longer be reached.
# The injector is restated to interrupt at the new publication points: immediately after the disk
# compare-and-set returns but before the swap, and immediately before the snapshot swap. The assertions are
# unchanged: `fired` must be True (the hook is reached), and after the interrupt readers see the complete old
# or the complete new snapshot, never a mix (live library == durable library, saved generation == disk).
# Also recorded: test_expose_inert_fu_repair3.py::test_real_process_cas_loss_publishes_nothing passes at RED
# (7e876019). It covers a real second process winning the disk compare-and-set: the loser publishes nothing
# live and refuses blocked-escalated. That finding (one commit point, CAS before live publication) was
# already closed by follow-up repair 2 (3d789941), before this repair.
_PUBLICATION_POINTS = {
    "after_cas_before_swap": "staged.domains = operation.domains",
    "before_swap": "library._publication = staged._publication",
}


@pytest.mark.parametrize("point", sorted(_PUBLICATION_POINTS))
def test_interrupt_during_live_publication_keeps_durable_and_live_state_consistent(monkeypatch, setup, tmp_path, point):
    """One Python-delivered interrupt at a publication point between the disk CAS and the snapshot swap."""
    import linecache
    server, original, _ = setup
    if not hasattr(server, "_commit_locked"):
        pytest.skip("baseline has no staged commit/live-publication loop")
    path = persistence(monkeypatch, server, tmp_path)
    before_generation = server._library._generation
    before_disk = json.loads(path.read_text())["generation"]
    fired = []
    code = server._commit_locked.__code__
    source = _PUBLICATION_POINTS[point]

    def trace(frame, event, arg):
        if (frame.f_code is code and event == "line" and not fired
                and linecache.getline(frame.f_code.co_filename, frame.f_lineno).strip() == source):
            fired.append(frame.f_lineno)
            raise KeyboardInterrupt(f"interrupt at publication point {point}")
        return trace

    previous = sys.gettrace()
    sys.settrace(trace)
    try:
        reply = call(monkeypatch, server, "tighten_abstraction", {"entry_id": original["entry_id"], "budget": 20})
    finally:
        sys.settrace(previous)
    assert fired, reply
    blocked(reply)
    def locks_released():
        for lock in (server._commit_lock, server._library._lock):
            assert lock.acquire(timeout=2)
            lock.release()
    with ThreadPoolExecutor(max_workers=1) as pool:
        pool.submit(locks_released).result(timeout=5)
    # Either no publication or a completed commit is acceptable, never a mixture.
    durable = json.loads(path.read_text())
    live = server._library.to_state(server._domains)
    assert live["library"] == durable["library"], {
        "live_counter": live["library"]["counter"], "disk_counter": durable["library"]["counter"],
        "live_generation": server._library._generation, "disk_generation": durable["generation"],
        "before_generation": before_generation, "before_disk": before_disk}
    key = os.path.normcase(os.path.realpath(path))
    assert server._library._saved_generations[key] == durable["generation"]


def test_same_length_domain_replacement_does_not_reaffirm_cached_evidence(monkeypatch, setup, tmp_path):
    """Name and trace length do not identify an evaluated dataset."""
    server, original, dom = setup
    monkeypatch.setenv(server.DIR_ENV, str(tmp_path))
    monkeypatch.setenv(server.SENSITIVE_ENV, "abstraction")
    rows = [{**r.config, "score": r.objective} for r in dom.records]
    rows[-1] = {"x": .05, "score": 100.}
    dataset = tmp_path / "replacement.json"
    dataset.write_text(json.dumps(rows))
    loaded = call(monkeypatch, server, "load_dataset", {"path": str(dataset), "objective": "score", "name": "toy"})
    assert loaded["loaded"] == "toy", loaded
    evaluated = call(monkeypatch, server, "evaluate_abstraction", {
        "spec_json": json.dumps(original["spec"]), "domain": "toy", "budget": 20})
    # A forced real MCP evaluation establishes what the current trace supports.
    current = call(monkeypatch, server, "revalidate", {"entry_id": original["entry_id"], "budget": 20})
    assert current["new_entry"]["status"] == "rejected", current
    assert evaluated["completion_state"] == "blocked-escalated", evaluated

