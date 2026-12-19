"""Review 3: only production from the named revision snapshot is imported."""
from __future__ import annotations

import asyncio
import errno
import json
import os
from pathlib import Path
import stat
import sys

import pytest


@pytest.fixture(autouse=True)
def safety(monkeypatch, tmp_path):
    import g6
    assert Path(g6.__file__).resolve().is_relative_to(Path.cwd() / "src"), g6.__file__
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex-home"))
    monkeypatch.delenv("G6_ECHA_RESEARCH", raising=False)
    monkeypatch.delenv("G6_MISSION_BRIDGE", raising=False)
    from g6.core import host_models, llm
    monkeypatch.setattr(host_models, "find_program", lambda *a, **k: None)
    monkeypatch.setattr(llm, "provider_from_env", lambda: llm.NoModel())


@pytest.fixture
def listed(monkeypatch):
    # Explicitly deferred certificate-bound registry listing, as in the shipped tests.
    from g6.core import registry
    from g6.mcp import catalogue
    monkeypatch.setattr(registry, "_NOT_COMPONENTS", registry._NOT_COMPONENTS - {"research"})
    monkeypatch.setattr(registry, "_REGISTRY", None)
    shipped = catalogue.shipped
    monkeypatch.setattr(catalogue, "shipped", lambda: {**shipped(), "research": "g6.research"})


def invoke(door, op, params):
    params = {**params, "request_id": "r3-request", "run_id": "r3-run"}
    if door == "mcp":
        from g6.mcp import invoke_reply
        return invoke_reply("research", op, json.dumps(params))
    import g6
    return g6.invoke("research", op, params)


def labelled(reply, op):
    assert reply["warning_card"]["code"] not in {
        "G6_E_INVOKE_FAILED", "G6_E_SCREEN_RAW_FAILED", "G6_E_INPUT_VALIDATION"}, reply
    assert reply["result"]["label"] == "research", reply
    assert reply["result"]["op"] == op, reply
    assert reply["result"]["request_id"] == "r3-request", reply
    assert reply["result"]["run_id"] == "r3-run", reply
    assert reply["completion_state"] in {"qualified-draft", "blocked-escalated"}, reply


def refusal(reply, op, code):
    labelled(reply, op)
    assert reply["ok"] is False and reply["completion_state"] == "blocked-escalated", reply
    assert reply["warning_card"]["code"] == code, reply


def body_and_standard():
    from g6.research.echa.episodes import Episode
    from g6.research.echa.records import StandardRef
    standard = StandardRef.from_text("s", "review standard", "owner", ["p"])
    episode = Episode(episode_id="ep", task_id="task", task_family="review3", repository_or_group_id="group",
                      split_id="split", standard_hash=standard.standard_sha256, executor_version="v1",
                      harness_version="v1", oracle_version="v1", component_versions={}, model_id="none",
                      model_configuration={})
    episode.append("forecast", {"available": False})
    episode.append("action", {"count": 1})
    body = episode.freeze(candidate_artifact_hash="", outcome_state="qualified-draft", evidence_refs=[],
                          known_unknowns=[], run_cost=0, latency_seconds=0).to_dict()
    return body, standard


def reseal(body):
    from g6.research.echa.records import digest
    prev = body["genesis"]
    for event in body["events"]:
        event["prev"] = prev
        event["sha256"] = digest({k: event[k] for k in ("seq", "kind", "detail", "prev")})
        prev = event["sha256"]
    body["head"] = prev


def ledger_text(body, standard, *, ensure_ascii=True):
    from g6.core.ledger import ChainLedger
    ledger = ChainLedger()
    ledger.append("standard", "s", standard.to_dict())
    ledger.append("episode", "ep", body)
    return "".join(json.dumps(row, ensure_ascii=ensure_ascii) + "\n" for row in ledger.entries())


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("op", ["echa_verify_ledger", "echa_evaluate_claims"])
@pytest.mark.parametrize("change", ["nested-object", "nested-list", "long-text", "long-list", "unknown-kind",
                                    "extra-key", "numeric-string", "huge-int", "bad-seq", "bad-prev", "bad-sha"])
def test_screened_event_payloads_keep_envelope(listed, door, op, change):
    body, standard = body_and_standard()
    event = body["events"][1]
    refusals = {"nested-object": {"x": {"nested": 1}}, "nested-list": {"x": [[1]]},
                "long-text": {"x": "x" * 201}, "long-list": {"x": [1] * 51}}
    if change in refusals:
        event["detail"] = refusals[change]
    elif change == "unknown-kind":
        event["kind"] = "unknown"
    elif change == "extra-key":
        event["extra"] = {"unread": [{"x": True}]}
    elif change == "numeric-string":
        event["detail"] = {"count": "1"}
    elif change == "huge-int":
        event["detail"] = {"count": 10**400}
    reseal(body)
    if change == "bad-seq":
        event["seq"] = 10**400
    elif change == "bad-prev":
        event["prev"] = "bad"
    elif change == "bad-sha":
        event["sha256"] = "bad"
    reply = invoke(door, op, {"ledger_jsonl": ledger_text(body, standard)})
    labelled(reply, op)
    if change in refusals or change in {"unknown-kind", "bad-seq", "bad-prev", "bad-sha"}:
        refusal(reply, op, "G6_E_RESEARCH_LEDGER_BROKEN")
        assert "episode event 1:" in reply["warning_card"]["message"], reply
    else:
        assert reply["ok"], reply
    assert not list(Path(os.environ["G6_HOME"]).rglob("*.jsonl"))


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("op", ["echa_verify_ledger", "echa_evaluate_claims"])
@pytest.mark.parametrize("number", ["NaN", "Infinity", "-Infinity", "1e400", "9" * 5000],
                         ids=["nan", "inf", "negative-inf", "overflow-float", "huge-decimal"])
def test_nonfinite_and_decoder_limits_are_refusals(listed, door, op, number):
    body, standard = body_and_standard()
    body["events"][1]["detail"] = {"count": "NUMBER_SENTINEL"}
    reseal(body)
    text = ledger_text(body, standard).replace('"NUMBER_SENTINEL"', number)
    refusal(invoke(door, op, {"ledger_jsonl": text}), op, "G6_E_RESEARCH_LEDGER_BROKEN")


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("op", ["echa_verify_ledger", "echa_evaluate_claims"])
@pytest.mark.parametrize("depth", [100, 700, *range(900, 1001), 1100])
def test_deep_extra_event_value_keeps_envelope(listed, door, op, depth):
    body, standard = body_and_standard()
    value = 0
    for _ in range(depth):
        value = [value]
    body["events"][1]["extra"] = value
    # Produce a real, sealed ledger independently of the default reader recursion limit.
    previous = sys.getrecursionlimit()
    try:
        sys.setrecursionlimit(10000)
        text = ledger_text(body, standard)
    finally:
        sys.setrecursionlimit(previous)
    reply = invoke(door, op, {"ledger_jsonl": text})
    labelled(reply, op)
    assert not list(Path(os.environ["G6_HOME"]).rglob("*.jsonl"))


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("op", ["echa_verify_ledger", "echa_evaluate_claims"])
@pytest.mark.parametrize("separator", ["\u0085", "\u2028", "\u2029"], ids=["NEL", "LS", "PS"])
def test_valid_unicode_episode_round_trip(listed, door, op, separator):
    from g6.research.echa import Ledger
    body, standard = body_and_standard()
    body["events"][1]["detail"] = {"code": "a" + separator + "b"}
    reseal(body)
    text = ledger_text(body, standard, ensure_ascii=False)
    # Establish that the unchanged ECHA reader accepts these exact bytes.
    control = Path(os.environ["G6_HOME"]).parent / "unicode-control.jsonl"
    control.write_text(text, encoding="utf-8")
    assert Ledger.audit(control) == ()
    reply = invoke(door, op, {"ledger_jsonl": text})
    assert reply["ok"] is True, reply
    labelled(reply, op)


@pytest.mark.parametrize("door", ["python", "mcp"])
def test_mkdir_refusal_does_not_disclose_home_or_scratch(listed, door):
    home = Path(os.environ["G6_HOME"])
    scratch = home / "research" / "scratch"
    scratch.parent.mkdir(parents=True)
    scratch.write_text("occupied", encoding="utf-8")
    reply = invoke(door, "echa_verify_ledger", {"ledger_jsonl": "bad"})
    refusal(reply, "echa_verify_ledger", "G6_E_RESEARCH_INPUT_INVALID")
    assert scratch.read_text(encoding="utf-8") == "occupied"
    wire = json.dumps(reply)
    while "\\\\" in wire:
        wire = wire.replace("\\\\", "\\")
    assert str(home) not in wire, "translated mkdir refusal discloses G6_HOME: " + wire
    assert str(scratch) not in wire, wire


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("stage", ["mkstemp", "fdopen", "write", "read", "unlink"])
def test_scratch_oserror_is_labelled_storage_refusal(listed, monkeypatch, door, stage):
    from g6.research import component
    text = invoke("python", "echa_example", {})["result"]["ledger_jsonl"]
    scratch = Path(os.environ["G6_HOME"]) / "research" / "scratch"
    def denied(*args, **kwargs):
        raise PermissionError(errno.EACCES, "review injected filesystem denial", str(scratch))
    # LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): stage ids kept; each fault moves to the per-run directory seam:
    # mkstemp -> run directory mkdir, fdopen -> stream open, write -> stream write, read -> ledger read inside the
    # run directory, unlink -> run directory deletion (shutil.rmtree).
    if stage == "mkstemp":
        real_mkdir = Path.mkdir
        def no_run(path, *args, **kwargs):
            if component._RUN_OWNER.fullmatch(path.name):
                return denied()
            return real_mkdir(path, *args, **kwargs)
        monkeypatch.setattr(Path, "mkdir", no_run)
    elif stage == "fdopen":
        monkeypatch.setattr(component, "open", denied, raising=False)
    elif stage == "write":
        real = open
        class Unwritable:
            def __init__(self, *args, **kwargs):
                self.stream = real(*args, **kwargs)
            def __enter__(self):
                self.stream.__enter__()
                return self
            def write(self, value):
                denied()
            def flush(self):
                return self.stream.flush()
            def close(self):
                return self.stream.close()
            def __exit__(self, *args):
                return self.stream.__exit__(*args)
        monkeypatch.setattr(component, "open", Unwritable, raising=False)
    elif stage == "read":
        real_read = Path.read_bytes
        def unreadable(path):
            return denied() if path.parent.parent == scratch else real_read(path)
        monkeypatch.setattr(Path, "read_bytes", unreadable)
    else:
        real_rmtree = component.shutil.rmtree
        def undeletable(path, *args, **kwargs):
            return denied() if Path(path).parent == scratch else real_rmtree(path, *args, **kwargs)
        monkeypatch.setattr(component.shutil, "rmtree", undeletable)
    # Fault injection is confined to one real OS boundary; dispatch is untouched.
    reply = invoke(door, "echa_verify_ledger", {"ledger_jsonl": text})
    refusal(reply, "echa_verify_ledger", "G6_E_RESEARCH_INPUT_INVALID")


@pytest.mark.skipif(os.name != "nt", reason="Windows read-only attribute semantics")
@pytest.mark.parametrize("door", ["python", "mcp"])
def test_real_readonly_scratch_cleanup_keeps_envelope(listed, monkeypatch, door):
    from g6.research.echa import Ledger
    text = invoke("python", "echa_example", {})["result"]["ledger_jsonl"]
    audit = Ledger.audit
    observed = []
    def readonly(path, **kwargs):
        result = audit(path, **kwargs)
        path.chmod(stat.S_IREAD)
        observed.append(path)
        return result
    monkeypatch.setattr(Ledger, "audit", readonly)
    try:
        reply = invoke(door, "echa_verify_ledger", {"ledger_jsonl": text})
        refusal(reply, "echa_verify_ledger", "G6_E_RESEARCH_INPUT_INVALID")
    finally:
        # Record evidence before restoring this test-created file's attribute.
        leftovers = [str(path) for path in observed if path.exists()]
        print("READONLY_SCRATCH_LEFT_BEHIND=", leftovers)
        for path in observed:
            if path.exists():
                path.chmod(stat.S_IWRITE | stat.S_IREAD)
                path.unlink()


@pytest.mark.parametrize("door", ["python", "mcp"])
def test_oversize_home_path_is_sanitized(listed, monkeypatch, door):
    home = Path(os.environ["G6_HOME"]) / ("x" * 260)
    monkeypatch.setenv("G6_HOME", str(home))
    reply = invoke(door, "echa_verify_ledger", {"ledger_jsonl": "bad"})
    refusal(reply, "echa_verify_ledger", "G6_E_RESEARCH_INPUT_INVALID")
    wire = json.dumps(reply)
    while "\\\\" in wire:
        wire = wire.replace("\\\\", "\\")
    # A long component can be truncated by the door, but its home prefix is private too.
    assert str(home.parent) not in wire, wire


def test_real_mcp_transport_storage_conflict(listed):
    from fastmcp import Client
    from mcp.types import Implementation
    from g6.core import cloud_consent
    from g6.mcp import build_server
    # Same non-interactive grant API as tests/core/test_model_default.py's cross-provider fallback test.
    source, provider = "component_data", "openai:codex"
    revision = cloud_consent.preview(source, provider)[1]
    assert cloud_consent._grant(source, provider, revision, "synthetic storage-conflict test") == "granted"
    scratch = Path(os.environ["G6_HOME"]) / "research" / "scratch"
    scratch.parent.mkdir(parents=True)
    scratch.write_text("occupied", encoding="utf-8")
    async def call():
        async with Client(build_server(), client_info=Implementation(name="codex", version="test")) as client:
            reply = await client.call_tool("g6_invoke", {
                "component": "research", "op": "echa_verify_ledger",
                "params_json": json.dumps({"ledger_jsonl": "bad", "request_id": "r3-request", "run_id": "r3-run"})})
            return json.loads(next(part.text for part in reply.content if part.type == "text"))
    reply = asyncio.run(call())
    refusal(reply, "echa_verify_ledger", "G6_E_RESEARCH_INPUT_INVALID")
