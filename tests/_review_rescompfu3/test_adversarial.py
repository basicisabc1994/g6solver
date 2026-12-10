"""Review 3 probes: production imports always come from a named git snapshot."""
from __future__ import annotations

import ast
import asyncio
import inspect
import json
import os
from pathlib import Path
import sys
import threading
from urllib.parse import quote, unquote

import pytest


@pytest.fixture(autouse=True)
def safety(monkeypatch, tmp_path):
    import g6
    assert Path(g6.__file__).resolve().is_relative_to(Path.cwd() / "src"), g6.__file__
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex-home"))


@pytest.fixture
def listed(monkeypatch):
    from g6.core import registry
    from g6.mcp import catalogue
    monkeypatch.setattr(registry, "_NOT_COMPONENTS", registry._NOT_COMPONENTS - {"research"})
    monkeypatch.setattr(registry, "_REGISTRY", None)
    shipped = catalogue.shipped
    monkeypatch.setattr(catalogue, "shipped", lambda: {**shipped(), "research": "g6.research"})
    return Path(os.environ["G6_HOME"])


def invoke(door, op, params):
    params = {**params, "request_id": "fu3-request", "run_id": "fu3-run"}
    if door == "mcp":
        from g6.mcp import invoke_reply
        return invoke_reply("research", op, json.dumps(params))
    import g6
    return g6.invoke("research", op, params)


def view(door, detail):
    certificate = {"artifact_sha": "a" * 64, "mission_sha": "b" * 64, "standard_sha": "c" * 64,
                   "checks": [], "gaps": [], "receipts": [], "predicates": [],
                   "state": "qualified-draft", "unresolved": [["detail", detail]]}
    return invoke(door, "echa_certificate_view", {"certificate": certificate, "artifact_sha256": "a" * 64})


def storage_refusal(reply):
    assert not reply["ok"], reply
    for part in (reply, reply["result"]):
        assert part["warning_card"]["code"] == "G6_E_RESEARCH_INPUT_INVALID", reply
        assert part["warning_card"]["message"].startswith("research scratch storage refused:"), reply
        assert part["completion_state"] == "blocked-escalated", reply
        assert part["run_id"] == "fu3-run" and part["evidence"], reply
    assert "fu3-private" not in json.dumps(reply)


ABORTS = [KeyboardInterrupt, SystemExit, GeneratorExit, asyncio.CancelledError]


# LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): retired (a): marker/retry completion replaced by dead-owner crash recovery.
@pytest.mark.skip(reason="Retired by the crash-consistency ruling; see tests/research/RETIRED_fu3_repair2.md")
@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("abort_type", ABORTS)
@pytest.mark.parametrize("boundary", ["before-exit", "after-exit"])
def test_close_helper_cancellation_boundaries(listed, monkeypatch, door, abort_type, boundary):
    """Interrupt the helper itself, rather than just its caller's next line."""
    from g6.research import component
    real_fdopen = os.fdopen
    ledger_code = component._ledger_file.__wrapped__.__code__
    source, start = inspect.getsourcelines(component._ledger_file.__wrapped__)
    helper = next((code for code in ledger_code.co_consts
                   if inspect.iscode(code) and code.co_name == "close_stream"), None)
    # LEAD NOTE 2026-12-09 (rescomp-fu2 repair 1, item 1): the once-only exit moved from the nested close_stream
    # helper into the owning object _OwnedStream (idempotent exit under a lock). The after-exit probe now fires at
    # that seam's bookkeeping line, right after the underlying exit, as "stream_exited = True" did in the helper;
    # revisions without the seam keep the original probe. Behaviour asserts were added below (lock released).
    seam = getattr(component, "_OwnedStream", None)
    # LEAD NOTE 2026-12-09 (rescomp-fu2 repair 3, stale expectation): repair 2 moved the after-exit bookkeeping
    # out of _OwnedStream.__exit__ into _StreamExit.__exit__, now spelled 'self._owner._state = "closed"', so the
    # search below stopped with StopIteration before any fault was injected. The after-exit probe now fires on that
    # line (after the underlying exit returned, before completion is recorded); the behaviour asserts are unchanged
    # and the probe firing is asserted. Revisions without _StreamExit keep the earlier seam.
    action = getattr(component, "_StreamExit", None)
    if boundary == "after-exit" and action is not None:
        source, start = inspect.getsourcelines(action.__exit__)
        target = start + next(i for i, line in enumerate(source) if 'self._owner._state = "closed"' in line)
        target_code = action.__exit__.__code__
    elif boundary == "after-exit" and seam is not None:
        source, start = inspect.getsourcelines(seam.__exit__)
        target = start + next(i for i, line in enumerate(source) if 'self._state = "closed"' in line)
        target_code = seam.__exit__.__code__
    elif helper is not None:
        needle = "owned_stream.__exit__" if boundary == "before-exit" else "stream_exited = True"
        target = start + next(i for i, line in enumerate(source) if needle in line)
        target_code = helper
    else:
        needle = "stream.__exit__(None" if boundary == "before-exit" else "stream_closed = True"
        target = start + next(i for i, line in enumerate(source) if needle in line)
        target_code = ledger_code
    streams, exits, fired, owners = [], [], [], []
    abort = abort_type("cancel at close bookkeeping boundary")

    class Stream:
        def __init__(self, stream):
            self.stream = stream

        def __enter__(self):
            self.stream.__enter__()
            return self

        def write(self, value):
            return self.stream.write(value)

        def __exit__(self, *args):
            exits.append(args)
            return self.stream.__exit__(*args)

    def fdopen(fd, *args, **kwargs):
        stream = Stream(real_fdopen(fd, *args, **kwargs))
        streams.append(stream)
        return stream

    def trace(frame, event, arg):
        if frame.f_code is target_code and event == "line" and frame.f_lineno == target and not fired:
            fired.append(frame.f_lineno)
            if "self" in frame.f_locals:
                # LEAD NOTE 2026-12-09 (rescomp-fu2 repair 3, stale expectation): at the _StreamExit seam the
                # frame's self is the exit action; the lock belongs to its _OwnedStream owner.
                owners.append(getattr(frame.f_locals["self"], "_owner", frame.f_locals["self"]))
            raise abort
        return trace

    escaped = None
    previous = sys.gettrace()
    with monkeypatch.context() as fault:
        fault.setattr(component.os, "fdopen", fdopen)
        try:
            sys.settrace(trace)
            invoke(door, "echa_verify_ledger", {"ledger_jsonl": "bad"})
        except BaseException as exc:
            escaped = exc
        finally:
            sys.settrace(previous)
    closed = [item.stream.closed for item in streams]
    leftovers = list((listed / "research" / "scratch").glob("*.jsonl"))
    # Release injected leaks before any assertion, including on Windows where
    # unlinking an open file may be refused. Nothing escapes this test's home.
    for item in streams:
        item.stream.close()
    for path in leftovers:
        path.unlink(missing_ok=True)
    print("CLOSE_BOUNDARY", {"boundary": boundary, "exits": len(exits), "closed": closed,
                              "leftovers": len(leftovers), "original_preserved": escaped is abort})
    assert fired, "probe did not fire at the close seam"
    assert escaped is abort, (fired, escaped)
    assert streams, "probe never acquired an owning stream"
    assert all(closed), f"owning stream left open: exits={len(exits)}, closed={closed}"
    assert len(exits) == 1, f"stream exit count={len(exits)}; expected exactly one"
    assert not leftovers, "scratch survived cancellation despite no injected unlink refusal"
    if boundary == "after-exit":
        # LEAD NOTE 2026-12-09 (rescomp-fu2 repair 1, item 1): behaviour at the new seam, beside the probe: the
        # original abort type propagates, the stream was exited and closed once (above), no scratch is left (above),
        # and the owner's lock is free again (checked from another thread, since the lock is reentrant).
        assert type(escaped) is abort_type, escaped
        assert owners, "the cancel did not fire inside the owned stream's exit"
        got = []

        def attempt():
            got.append(owners[0]._lock.acquire(blocking=False))
            if got[0]:
                owners[0]._lock.release()

        worker = threading.Thread(target=attempt)
        worker.start()
        worker.join(5)
        assert got == [True], "owned stream's exit lock was left held after the cancel"


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("boundary", ["enter", "write", "close", "reader"])
@pytest.mark.parametrize("cleanup", ["none", "exit-oserror", "unlink-oserror"])
def test_original_exception_survives_cleanup(listed, monkeypatch, door, boundary, cleanup):
    """An ordinary unexpected defect is not replaced by a cleanup exception."""
    from g6.research import component
    from g6.research.echa import Ledger
    original = RuntimeError("original research failure")
    real_fdopen, real_unlink = os.fdopen, Path.unlink
    streams, exits, reached = [], [], []

    def fail_original():
        reached.append(boundary)
        raise original

    class Stream:
        def __init__(self, stream):
            self.stream = stream

        def __enter__(self):
            if boundary == "enter":
                fail_original()
            self.stream.__enter__()
            return self

        def write(self, value):
            if boundary == "write":
                fail_original()
            return self.stream.write(value)

        def __exit__(self, *args):
            exits.append(args)
            self.stream.__exit__(*args)
            if boundary == "close" and len(exits) == 1:
                fail_original()
            if cleanup == "exit-oserror":
                raise OSError("independent close failure")

    def fdopen(fd, *args, **kwargs):
        stream = Stream(real_fdopen(fd, *args, **kwargs))
        streams.append(stream)
        return stream

    def audit(*args, **kwargs):
        fail_original()

    def unlink(path, *args, **kwargs):
        if cleanup == "unlink-oserror" and path.parent == listed / "research" / "scratch":
            raise OSError("independent unlink failure")
        return real_unlink(path, *args, **kwargs)

    escaped = reply = None
    with monkeypatch.context() as fault:
        fault.setattr(component.os, "fdopen", fdopen)
        fault.setattr(Path, "unlink", unlink)
        fault.setattr(Ledger, "audit", audit)
        # A record with an object body passes the component's pre-reader screen.
        try:
            reply = invoke(door, "echa_verify_ledger", {"ledger_jsonl": '{"kind":"probe","body":{}}\n'})
        except BaseException as exc:
            escaped = exc
    for item in streams:
        item.stream.close()
    for path in (listed / "research" / "scratch").glob("*.jsonl"):
        real_unlink(path)
    if boundary == "reader" and cleanup == "exit-oserror":
        pytest.skip("close fails before the injected reader defect is reached")
    assert reached == [boundary], "the original defect was never reached"
    if door == "python":
        assert escaped is original, f"original replaced: escaped={escaped!r}; reply={reply!r}"
    else:
        assert reply["warning_card"]["code"] == "G6_E_INVOKE_FAILED", reply


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("raw", [r"\\server\share\fu3-private\secret", r"\\?\C:\fu3-private\secret",
                                r"\\.\pipe\fu3-private", r"\??\C:\fu3-private\secret",
                                r"C:\FU3PRI~1\SECRET~1", "../fu3-private/secret", "C:fu3-private"])
@pytest.mark.parametrize("rounds", [0, 1, 2, 6, 7, 8, 9])
@pytest.mark.parametrize("route", ["key", "value", "json-json"])
def test_mixed_depth_path_is_withheld_whole(listed, door, raw, rounds, route):
    encoded = raw
    for _ in range(rounds):
        encoded = quote(encoded, safe="")
    # Mix a benign literal percent escape with a differently encoded path.
    field = "observed%2541 " + encoded
    detail = {field: "evidence"} if route == "key" else field
    if route == "json-json":
        detail = json.dumps(json.dumps({"observed": field}))
    reply = view(door, detail)
    assert reply["ok"], reply
    actual = reply["result"]["view"]["unresolved"][0][1]
    assert "observed" not in json.dumps(actual), "path-bearing field was not withheld whole"
    decoded = json.dumps(reply).casefold()
    for _ in range(20):
        decoded = unquote(decoded)
    assert "fu3-private" not in decoded and "fu3pri~1" not in decoded


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("rounds", [0, 1, 6, 7])
def test_nonpath_at_decoding_cap_is_unchanged(listed, door, rounds):
    detail = "A"
    for _ in range(rounds):
        detail = "%41" if detail == "A" else quote(detail, safe="")
    reply = view(door, detail)
    assert reply["ok"], reply
    assert reply["result"]["view"]["unresolved"][0][1] == detail


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("detail", [
    {"C": "%3A%5Cfu3-private%5Csecret"},
    {"%255C%255C": "server%255Cshare%255Cfu3-private"},
    {"root%3D%43%253A": "fu3-private%252Fsecret"},
])
def test_path_pieces_across_keys_and_values_are_private(listed, door, detail):
    reply = view(door, detail)
    assert reply["ok"], reply
    text = json.dumps(reply)
    for _ in range(20):
        text = unquote(text)
    assert "fu3-private" not in text


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("op", ["echa_verify_ledger", "echa_evaluate_claims", "echa_certificate_view"])
def test_all_ledger_ops_use_one_checked_home(listed, monkeypatch, door, op):
    from g6.core import llm, storage
    from g6.research import component
    reads, roots, allocations = [], [], []
    # LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): per-run directory allocation seam replaces mkstemp.
    real_contained, real_mkdir = storage.contained, Path.mkdir

    def home():
        reads.append(True)
        return listed

    def contained(root, *args, **kwargs):
        roots.append(root)
        return real_contained(root, *args, **kwargs)

    # LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): record the folder a run directory is allocated in, as mkstemp's dir.
    def allocate(path, *args, **kwargs):
        if component._RUN_OWNER.fullmatch(path.name):
            allocations.append(Path(path.parent))
        return real_mkdir(path, *args, **kwargs)

    monkeypatch.setattr(llm, "provider_from_env", lambda: llm.NoModel())
    monkeypatch.setattr(storage, "g6_home", home)
    monkeypatch.setattr(storage, "contained", contained)
    monkeypatch.setattr(Path, "mkdir", allocate)  # LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): new seam.
    reply = invoke(door, op, {"ledger_jsonl": '{"kind":"probe","body":{}}\n',
                              "certificate": {}, "artifact_sha256": "a" * 64})
    assert reads == [True], f"home lookup count={len(reads)}"
    assert len(roots) == 1 and roots[0] is listed
    assert allocations == [listed / "research" / "scratch"]
    assert str(listed) not in json.dumps(reply)
    assert not list(listed.rglob("*.jsonl"))


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("op", ["ops", "help", "echa_example", "mission_validate", "mission_replay", "echa_certificate_view"])
def test_nonledger_ops_need_no_research_home(listed, monkeypatch, door, op):
    from g6.core import llm, storage
    calls = []

    def no_home():
        calls.append(True)
        raise AssertionError("unexpected research home lookup")

    monkeypatch.setattr(llm, "provider_from_env", lambda: llm.NoModel())
    monkeypatch.setattr(storage, "g6_home", no_home)
    if op == "echa_certificate_view":
        reply = view(door, "path-free evidence%2541")
    else:
        reply = invoke(door, op, {"fixture": "engineering"} if op.startswith("mission_") else {})
    assert reply["result"]["component"] == "research", reply
    assert not calls


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("fault_type", [OSError, ValueError])
def test_contained_resolution_fault_is_stable_refusal(listed, monkeypatch, door, fault_type):
    from g6.core import llm
    real_resolve = Path.resolve
    fired = []

    def resolve(path, *args, **kwargs):
        if path == listed:
            fired.append(True)
            raise fault_type("cannot resolve C:/fu3-private/home")
        return real_resolve(path, *args, **kwargs)

    monkeypatch.setattr(llm, "provider_from_env", lambda: llm.NoModel())
    monkeypatch.setattr(Path, "resolve", resolve)
    reply = invoke(door, "echa_verify_ledger", {"ledger_jsonl": "bad"})
    assert fired
    storage_refusal(reply)


# LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): retired (a): marker/retry completion replaced by dead-owner crash recovery.
@pytest.mark.skip(reason="Retired by the crash-consistency ruling; see tests/research/RETIRED_fu3_repair2.md")
@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("abort_type", ABORTS)
@pytest.mark.parametrize("boundary", ["enter", "write", "exit"])
def test_stream_cancellation_and_cleanup_failure_preserves_original(listed, monkeypatch, door, abort_type, boundary):
    from g6.research import component
    real_fdopen, real_unlink = os.fdopen, Path.unlink
    original = abort_type("original cancellation")
    streams, exits = [], []

    class Stream:
        def __init__(self, stream):
            self.stream = stream

        def __enter__(self):
            if boundary == "enter":
                raise original
            return self

        def write(self, text):
            if boundary == "write":
                raise original
            return self.stream.write(text)

        def __exit__(self, *args):
            exits.append(args)
            self.stream.close()
            if boundary == "exit":
                raise original
            raise OSError("independent cleanup failure")

    def fdopen(fd, *args, **kwargs):
        item = Stream(real_fdopen(fd, *args, **kwargs))
        streams.append(item)
        return item

    def unlink(path, *args, **kwargs):
        if path.parent == listed / "research" / "scratch":
            raise OSError("independent unlink failure")
        return real_unlink(path, *args, **kwargs)

    with monkeypatch.context() as fault:
        fault.setattr(component.os, "fdopen", fdopen)
        fault.setattr(Path, "unlink", unlink)
        with pytest.raises(abort_type) as caught:
            invoke(door, "echa_verify_ledger", {"ledger_jsonl": "bad"})
    for item in streams:
        item.stream.close()
    for path in (listed / "research" / "scratch").glob("*.jsonl"):
        real_unlink(path)
    assert caught.value is original
    assert len(exits) == 1


@pytest.mark.parametrize("door", ["python", "mcp"])
def test_junction_outside_checked_home_is_refused(listed, monkeypatch, door):
    from g6.core import llm
    import runpy
    # Load the existing fixture by explicit snapshot path: installed packages
    # may otherwise shadow this repository's namespace directory called tests.
    verbatim_junction = runpy.run_path(str(Path.cwd() / "tests/core/test_storage_state_path.py"))["verbatim_junction"]
    if sys.platform != "win32":
        pytest.skip("Windows junction probe")
    monkeypatch.setattr(llm, "provider_from_env", lambda: llm.NoModel())
    outside = listed.parent / "outside"
    outside.mkdir(parents=True)
    listed.mkdir()
    junction = listed / "research"
    try:
        verbatim_junction(junction, "\\??\\" + str(outside))
    except OSError as exc:
        pytest.skip(f"sandbox stopped junction setup: {exc}")
    try:
        reply = invoke(door, "echa_verify_ledger", {"ledger_jsonl": "bad"})
        storage_refusal(reply)
        assert list(outside.iterdir()) == []
    finally:
        junction.rmdir()


@pytest.mark.parametrize("raw", ["../escape", "research/../../escape", r"research\..\..\escape", "C:escape", "C:"])
def test_contained_refuses_lexical_escapes(listed, raw):
    from g6.core.storage import PathRefused, contained
    listed.mkdir(parents=True)
    with pytest.raises(PathRefused):
        contained(listed, raw)


def test_g6_invoke_registration_pins():
    from importlib.metadata import version
    from g6.mcp import build_server, registrations
    print("FAST_MCP_VERSION", version("fastmcp"))
    source = ast.parse((Path.cwd() / "tests/core/test_discovery_cli_mcp.py").read_text(encoding="utf-8"))
    node = next(n for n in source.body if isinstance(n, ast.FunctionDef)
                and n.name == "test_mcp_server_exposes_only_the_discovery_surface")
    assertion = next(n for n in node.body if isinstance(n, ast.Assert))
    expected = ast.literal_eval(assertion.test.comparators[0])
    tools = registrations._tools(build_server())
    assert set(tools) == expected
    assert set(tools["g6_invoke"]["properties"]) == {"component", "op", "params_json"}
