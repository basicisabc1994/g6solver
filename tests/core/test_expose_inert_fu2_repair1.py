# SPDX-License-Identifier: Apache-2.0
"""FU2 repair 1: durable publication, coherent replies and evaluator identity."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import replace
import json
import linecache
import os
import subprocess
import sys
import threading

import pytest

from tests.core.test_expose_inert_fu_repair2 import blocked, call, setup as _setup, state


@pytest.fixture
def setup(monkeypatch):
    return _setup.__wrapped__(monkeypatch)


@pytest.mark.parametrize("point", [
    "missing-entry", "missing-domain", "snapshot", "instantiate", "search", "search-dump",
    "from-spec", "evaluate", "entry-dump", "commit", "autosave", "verdict", "envelope",
    "serialize", "zero-budget",
])
def test_tighten_exception_points_use_one_mcp_refusal(monkeypatch, setup, point):
    """Bypassing a facade exception must never turn a failed attempt into evidence."""
    server, original, _ = setup
    arguments = {"entry_id": original["entry_id"], "budget": 20}
    fired = []

    def fail(*args, **kwargs):
        fired.append(point)
        raise RuntimeError("injected tightening failure")

    if point == "missing-entry":
        arguments["entry_id"] = "missing"
    elif point == "missing-domain":
        monkeypatch.setattr(server, "_domains", {})
    elif point == "zero-budget":
        arguments["budget"] = 0
    elif point in {"snapshot", "instantiate", "evaluate"}:
        monkeypatch.setattr(server._library, "fork" if point == "snapshot" else point, fail)
    elif point in {"search", "from-spec", "commit", "autosave"}:
        monkeypatch.setattr(server, {"search": "tighten_until", "from-spec": "from_spec",
                                    "commit": "_commit", "autosave": "_autosave"}[point], fail)
    elif point == "entry-dump":
        from g6.abstraction.library import LibraryEntry
        monkeypatch.setattr(LibraryEntry, "to_dict", fail)
    elif point == "search-dump":
        search = server.tighten_until

        def bad_dump(*args, **kwargs):
            result = search(*args, **kwargs)
            monkeypatch.setattr(type(result), "to_dict", fail)
            return result

        monkeypatch.setattr(server, "tighten_until", bad_dump)
    else:
        name = {"verdict": "_verdict", "envelope": "attach_abstraction_envelope", "serialize": "_j"}[point]
        ordinary = getattr(server, name)

        def fail_once(*args, **kwargs):
            if not fired:
                fail()
            return ordinary(*args, **kwargs)

        monkeypatch.setattr(server, name, fail_once)

    reply = call(monkeypatch, server, "tighten_abstraction", arguments)
    blocked(reply, "tighten_abstraction")
    if point not in {"missing-entry", "missing-domain", "zero-budget"}:
        assert fired, f"{point} boundary was bypassed"
    assert reply["new_entry"] is None
    assert reply["verification_report"]["module_status"] == ""


def test_tighten_facade_instantiates_only_its_captured_snapshot(monkeypatch, setup):
    server, original, _ = setup
    library = server._library
    instantiate = library.instantiate
    observed = []

    def advance_live(entry_id, **kwargs):
        replacement = library.fork()
        replacement.entries[entry_id].spec["radius"] = .9
        replacement.invalid_specs.append(entry_id)
        library._publication = replacement._publication
        return instantiate(entry_id, **kwargs)

    def stop_search(abstraction, *args, **kwargs):
        observed.append(abstraction.spec())
        raise RuntimeError("stop after observing the captured spec")

    monkeypatch.setattr(library, "instantiate", advance_live)
    monkeypatch.setattr(server, "tighten_until", stop_search)
    reply = call(monkeypatch, server, "tighten_abstraction", {"entry_id": original["entry_id"], "budget": 20})
    blocked(reply, "tighten_abstraction")
    assert original["entry_id"] in library.invalid_specs
    assert observed == [original["spec"]]


@pytest.mark.parametrize("point", ["after_cas_before_swap", "before_swap"])
def test_interrupt_finishes_durable_publication(monkeypatch, setup, tmp_path, point):
    server, original, _ = setup
    path = state(monkeypatch, server, tmp_path)
    source = {"after_cas_before_swap": "operation.path = path",
              "before_swap": "library._publication = staged._publication"}[point]
    fired = []

    def trace(frame, event, arg):
        if (frame.f_code is server._commit_locked.__code__ and event == "line" and not fired
                and linecache.getline(frame.f_code.co_filename, frame.f_lineno).strip() == source
                and json.loads(path.read_text())["generation"] == 2):
            fired.append(True)
            raise KeyboardInterrupt(point)
        return trace

    previous = sys.gettrace()
    sys.settrace(trace)
    try:
        reply = call(monkeypatch, server, "tighten_abstraction", {"entry_id": original["entry_id"], "budget": 20})
    finally:
        sys.settrace(previous)
    assert fired
    blocked(reply, "tighten_abstraction")
    durable = json.loads(path.read_text())
    assert server._library.to_state(server._domains)["library"] == durable["library"]
    key = os.path.normcase(os.path.realpath(path))
    assert server._library._saved_generations[key] == durable["generation"] == 2
    assert server._library._generation == 2
    reply = call(monkeypatch, server, "leaderboard", {"include_superseded": True})
    assert len(reply["leaderboard"]) == 2


@pytest.mark.parametrize("operation", ["leaderboard", "record_evaluation"])
def test_stale_live_snapshot_reloads_real_process_commit(monkeypatch, setup, tmp_path, operation):
    server, original, _ = setup
    path = state(monkeypatch, server, tmp_path)
    worker = '''
import sys
from g6.abstraction import Library
from g6.abstraction.abstractions import from_spec
lib, domains = Library.load(sys.argv[1])
entry = next(iter(lib.entries.values()))
lib.evaluate(from_spec(entry.spec), domains[entry.domain_name], budget=20,
             force=True, supersedes=entry.entry_id, expected_successor=None)
lib.save(sys.argv[1], domains)
'''
    process = subprocess.run([sys.executable, "-c", worker, str(path)], capture_output=True, text=True, timeout=20)
    assert process.returncode == 0, process.stdout + process.stderr
    assert server._library.get(original["entry_id"]).superseded_by is None
    arguments = ({"include_superseded": True} if operation == "leaderboard" else
                 {"domain": "toy", "config_json": '{"x": 0.3}', "objective": 0.})
    reply = call(monkeypatch, server, operation, arguments)
    assert server._library.get(original["entry_id"]).superseded_by is not None, reply
    key = os.path.normcase(os.path.realpath(path))
    assert server._library._saved_generations[key] >= 2
    if operation == "leaderboard":
        assert len(reply["leaderboard"]) == 2
    else:
        blocked(reply, operation)
        reply = call(monkeypatch, server, operation, arguments)
        assert reply["n_records"] == 41
        assert json.loads(path.read_text())["generation"] == 3


@pytest.mark.parametrize("point", ["builder", "serializer"])
def test_successor_during_reply_blocks_old_evidence(monkeypatch, setup, point):
    server, original, _ = setup
    name = "attach_abstraction_envelope" if point == "builder" else "_j"
    dependency = getattr(server, name)
    fired = []

    def instrument(*args, **kwargs):
        if not fired:
            outer = next(e for e in server._library.entries.values() if e.parent == original["entry_id"])
            fired.append(outer.entry_id)
            handler = getattr(server.revalidate, "fn", server.revalidate)
            inner = json.loads(handler(entry_id=outer.entry_id, budget=20))
            assert inner["completion_state"] == "qualified-draft"
            fired.append(inner["new_entry"]["entry_id"])
        return dependency(*args, **kwargs)

    monkeypatch.setattr(server, name, instrument)
    reply = call(monkeypatch, server, "revalidate", {"entry_id": original["entry_id"], "budget": 20})
    assert len(fired) == 2
    blocked(reply, "revalidate")
    assert reply.get("superseded") is True
    assert reply.get("generation_used") is not None


def test_leaderboard_barrier_never_mixes_publications(monkeypatch, setup):
    server, original, _ = setup
    args = {"domain": "toy", "include_superseded": True}
    before = call(monkeypatch, server, "leaderboard", args)
    read = server._library.leaderboard
    ready, resume = threading.Event(), threading.Event()

    def instrument(*args, **kwargs):
        rows = read(*args, **kwargs)
        ready.set()
        assert resume.wait(15)
        return rows

    with monkeypatch.context() as patch:
        patch.setattr(server._library, "leaderboard", instrument)
        with ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(call, monkeypatch, server, "leaderboard", args)
            try:
                assert ready.wait(15)
                winner = call(monkeypatch, server, "revalidate", {"entry_id": original["entry_id"], "budget": 20})
                assert winner["completion_state"] == "qualified-draft"
            finally:
                resume.set()
            observed = pending.result(timeout=15)
    after = call(monkeypatch, server, "leaderboard", args)
    assert before != after
    assert observed in (before, after)


def test_interrupt_selecting_fallback_is_guarded(monkeypatch, setup):
    server, _, _ = setup
    fired = []

    def trace(frame, event, arg):
        if (frame.f_code is server._guarded_reply.__code__ and event == "line"
                and linecache.getline(frame.f_code.co_filename, frame.f_lineno).strip()
                == "return _MINIMAL_BLOCKED_JSON[operation]"):
            fired.append("fallback")
            raise KeyboardInterrupt("fallback selection")
        return trace

    def serializer(value):
        fired.append("serializer")
        sys.settrace(trace)
        frame = sys._getframe().f_back
        while frame:
            frame.f_trace = trace
            frame = frame.f_back
        raise KeyboardInterrupt("serialization")

    monkeypatch.setattr(server, "_j", serializer)
    previous = sys.gettrace()
    try:
        reply = call(monkeypatch, server, "revalidate", {"entry_id": "missing"})
    finally:
        sys.settrace(previous)
    assert fired == ["serializer", "fallback"]
    assert reply == server._MINIMAL_BLOCKED["revalidate"]


@pytest.mark.parametrize("changed", ["spec", "domain", "trace", "budget", "mu", "kappa", "k_permutations"])
def test_all_evaluator_inputs_change_cache_identity(setup, changed):
    from g6.abstraction import Library
    from g6.abstraction.abstractions import from_spec
    server, original, _ = setup
    domain = deepcopy(server._library.domains["toy"])
    spec = deepcopy(original["spec"])
    options = {"budget": 20, "mu": .5, "kappa": .5, "k_permutations": 4}
    def evaluate_key():
        settings = {k: v for k, v in options.items() if k != "budget"}
        return Library(**settings).evaluate(from_spec(spec), domain, budget=options["budget"]).evidence_key

    key = evaluate_key()
    if changed == "spec":
        spec["radius"] = .2
    elif changed == "domain":
        domain.params["x"] = replace(domain.params["x"], high=2.)
    elif changed == "trace":
        domain.records[-1].objective += 1.
    else:
        options[changed] = {"budget": 1, "mu": .25, "kappa": .25, "k_permutations": 8}[changed]
    assert evaluate_key() != key


def test_budget_one_never_reuses_budget_twenty(monkeypatch, setup):
    server, original, _ = setup
    reply = call(monkeypatch, server, "evaluate_abstraction", {
        "spec_json": json.dumps(original["spec"]), "domain": "toy", "budget": 1})
    assert reply["replay"]["budget"] == 1
    assert reply["status"] == "provisional"
    assert reply["robust"]["mean_benefit"] == 0.
