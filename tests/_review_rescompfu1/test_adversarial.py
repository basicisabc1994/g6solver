"""Follow-up review 1: named-revision probes, no model/network/process work."""
from __future__ import annotations

import json
import ast
import importlib.util
import os
from pathlib import Path
import sys
from urllib.parse import quote, unquote

import pytest

from prior_helpers import listed as listed, safety as safety, strings, invoke, example, storage_refusal


def certificate(unresolved):
    return {"artifact_sha": "a" * 64, "mission_sha": "b" * 64, "standard_sha": "c" * 64,
            "checks": [], "gaps": [], "receipts": [], "predicates": [],
            "state": "qualified-draft", "unresolved": unresolved}


def view(door, unresolved):
    return invoke(door, "echa_certificate_view", {
        "certificate": certificate(unresolved), "artifact_sha256": "a" * 64})


def assert_private(reply):
    leaked = []
    for field, value in strings(reply):
        decoded = value
        for _ in range(3):
            decoded = unquote(decoded)
        if "fu1-private" in decoded.casefold():
            leaked.append((field, decoded))
    assert leaked == [], "PATH_DISCLOSURE=" + repr(leaked)


ENCODED = [quote(path, safe="") for path in (
    "C:/fu1-private/secret.json", r"\\server\share\fu1-private\secret.json",
    "/fu1-private/secret.json", "../fu1-private/secret.json")]


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("path", ENCODED, ids=["drive", "UNC", "POSIX", "relative"])
@pytest.mark.parametrize("route", ["success-value", "success-key", "serialized", "refusal"])
def test_encoded_path_cannot_be_recovered(listed, door, path, route):
    if route == "refusal":
        reply = invoke(door, "echa_evaluate_claims", {"ledger_jsonl": example(), "claim_ids": [path]})
        assert reply["ok"] is False, reply
    else:
        detail = {"detail": path} if route == "success-value" else {path: "evidence"}
        if route == "serialized":
            detail = json.dumps({"detail": path})
        reply = view(door, [["detail", detail]])
        assert reply["ok"] is True, reply
    assert_private(reply)


# LEAD NOTE 2026-12-09 (research-comp-fu review 1, ruling 1): these three routes are refused by the door's
# validation in src/g6/core/registry.py (certificate-bound) before the research component runs, and the refusal
# echoes only what the caller sent. That is not a new disclosure: a known 0.5.0 limit, with no bound hunk.
# Refusals the component itself builds go through its sanitiser (covered by the other nodes of this file).
@pytest.mark.xfail(strict=True, reason="known 0.5.0 limit: registry.py (bound) validation refusals echo the "
                   "caller's own input before the research component runs")
@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("route", ["unknown-field", "unknown-op", "help-bad-type"])
def test_validation_refusal_also_masks_paths(listed, door, route):
    path = "C:/fu1-private/secret.json"
    op, params = "echa_example", {path: 1}
    if route == "unknown-op":
        op, params = path, {}
    elif route == "help-bad-type":
        op, params = "help", {"catalogue": {path: []}}
    reply = invoke(door, op, params)
    assert not reply["ok"], reply
    assert_private(reply)


@pytest.mark.parametrize("door", ["python", "mcp"])
def test_private_mapping_keys_do_not_silently_delete_evidence(listed, door):
    reply = view(door, [["detail", {
        "C:/fu1-private/first": {"outcome": "first evidence"},
        "C:/fu1-private/second": {"outcome": "second evidence"}}]])
    assert reply["ok"], reply
    detail = reply["result"]["view"]["unresolved"][0][1]
    assert len(detail) == 2, "sanitizer silently overwrote distinct evidence entries: " + repr(detail)
    # Path disclosure is covered separately; this node isolates evidence retention.


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("text", ["pass/fail", "sensitivity/specificity", "input/output"])
def test_benign_nonpath_content_is_retained(listed, door, text):
    reply = view(door, [["detail", text]])
    assert reply["ok"], reply
    assert reply["result"]["view"]["unresolved"][0][1] == text


# LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): retired (a): marker/retry completion replaced by dead-owner crash recovery.
@pytest.mark.skip(reason="Retired by the crash-consistency ruling; see tests/research/RETIRED_fu3_repair2.md")
@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("abort_type", [KeyboardInterrupt, SystemExit, GeneratorExit])
@pytest.mark.parametrize("boundary", ["scratch-exit", "path-construction", "fdopen", "post-fdopen", "write", "reader"])
@pytest.mark.parametrize("cleanup_denied", [False, True], ids=["cleanup", "cleanup-denied"])
def test_cancellation_every_allocation_boundary(listed, monkeypatch, door, abort_type, boundary, cleanup_denied):
    from g6.research import component
    text = example()
    scratch = listed / "research" / "scratch"
    real_mkstemp, real_fdopen, real_unlink = component.tempfile.mkstemp, os.fdopen, Path.unlink
    allocated = []
    streams = []
    abort = abort_type("cancel at " + boundary)
    escaped = None
    ledger_code = component._ledger_file.__wrapped__.__code__
    exit_code = component._scratch_io.__wrapped__.__code__

    def allocated_file(*args, **kwargs):
        fd, name = real_mkstemp(*args, **kwargs)
        allocated.append((fd, Path(name)))
        return fd, name

    def trace(frame, event, arg):
        # A line/return event injects cancellation at a real boundary after a
        # real mkstemp, without requiring a physically timed console interrupt.
        if allocated and boundary == "scratch-exit" and frame.f_code is exit_code and event == "return":
            raise abort
        if boundary == "path-construction" and frame.f_code is ledger_code and event == "line":
            if frame.f_code.co_filename and frame.f_locals.get("name") and "path" not in frame.f_locals:
                raise abort
        if boundary == "post-fdopen" and frame.f_code is ledger_code and event == "line":
            if "stream" in frame.f_locals and not frame.f_locals.get("out"):
                raise abort
        return trace

    def interrupted_fdopen(fd, *args, **kwargs):
        if boundary == "fdopen":
            raise abort
        stream = real_fdopen(fd, *args, **kwargs)
        streams.append(stream)
        if boundary != "write":
            return stream

        class InterruptedWriter:
            def __enter__(self):
                stream.__enter__()
                return self

            def write(self, value):
                stream.write(value[:20])
                raise abort

            def __exit__(self, *args):
                return stream.__exit__(*args)
        return InterruptedWriter()

    def interrupted_reader(*args, **kwargs):
        raise abort

    def unlink(path, *args, **kwargs):
        if cleanup_denied and path.parent == scratch:
            raise OSError("independent cleanup denial")
        return real_unlink(path, *args, **kwargs)

    prior_trace = sys.gettrace()
    with monkeypatch.context() as fault:
        fault.setattr(component.tempfile, "mkstemp", allocated_file)
        fault.setattr(component.os, "fdopen", interrupted_fdopen)
        fault.setattr(Path, "unlink", unlink)
        if boundary == "reader":
            from g6.research.echa import Ledger
            fault.setattr(Ledger, "audit", interrupted_reader)
        try:
            sys.settrace(trace)
            invoke(door, "echa_verify_ledger", {"ledger_jsonl": text})
        except BaseException as exc:
            escaped = exc
        finally:
            sys.settrace(prior_trace)
    leaked = []
    for fd, _ in allocated:
        try:
            os.fstat(fd)
        except OSError:
            continue
        leaked.append(fd)
        os.close(fd)
    leftovers = [path for _, path in allocated if path.exists()]
    stream_states = [stream.closed for stream in streams]
    print("CANCELLATION_STATE=", {"boundary": boundary, "leaked": leaked,
                                 "leftovers": [str(p) for p in leftovers], "streams_closed": stream_states,
                                 "original_propagated": escaped is abort})
    for stream in streams:
        try:
            stream.close()
        except OSError:
            pass  # A raw close before stream ownership was recorded is itself under test.
    for path in leftovers:
        real_unlink(path)
    assert allocated, "mkstemp not reached"
    assert escaped is abort, f"original cancellation replaced: {escaped!r}"
    assert leaked == [], "untransferred descriptor leaked: " + repr(leaked)
    assert all(stream_states), "transferred stream left open after raw descriptor close"
    assert len(leftovers) == int(cleanup_denied), "scratch cleanup bypassed: " + repr(leftovers)


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("home_fault", ["unset", "lookup-oserror", "odd-root"])
def test_home_independence_storage_envelope(listed, monkeypatch, door, home_fault):
    scratch = listed / "research" / "scratch"
    scratch.parent.mkdir(parents=True)
    scratch.write_text("occupied", encoding="utf-8")
    if home_fault == "unset":
        for key in ("HOME", "USERPROFILE", "HOMEDRIVE", "HOMEPATH"):
            monkeypatch.delenv(key, raising=False)
        with pytest.raises(RuntimeError):
            Path.home()
    elif home_fault == "lookup-oserror":
        def denied(cls):
            raise PermissionError("home lookup denied C:/fu1-private/home")
        monkeypatch.setattr(Path, "home", classmethod(denied))
    else:
        monkeypatch.setenv("USERPROFILE", str(listed / "nonexistent-home"))
    reply = invoke(door, "echa_verify_ledger", {"ledger_jsonl": "bad"})
    storage_refusal(reply, "echa_verify_ledger")
    assert_private(reply)
    assert scratch.read_text(encoding="utf-8") == "occupied"


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("path", [r"\\.\pipe\fu1-private", r"\\?\C:\fu1-private\secret",
                                  "c:/FU1-PRIVATE/secret", r"C:\FU1-PR~1\SECRET~1.JSON",
                                  r"{\"p\":\"C:\\fu1-private\\secret\"}"])
def test_raw_device_mixed_case_short_and_json_paths_are_private(listed, door, path):
    reply = view(door, [["detail", {path: [path]}]])
    assert reply["ok"], reply
    assert_private(reply)
    assert "FU1-PR~1" not in json.dumps(reply)


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("storage_home", [None, "", "~/.g6"], ids=["unset", "empty", "home-relative"])
@pytest.mark.parametrize("op", ["echa_verify_ledger", "echa_evaluate_claims", "echa_certificate_view"])
@pytest.mark.xfail(strict=True, raises=RuntimeError, reason="0.5.0 known limit limit-no-home-directory")
def test_missing_default_home_is_storage_refusal(listed, monkeypatch, door, storage_home, op):
    for key in ("HOME", "USERPROFILE", "HOMEDRIVE", "HOMEPATH"):
        monkeypatch.delenv(key, raising=False)
    with pytest.raises(RuntimeError, match="home directory"):
        Path.home()
    if storage_home is None:
        monkeypatch.delenv("G6_HOME", raising=False)
    else:
        monkeypatch.setenv("G6_HOME", storage_home)
    reply = invoke(door, op, {"ledger_jsonl": "bad", "certificate": {}, "artifact_sha256": "a" * 64})
    storage_refusal(reply, op)


def test_mcp_exception_detail_also_masks_paths(listed, monkeypatch):
    from g6.research import component

    def broken(data):
        raise OSError("dispatch failed C:/fu1-private/secret.json")

    monkeypatch.setitem(component._RUN, "echa_verify_ledger", broken)
    reply = invoke("mcp", "echa_verify_ledger", {"ledger_jsonl": "bad"})
    assert reply["warning_card"]["code"] == "G6_E_INVOKE_FAILED", reply
    assert_private(reply)


def test_mcp_tool_names_and_invoke_schema_pins():
    from importlib.metadata import version
    from g6.mcp import build_server, registrations
    print("INSTALLED_FASTMCP=", version("fastmcp"), "DECLARED_FASTMCP=fastmcp>=2.14,<3")
    # Read the unchanged shipped pin; enumerate the real server without starting
    # an event loop or transport (the production recorder supports this).
    pin = Path.cwd() / "tests/core/test_discovery_cli_mcp.py"
    module = ast.parse(pin.read_text(encoding="utf-8"))
    test = next(node for node in module.body if isinstance(node, ast.FunctionDef)
                and node.name == "test_mcp_server_exposes_only_the_discovery_surface")
    assertion = next(node for node in test.body if isinstance(node, ast.Assert))
    expected = ast.literal_eval(assertion.test.comparators[0])
    tools = registrations._tools(build_server())
    assert set(tools) == expected
    assert set(tools["g6_invoke"]["properties"]) == {"component", "op", "params_json"}


def test_all_seven_operations_use_mcp_handler(listed):
    # Reuse shipped positive inputs only, against this run's named production.
    path = Path.cwd() / "tests/research/test_research_component.py"
    spec = importlib.util.spec_from_file_location("review_shipped_inputs", path)
    shipped = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(shipped)
    from g6.mcp import invoke_reply
    for op, params, state in shipped._cases():
        reply = invoke_reply("research", op, json.dumps(params))
        shipped._labelled(reply, op)
        assert reply["completion_state"] == state, reply


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("depth", [100, 240, 400, 600, 2000])
def test_deep_success_value_keeps_door_depth_bound(listed, door, depth):
    nested = "ordinary evidence"
    for _ in range(depth):
        nested = [nested]
    reply = view(door, [["detail", nested]])
    assert reply["completion_state"] in ("qualified-draft", "blocked-escalated"), reply
    assert reply["warning_card"]["code"] != "G6_E_INVOKE_FAILED", reply
    print("DEPTH_RESULT=", {"depth": depth, "door": door, "code": reply["warning_card"]["code"],
                             "state": reply["completion_state"], "recursion_limit": sys.getrecursionlimit()})


# LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): retired as moot: per-run dir plus process exit; never close by number.
@pytest.mark.skip(reason="Retired by the crash-consistency ruling; see tests/research/RETIRED_fu3_repair2.md")
@pytest.mark.parametrize("door", ["python", "mcp"])
def test_post_fdopen_abort_cannot_close_reused_descriptor(listed, monkeypatch, door):
    from g6.research import component
    text = example()
    scratch = listed / "research" / "scratch"
    real_fdopen, real_unlink = os.fdopen, Path.unlink
    streams, scratch_fds, decoys = [], [], []
    abort = KeyboardInterrupt("after fdopen returned an owning stream")
    ledger_code = component._ledger_file.__wrapped__.__code__

    def fdopen(fd, *args, **kwargs):
        scratch_fds.append(fd)
        stream = real_fdopen(fd, *args, **kwargs)
        streams.append(stream)
        return stream

    def trace(frame, event, arg):
        if frame.f_code is ledger_code and event == "line" and "stream" in frame.f_locals:
            if "out" not in frame.f_locals:
                raise abort
        return trace

    def unlink(path, *args, **kwargs):
        if path.parent == scratch:
            # Model an independent same-process allocator during cleanup, with
            # real OS descriptor reuse. It names only this test's home.
            fd, name = component.tempfile.mkstemp(dir=listed, suffix=".decoy")
            decoys.append((fd, Path(name)))
        return real_unlink(path, *args, **kwargs)

    previous = sys.gettrace()
    with monkeypatch.context() as fault:
        fault.setattr(component.os, "fdopen", fdopen)
        fault.setattr(Path, "unlink", unlink)
        try:
            sys.settrace(trace)
            invoke(door, "echa_verify_ledger", {"ledger_jsonl": text})
        except BaseException:
            pass  # Preservation is independently checked by the boundary matrix.
        finally:
            sys.settrace(previous)
    # Release the stream just as its eventual destructor will. A component that
    # closed the raw fd while the stream still owns it now closes someone else's.
    for stream in streams:
        try:
            stream.close()
        except OSError:
            pass
    clobbered = []
    for fd, path in decoys:
        try:
            os.fstat(fd)
        except OSError:
            clobbered.append(fd)
        else:
            os.close(fd)
        real_unlink(path)
    for path in scratch.glob("*.jsonl"):
        real_unlink(path)
    print("FD_REUSE=", {"scratch": scratch_fds, "decoys": [fd for fd, _ in decoys], "clobbered": clobbered})
    assert decoys, "cleanup did not reach the independent allocator"
    assert clobbered == [], "stale stream ownership closed an independently allocated descriptor"
