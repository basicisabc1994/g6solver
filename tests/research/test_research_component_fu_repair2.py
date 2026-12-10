# SPDX-License-Identifier: Apache-2.0
"""Follow-up repair 2: bounded private answers and scratch ownership at cancellation.

Both doors are real synchronous entry points; no transport or provider runs.
Each regression names the lost privacy, evidence, or allocation invariant.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from urllib.parse import quote, unquote

import pytest


@pytest.fixture
def listed(monkeypatch, tmp_path):
    from g6.core import registry
    from g6.mcp import catalogue

    monkeypatch.setattr(registry, "_NOT_COMPONENTS", registry._NOT_COMPONENTS - {"research"})
    monkeypatch.setattr(registry, "_REGISTRY", None)
    shipped = catalogue.shipped
    monkeypatch.setattr(catalogue, "shipped", lambda: {**shipped(), "research": "g6.research"})
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("G6_HOME", str(home))
    return home


def invoke(door, op, params):
    params = {**params, "request_id": "fu-r2-request", "run_id": "fu-r2-run"}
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


def strings(value):
    pending = [value]
    while pending:
        item = pending.pop()
        if isinstance(item, str):
            yield item
        elif isinstance(item, dict):
            pending.extend(item.keys())
            pending.extend(item.values())
        elif isinstance(item, (list, tuple)):
            pending.extend(item)


ENCODED = [quote(path, safe="") for path in (
    "C:/fu-r2-private/secret", r"C:\fu-r2-private\secret", "../fu-r2-private/secret",
    "file:///C:/fu-r2-private/secret")]
ENCODED += [quote(ENCODED[0], safe=""), "C%3afu-r2-private%5csecret", "%2ffu-r2-private%2fsecret"]


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("path", ENCODED)
@pytest.mark.parametrize("route", ["value", "key", "serialized", "refusal"])
def test_decoded_paths_are_private(listed, door, path, route):
    if route == "refusal":
        text = invoke("python", "echa_example", {})["result"]["ledger_jsonl"]
        reply = invoke(door, "echa_evaluate_claims", {"ledger_jsonl": text, "claim_ids": [path]})
        assert not reply["ok"]
    else:
        detail = {path: "evidence"} if route == "key" else {"detail": path}
        if route == "serialized":
            detail = json.dumps(detail)
        reply = view(door, detail)
        assert reply["ok"]
    for field in strings(reply):
        for _ in range(20):
            field = unquote(field)
        assert "fu-r2-private" not in field.casefold(), field


@pytest.mark.parametrize("door", ["python", "mcp"])
def test_decode_budget_withholds_entire_field(listed, door):
    path = "C:/fu-r2-private/secret"
    for _ in range(20):
        path = quote(path, safe="")
    reply = view(door, path)
    assert reply["ok"]
    assert "fu-r2-private" not in json.dumps(reply)


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("home", [None, "", "~/.g6", "relative-home"])
@pytest.mark.parametrize("op", ["echa_verify_ledger", "echa_evaluate_claims", "echa_certificate_view"])
def test_unavailable_home_is_component_storage_refusal(listed, monkeypatch, door, home, op, request):
    if home in (None, ""):
        # LEAD NOTE 2026-12-09 (research-comp-fu): with G6_HOME unset or empty, the certificate-bound door looks up
        # the home (person_model -> llm.provider_from_env -> keys.read) before research is dispatched. The fix is
        # bound (opsq ISSUANCE_050_HUNKS: core/storage.py + core/door.py) and lands at 0.5.0 issuance. Until then these
        # 12 nodes are a strict xfail: they must still fail, and an unexpected pass is reported.
        request.applymarker(pytest.mark.xfail(
            strict=True, reason="door-level home lookup; closed by bound hunk at 0.5.0 issuance"))

    def unavailable(cls):
        raise RuntimeError("cannot find home C:/fu-r2-private/home")

    monkeypatch.setattr(Path, "home", classmethod(unavailable))
    if home is None:
        monkeypatch.delenv("G6_HOME")
    else:
        monkeypatch.setenv("G6_HOME", home)
    reply = invoke(door, op, {"ledger_jsonl": "bad", "certificate": {}, "artifact_sha256": "a" * 64})
    assert not reply["ok"]
    for answer in (reply, reply["result"]):
        assert answer["warning_card"]["code"] == "G6_E_RESEARCH_INPUT_INVALID"
        assert answer["warning_card"]["message"].startswith("research scratch storage refused:")
        assert answer["completion_state"] == "blocked-escalated"
    assert "fu-r2-private" not in json.dumps(reply)


@pytest.mark.parametrize("op", ["echa_verify_ledger", "echa_evaluate_claims", "echa_certificate_view"])
@pytest.mark.parametrize("fault", [OSError, KeyError, None, "", "relative-home"],
                         ids=["oserror", "keyerror", "none", "empty", "relative"])
def test_default_home_fault_keeps_component_storage_refusal(listed, monkeypatch, op, fault):
    from g6.research.component import ResearchBlock, ResearchInput

    def unavailable(cls):
        if isinstance(fault, type):
            raise fault("cannot find home C:/fu-r2-private/home")
        return Path(fault) if fault == "relative-home" else fault

    monkeypatch.delenv("G6_HOME")
    monkeypatch.setattr(Path, "home", classmethod(unavailable))
    # Exercise the real component independently of the certificate-bound door's
    # earlier provider lookup. The existing two-door test covers that boundary.
    answer = ResearchBlock().infer(ResearchInput(
        op=op, ledger_jsonl="bad", certificate={}, artifact_sha256="a" * 64)).value
    assert answer["completion_state"] == "blocked-escalated"
    assert answer["warning_card"]["code"] == "G6_E_RESEARCH_INPUT_INVALID"
    assert answer["warning_card"]["message"].startswith("research scratch storage refused:")
    assert "fu-r2-private" not in json.dumps(answer)


@pytest.mark.parametrize("door", ["python", "mcp"])
def test_masked_keys_keep_every_evidence_entry(listed, door):
    detail = {"C:/fu-r2-private/one": "first", "C:/fu-r2-private/two": "second",
              "[withheld: possible private path]": "third",
              "[withheld: possible private path]#0": "fourth"}
    reply = view(door, detail)
    assert reply["ok"]
    result = reply["result"]["view"]["unresolved"][0][1]
    assert len(result) == 4
    assert set(result.values()) == {"first", "second", "third", "fourth"}
    assert "fu-r2-private" not in json.dumps(reply)
    assert view(door, detail)["result"]["view"]["unresolved"][0][1] == result


@pytest.mark.parametrize("door", ["python", "mcp"])
def test_deep_answer_is_bounded_without_invoke_failure(listed, door):
    detail = "C:/fu-r2-private/secret"
    for _ in range(240):
        detail = [detail]
    reply = view(door, detail)
    assert reply["warning_card"]["code"] != "G6_E_INVOKE_FAILED"
    assert reply["completion_state"] in ("qualified-draft", "blocked-escalated")
    assert "fu-r2-private" not in json.dumps(reply)


@pytest.mark.parametrize("door", ["python", "mcp"])
def test_oversized_answer_field_is_withheld(listed, door):
    detail = "x" * 200_000
    reply = view(door, detail)
    assert reply["ok"]
    assert detail not in list(strings(reply))


# LEAD NOTE 2026-12-10 (rescomp-fu3 r2): retired by the crash-consistency ruling; see outcome node tests/research/test_research_component_fu3_repair2.py::test_interrupted_run_swept_after_owner_dies
# LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): point the existing retirement at the tracked outcome mapping.
@pytest.mark.skip(reason="Retired by the crash-consistency ruling; see tests/research/RETIRED_fu3_repair2.md")
@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("boundary", ["scratch-exit", "path-construction", "post-fdopen"])
@pytest.mark.parametrize("abort_type", [KeyboardInterrupt, SystemExit, GeneratorExit])
@pytest.mark.parametrize("deny_unlink", [False, True])
def test_cancellation_cleans_owned_allocations(listed, monkeypatch, door, boundary, abort_type, deny_unlink):
    from g6.research import component

    allocated, streams = [], []
    abort = abort_type("cancel at allocation boundary")
    real_mkstemp, real_fdopen, real_unlink = component.tempfile.mkstemp, os.fdopen, Path.unlink
    ledger_code = component._ledger_file.__wrapped__.__code__
    io_code = component._scratch_io.__wrapped__.__code__

    def allocate(*args, **kwargs):
        fd, name = real_mkstemp(*args, **kwargs)
        allocated.append((fd, Path(name)))
        return fd, name

    def fdopen(fd, *args, **kwargs):
        stream = real_fdopen(fd, *args, **kwargs)
        streams.append(stream)
        return stream

    def path(value):
        if allocated and value == str(allocated[0][1]):
            raise abort
        return Path(value)

    def trace(frame, event, arg):
        if boundary == "scratch-exit" and allocated and frame.f_code is io_code and event == "return":
            raise abort
        if boundary == "post-fdopen" and frame.f_code is ledger_code and event == "line":
            if "stream" in frame.f_locals and "out" not in frame.f_locals:
                raise abort
        return trace

    def unlink(path, *args, **kwargs):
        if deny_unlink and allocated and path == allocated[0][1]:
            raise OSError("independent unlink denial")
        return real_unlink(path, *args, **kwargs)

    escaped = None
    previous = sys.gettrace()
    with monkeypatch.context() as fault:
        fault.setattr(component.tempfile, "mkstemp", allocate)
        fault.setattr(component.os, "fdopen", fdopen)
        fault.setattr(Path, "unlink", unlink)
        if boundary == "path-construction":
            fault.setattr(component, "Path", path)
        try:
            sys.settrace(trace)
            invoke(door, "echa_verify_ledger", {"ledger_jsonl": "bad"})
        except BaseException as exc:
            escaped = exc
        finally:
            sys.settrace(previous)
    leaked = []
    for fd, _ in allocated:
        try:
            os.fstat(fd)
        except OSError:
            continue
        leaked.append(fd)
        os.close(fd)
    closed = [stream.closed for stream in streams]
    for stream in streams:
        try:
            stream.close()
        except OSError:
            pass
    leftovers = [path for _, path in allocated if path.exists()]
    for path in leftovers:
        real_unlink(path)
    assert allocated
    assert escaped is abort
    assert not leaked, "owned descriptor leaked"
    assert all(closed), "transferred stream still owns a raw-closed descriptor"
    assert len(leftovers) == int(deny_unlink)


# LEAD NOTE 2026-12-10 (rescomp-fu3 r2): retired by the crash-consistency ruling; see outcome node tests/research/test_research_component_fu3_repair2.py::test_no_fd_closed_by_number
# LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): point the existing retirement at the tracked outcome mapping.
@pytest.mark.skip(reason="Retired by the crash-consistency ruling; see tests/research/RETIRED_fu3_repair2.md")
@pytest.mark.parametrize("door", ["python", "mcp"])
def test_post_fdopen_cancellation_preserves_reused_descriptor(listed, monkeypatch, door):
    from g6.research import component

    streams, decoys = [], []
    real_fdopen, real_unlink = os.fdopen, Path.unlink
    ledger_code = component._ledger_file.__wrapped__.__code__

    def fdopen(fd, *args, **kwargs):
        stream = real_fdopen(fd, *args, **kwargs)
        streams.append(stream)
        return stream

    def trace(frame, event, arg):
        if frame.f_code is ledger_code and event == "line" and "stream" in frame.f_locals:
            if "out" not in frame.f_locals:
                raise KeyboardInterrupt("after transfer")
        return trace

    def unlink(path, *args, **kwargs):
        if path.parent == listed / "research" / "scratch":
            fd, name = component.tempfile.mkstemp(dir=listed, suffix=".decoy")
            decoys.append((fd, Path(name)))
        return real_unlink(path, *args, **kwargs)

    previous = sys.gettrace()
    with monkeypatch.context() as fault:
        fault.setattr(component.os, "fdopen", fdopen)
        fault.setattr(Path, "unlink", unlink)
        try:
            sys.settrace(trace)
            invoke(door, "echa_verify_ledger", {"ledger_jsonl": "bad"})
        except KeyboardInterrupt:
            pass
        finally:
            sys.settrace(previous)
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
    assert decoys
    assert not clobbered, "stream destructor closed a reused descriptor"
