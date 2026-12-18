# SPDX-License-Identifier: Apache-2.0
"""Last FU repair: durable freshness, atomic snapshots and guarded refusals."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import importlib.util
import json
import os
import subprocess
import sys
import threading
import time

import pytest

from tests.core.test_expose_inert_fu_repair2 import call, blocked, setup as _setup, state


@pytest.fixture
def setup(monkeypatch):
    return _setup.__wrapped__(monkeypatch)


OPERATIONS = ("revalidate", "refine_abstraction", "evaluate_abstraction", "lift_abstraction",
              "load_dataset", "record_evaluation", "save_state", "load_state")


def other_server(server):
    spec = importlib.util.spec_from_file_location("g6.abstraction.repair3_other", server.__file__)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_disk_successor_after_save_blocks_reply(monkeypatch, setup, tmp_path):
    from g6.abstraction import Library

    server, original, _ = setup
    path = state(monkeypatch, server, tmp_path)
    other = other_server(server)
    save = Library.save
    ready, resume = threading.Event(), threading.Event()
    first = True

    # LEAD NOTE 2026-12-11 (exfu5 doubles): forward save()'s keywords (named_paths=); nothing else changes.
    def saved(*args, **kwargs):
        nonlocal first
        save(*args, **kwargs)
        if first:
            first = False
            ready.set()
            assert resume.wait(15)

    monkeypatch.setattr(Library, "save", saved)
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(call, monkeypatch, server, "tighten_abstraction",
                              {"entry_id": original["entry_id"], "budget": 20})
        try:
            assert ready.wait(15)
            other._library, other._domains = Library.load(str(path))
            child = other._library.get(original["entry_id"]).superseded_by
            winner = call(monkeypatch, other, "revalidate", {"entry_id": child, "budget": 20})
            assert winner["completion_state"] == "qualified-draft", winner
            durable = path.read_bytes()
        finally:
            resume.set()
        reply = pending.result(timeout=15)
    assert path.read_bytes() == durable
    blocked(reply, "tighten_abstraction")


def test_real_process_cas_loss_publishes_nothing(monkeypatch, setup, tmp_path):
    """A separate real writer wins while MCP is paused before its actual save."""
    server, original, _ = setup
    path = state(monkeypatch, server, tmp_path)
    before = deepcopy(server._library.to_state(server._domains))
    revision = (server._library._generation, deepcopy(server._library._saved_generations))
    ready, resume = tmp_path / "ready", tmp_path / "resume"
    worker = '''
import sys, time
from pathlib import Path
from g6.abstraction import Library
from g6.abstraction.abstractions import from_spec
path, ready, resume = map(Path, sys.argv[1:])
lib, domains = Library.load(str(path))
ready.write_text("ready")
deadline = time.monotonic() + 15
while not resume.exists():
    if time.monotonic() > deadline:
        raise RuntimeError("parent did not release barrier")
    time.sleep(.02)
parent = next(iter(lib.entries.values()))
lib.evaluate(from_spec(parent.spec), domains[parent.domain_name], budget=20,
             force=True, supersedes=parent.entry_id, expected_successor=parent.superseded_by)
lib.save(str(path), domains)
'''
    process = subprocess.Popen([sys.executable, "-c", worker, str(path), str(ready), str(resume)],
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        deadline = time.monotonic() + 15
        while not ready.exists() and time.monotonic() < deadline:
            assert process.poll() is None, process.communicate(timeout=2)
            time.sleep(.02)
        assert ready.exists()
        save = type(server._library).save
        losing = []

        # LEAD NOTE 2026-12-11 (exfu5 doubles): forward save()'s keywords (named_paths=); nothing else changes.
        def lose(*args, **kwargs):
            # The tighten candidate's own new entries: the write that must lose.
            known = {e["entry_id"] for e in before["library"]["entries"]}
            losing.extend(e.to_dict() for e in args[0].entries.values() if e.entry_id not in known)
            resume.write_text("go")
            output, _ = process.communicate(timeout=15)
            assert process.returncode == 0, output
            return save(*args, **kwargs)

        monkeypatch.setattr(type(server._library), "save", lose)
        reply = call(monkeypatch, server, "tighten_abstraction", {"entry_id": original["entry_id"]})
        blocked(reply, "tighten_abstraction")
        # LEAD NOTE 2026-12-09 (expose-fu2 repair 3, item A): another process saved a
        # NEWER generation, so the server re-reading to it is correct (disk is the single
        # authority). Instead of "live unchanged", assert live equals a fresh load of the
        # file, the live generation strictly increased, and the losing tighten write was
        # not published: its new entries are absent from disk and from live.
        from g6.abstraction import Library
        disk_library, disk_domains = Library.load(str(path))
        assert server._library.to_state(server._domains) == disk_library.to_state(disk_domains)
        assert server._library._generation > revision[0]
        assert losing, "the tighten write never reached save"
        disk_entries = [e.to_dict() for e in disk_library.entries.values()]
        live_entries = [e.to_dict() for e in server._library.entries.values()]
        for entry in losing:
            assert entry not in disk_entries, entry
            assert entry not in live_entries, entry
            assert reply.get("new_entry") != entry, reply
    finally:
        resume.write_text("go")
        process.communicate(timeout=15)


@pytest.mark.parametrize("offset", range(45))
def test_interrupt_each_commit_line_is_a_whole_snapshot(monkeypatch, setup, tmp_path, offset):
    """Fault at each executed commit line, including either side of publication."""
    server, original, _ = setup
    path = state(monkeypatch, server, tmp_path)
    before = deepcopy(server._library.to_state(server._domains))
    old_revision = (server._library._generation, deepcopy(server._library._saved_generations))
    count = 0
    fired = []

    def trace(frame, event, arg):
        nonlocal count
        if frame.f_code is server._commit_locked.__code__ and event == "line":
            if count == offset:
                fired.append(frame.f_lineno)
                raise KeyboardInterrupt("publication line interrupted")
            count += 1
        return trace

    previous = sys.gettrace()
    sys.settrace(trace)
    try:
        reply = call(monkeypatch, server, "tighten_abstraction", {"entry_id": original["entry_id"]})
    finally:
        sys.settrace(previous)
    live = server._library.to_state(server._domains)
    durable = json.loads(path.read_text())
    if fired:
        blocked(reply, "tighten_abstraction")
    if live == before:
        assert (server._library._generation, server._library._saved_generations) == old_revision
    else:
        assert live["library"] == durable["library"], {"offset": offset, "line": fired}
        assert live["domains"] == durable["domains"]
        key = os.path.normcase(os.path.realpath(path))
        assert server._library._saved_generations[key] == durable["generation"]
        assert server._library._generation > old_revision[0]


def test_same_length_replacement_misses_evidence_cache(monkeypatch, setup, tmp_path):
    server, original, dom = setup
    rows = [{**r.config, "score": r.objective} for r in dom.records]
    rows[-1] = {"x": .05, "score": 100.}
    path = tmp_path / "replacement.json"
    path.write_text(json.dumps(rows))
    monkeypatch.setenv(server.DIR_ENV, str(tmp_path))
    monkeypatch.setenv(server.SENSITIVE_ENV, "abstraction")
    loaded = call(monkeypatch, server, "load_dataset", {"path": str(path), "objective": "score", "name": "toy"})
    assert loaded["loaded"] == "toy", loaded
    result = call(monkeypatch, server, "evaluate_abstraction", {
        "spec_json": json.dumps(original["spec"]), "domain": "toy", "budget": 20})
    assert result["entry_id"] != original["entry_id"]
    assert result["status"] == "rejected", result
    assert result["completion_state"] == "blocked-escalated", result


def test_trace_publication_retains_the_whole_old_snapshot(monkeypatch, setup, tmp_path):
    """A retained Python handle follows appends; the old snapshot stays old."""
    server, _, _ = setup
    state(monkeypatch, server, tmp_path)
    before = server._library._publication
    retained = server._domains["toy"]
    saved = deepcopy(before._saved_generations)
    result = call(monkeypatch, server, "record_evaluation", {
        "domain": "toy", "config_json": '{"x": 0.3}', "objective": 0.})
    assert result["n_records"] == 41, result
    after = server._library._publication
    assert after is not before
    assert len(before.domains["toy"].records) == 40
    assert len(after.domains["toy"].records) == len(retained.records) == 41
    assert before._saved_generations == saved
    assert after._saved_generations != saved


@pytest.mark.parametrize("operation", OPERATIONS)
@pytest.mark.parametrize("fault,point", [(KeyboardInterrupt, "serializer"), (SystemExit, "serializer"),
                                       (GeneratorExit, "serializer"), (SystemExit, "builder"),
                                       (GeneratorExit, "builder")])
def test_stale_refusal_builder_and_serialization_aborts(monkeypatch, setup, tmp_path, operation, fault, point):
    from g6.abstraction import Library, g6_adapter

    server, original, dom = setup
    if operation == "lift_abstraction":
        for radius in (.12, .15, .2):
            call(monkeypatch, server, "evaluate_abstraction", {
                "spec_json": json.dumps({"kind": "quotient", "radius": radius, "lipschitz": 2}), "domain": "toy"})
    path = state(monkeypatch, server, tmp_path)
    other = other_server(server)
    other._library, other._domains = Library.load(str(path))
    winner = call(monkeypatch, other, "revalidate", {"entry_id": original["entry_id"]})
    assert winner["completion_state"] == "qualified-draft", winner
    saved = path.read_bytes()
    fired = []
    serialize = server._j
    injected = fault("second refusal interruption")

    def builder(*args, **kwargs):
        fired.append("builder")
        if point == "builder":
            raise injected
        raise KeyboardInterrupt("first builder interruption")

    def serializer(value):
        if isinstance(value, dict) and value.get("completion_state") == "blocked-escalated":
            fired.append("serializer")
            raise injected
        return serialize(value)

    monkeypatch.setattr(g6_adapter, "_build_envelope", builder)
    monkeypatch.setattr(server, "_j", serializer)
    arguments = {"entry_id": original["entry_id"]}
    if operation == "evaluate_abstraction":
        arguments = {"spec_json": json.dumps(original["spec"]), "domain": "toy"}
    elif operation == "record_evaluation":
        arguments = {"domain": "toy", "config_json": '{"x": 0.3}', "objective": 0.}
    elif operation == "load_dataset":
        dataset = tmp_path / "rows.json"
        dataset.write_text(json.dumps([{**r.config, "score": r.objective} for r in dom.records]))
        arguments = {"path": str(dataset), "objective": "score", "name": "toy"}
    elif operation == "save_state":
        arguments = {"path": str(path)}
    elif operation == "load_state":
        load = Library.load
        loading = []

        def restore(cls, target):
            result = load(target)
            if not loading:
                loading.append(True)
                with ThreadPoolExecutor(max_workers=1) as pool:
                    nested = pool.submit(call, monkeypatch, server, "load_state", {"path": str(path)}).result(15)
                assert nested["loaded"] == str(path), nested
            return result

        monkeypatch.setattr(Library, "load", classmethod(restore))
        arguments = {"path": str(path)}
    reply = call(monkeypatch, server, operation, arguments)
    assert fired == (["builder"] if point == "builder" else ["builder", "serializer"]), reply
    assert path.read_bytes() == saved
    if fault is KeyboardInterrupt:
        assert reply == server._MINIMAL_BLOCKED[operation]
        blocked(reply, operation)
    else:
        assert reply is injected
