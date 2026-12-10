# SPDX-License-Identifier: Apache-2.0
"""Final follow-up repair: original evidence, one checked home, and once-only exit.

Exercise the synchronous handler behind g6_invoke and its Python door. Provider
lookup is isolated only in home probes: its bound pre-dispatch fault is held.
"""
from __future__ import annotations

import asyncio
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
    params = {**params, "request_id": "fu-r3-request", "run_id": "fu-r3-run"}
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
    for answer in (reply, reply["result"]):
        assert answer["completion_state"] == "blocked-escalated", reply
        assert answer["warning_card"]["code"] == "G6_E_RESEARCH_INPUT_INVALID", reply
        assert answer["warning_card"]["message"].startswith("research scratch storage refused:"), reply
        assert answer["request_id"] and (answer is reply or answer["request_id"] == "fu-r3-request")
        assert answer["run_id"] == "fu-r3-run"
        assert answer["evidence"]
    assert "fu-r3-private" not in json.dumps(reply)


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("text", ["observed%20literal", "confidence=95%25", "label%41", "octet=%FF",
                                 "literal%22quote", "%2522", "%00"])
@pytest.mark.parametrize("route", ["value", "key", "serialized"])
def test_benign_percent_evidence_retains_original_bytes(listed, door, text, route):
    detail = {text: "evidence"} if route == "key" else text
    if route == "serialized":
        detail = json.dumps({"observed": text})
    reply = view(door, detail)
    assert reply["ok"], reply
    actual = reply["result"]["view"]["unresolved"][0][1]
    assert actual == detail
    if route == "serialized":
        assert actual.encode("utf-8") == detail.encode("utf-8")
        assert json.loads(actual) == {"observed": text}


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("rounds", [0, 1, 2, 7, 8, 9, 16])
@pytest.mark.parametrize("route", ["value", "key", "serialized"])
def test_encoded_paths_remain_private(listed, door, rounds, route):
    path = "C:/fu-r3-private/secret"
    for _ in range(rounds):
        path = quote(path, safe="")
    detail = {path: "evidence"} if route == "key" else path
    if route == "serialized":
        detail = json.dumps({"observed": path})
    reply = view(door, detail)
    assert reply["ok"], reply
    serialized = json.dumps(reply)
    for _ in range(20):
        serialized = unquote(serialized)
    assert "fu-r3-private" not in serialized


# LEAD NOTE 2026-12-10 (rescomp-fu3 r2): retired by the crash-consistency ruling; see outcome node tests/research/test_research_component_fu3_repair2.py::test_one_checked_home_owns_allocation
# LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): point the existing retirement at the tracked outcome mapping.
@pytest.mark.skip(reason="Retired by the crash-consistency ruling; see tests/research/RETIRED_fu3_repair2.md")
@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("second", ["relative", "empty"])
def test_one_home_object_is_checked_and_used(listed, monkeypatch, door, second):
    from g6.core import llm, storage
    from g6.research import component

    lookups, roots, allocations = [], [], []
    real_contained = storage.contained

    def changing_home():
        lookups.append(True)
        return listed if len(lookups) == 1 else Path("relative-home" if second == "relative" else "")

    def contained(root, raw, **kwargs):
        roots.append(root)
        return real_contained(root, raw, **kwargs)

    def allocate(*args, **kwargs):
        # Observe the allocation destination without opening a descriptor at an
        # unchecked destination on the old implementation.
        allocations.append(Path(kwargs["dir"]))
        raise OSError("synthetic allocation refusal")

    def mkdir(path, *args, **kwargs):
        # No directory is needed for the allocation probe, even on the old code.
        return None

    monkeypatch.setattr(llm, "provider_from_env", lambda: llm.NoModel())
    monkeypatch.delenv("G6_HOME")
    monkeypatch.setattr(storage, "g6_home", changing_home)
    monkeypatch.setattr(storage, "contained", contained)
    monkeypatch.setattr(component.tempfile, "mkstemp", allocate)
    with monkeypatch.context() as fault:
        fault.setattr(Path, "mkdir", mkdir)
        reply = invoke(door, "echa_verify_ledger", {"ledger_jsonl": "bad"})
    storage_refusal(reply)
    assert len(lookups) == 1
    assert len(roots) == 1 and roots[0] is listed
    assert allocations == [listed / "research" / "scratch"]


OPS = ["echa_verify_ledger", "echa_evaluate_claims", "echa_certificate_view"]
FAULTS = [TypeError, AttributeError, LookupError, AssertionError, ZeroDivisionError, Exception]
CANCELLATIONS = [KeyboardInterrupt, SystemExit, GeneratorExit, asyncio.CancelledError]


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("op", OPS)
@pytest.mark.parametrize("fault", FAULTS)
def test_any_home_lookup_exception_is_storage_refusal(listed, monkeypatch, door, op, fault):
    from g6.core import llm, storage

    def unavailable():
        raise fault("home lookup failed C:/fu-r3-private/home")

    monkeypatch.setattr(llm, "provider_from_env", lambda: llm.NoModel())
    monkeypatch.setattr(storage, "g6_home", unavailable)
    reply = invoke(door, op, {"ledger_jsonl": "bad", "certificate": {}, "artifact_sha256": "a" * 64})
    storage_refusal(reply)


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("fault", FAULTS)
def test_home_fault_during_storage_refusal_cannot_break_envelope(listed, monkeypatch, door, fault):
    scratch = listed / "research" / "scratch"
    scratch.parent.mkdir(parents=True)
    scratch.write_bytes(b"occupied\x00\xff")

    def unavailable(cls):
        raise fault("home lookup failed C:/fu-r3-private/home")

    monkeypatch.setattr(Path, "home", classmethod(unavailable))
    reply = invoke(door, "echa_verify_ledger", {"ledger_jsonl": "bad"})
    storage_refusal(reply)
    assert scratch.read_bytes() == b"occupied\x00\xff"


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("op", OPS)
@pytest.mark.parametrize("abort_type", CANCELLATIONS)
def test_home_lookup_cancellation_propagates_unchanged(listed, monkeypatch, door, op, abort_type):
    from g6.core import llm, storage

    abort = abort_type("cancel home lookup")

    def unavailable():
        raise abort

    monkeypatch.setattr(llm, "provider_from_env", lambda: llm.NoModel())
    monkeypatch.setattr(storage, "g6_home", unavailable)
    with pytest.raises(abort_type) as caught:
        invoke(door, op, {"ledger_jsonl": "bad", "certificate": {}, "artifact_sha256": "a" * 64})
    assert caught.value is abort


# LEAD NOTE 2026-12-10 (rescomp-fu3 r2): retired by the crash-consistency ruling; see outcome node tests/research/test_research_component_fu3_repair2.py::test_interrupted_run_swept_after_owner_dies
# LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): point the existing retirement at the tracked outcome mapping.
@pytest.mark.skip(reason="Retired by the crash-consistency ruling; see tests/research/RETIRED_fu3_repair2.md")
@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("abort_type", CANCELLATIONS)
@pytest.mark.parametrize("deny_unlink", [False, True])
def test_cancel_after_close_exits_once_and_preserves_cancellation(
        listed, monkeypatch, door, abort_type, deny_unlink):
    from g6.research import component

    real_fdopen, real_unlink = os.fdopen, Path.unlink
    ledger_code = component._ledger_file.__wrapped__.__code__
    streams, exits = [], []
    abort = abort_type("cancel after successful stream close")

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
        if frame.f_code is ledger_code and event == "line" and exits:
            raise abort
        return trace

    def unlink(path, *args, **kwargs):
        if deny_unlink and path.parent == listed / "research" / "scratch":
            raise OSError("synthetic cleanup refusal")
        return real_unlink(path, *args, **kwargs)

    previous = sys.gettrace()
    with monkeypatch.context() as fault:
        fault.setattr(component.os, "fdopen", fdopen)
        fault.setattr(Path, "unlink", unlink)
        try:
            sys.settrace(trace)
            with pytest.raises(abort_type) as caught:
                invoke(door, "echa_verify_ledger", {"ledger_jsonl": "bad"})
        finally:
            sys.settrace(previous)
    leftovers = list((listed / "research" / "scratch").glob("*.jsonl"))
    for path in leftovers:
        real_unlink(path)
    assert caught.value is abort
    assert streams and all(item.stream.closed for item in streams)
    assert len(leftovers) == int(deny_unlink)
    assert len(exits) == 1
