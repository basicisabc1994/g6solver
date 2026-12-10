"""Follow-up adversarial review 2: new tests against archived production only."""
from __future__ import annotations

import ast
import json
import os
from pathlib import Path
import sys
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
    params = {"request_id": "fu2-request", "run_id": "fu2-run", **params}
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


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("text", ["observed%20literal", "confidence=95%25", "label%41", "octet=%FF"])
@pytest.mark.parametrize("route", ["value", "key", "serialized"])
def test_benign_percent_evidence_is_not_rewritten(listed, door, text, route):
    detail = {text: "evidence"} if route == "key" else text
    if route == "serialized":
        detail = json.dumps({"observed": text})
    reply = view(door, detail)
    assert reply["ok"], reply
    actual = reply["result"]["view"]["unresolved"][0][1]
    assert actual == detail, "path-free evidence was changed: " + repr(actual)


@pytest.mark.parametrize("door", ["python", "mcp"])
def test_percent_quote_does_not_break_serialized_json(listed, door):
    detail = json.dumps({"observed": "literal%22quote"})
    reply = view(door, detail)
    assert reply["ok"], reply
    actual = reply["result"]["view"]["unresolved"][0][1]
    assert json.loads(actual) == json.loads(detail), actual


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("fault", [TypeError, AttributeError])
@pytest.mark.parametrize("op", ["echa_verify_ledger", "echa_evaluate_claims", "echa_certificate_view"])
def test_home_fault_cannot_break_research_storage_refusal(listed, monkeypatch, door, fault, op):
    scratch = listed / "research/scratch"
    scratch.parent.mkdir(parents=True)
    scratch.write_text("occupied", encoding="utf-8")

    def unavailable(cls):
        raise fault("home lookup failed C:/fu2-private/home")

    # G6_HOME stays absolute: this is after research dispatch, not the held door lookup.
    monkeypatch.setattr(Path, "home", classmethod(unavailable))
    reply = invoke(door, op, {"ledger_jsonl": "bad", "certificate": {}, "artifact_sha256": "a" * 64})
    assert reply["warning_card"]["code"] == "G6_E_RESEARCH_INPUT_INVALID", reply
    assert reply["warning_card"]["message"].startswith("research scratch storage refused:"), reply
    assert "fu2-private" not in json.dumps(reply)
    assert scratch.read_text(encoding="utf-8") == "occupied"


# LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): retired (a): marker/retry completion replaced by dead-owner crash recovery.
@pytest.mark.skip(reason="Retired by the crash-consistency ruling; see tests/research/RETIRED_fu3_repair2.md")
@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("abort_type", [KeyboardInterrupt, SystemExit, GeneratorExit])
def test_cancel_after_stream_close_runs_exit_once(listed, monkeypatch, door, abort_type):
    from g6.research import component
    real_fdopen = os.fdopen
    ledger_code = component._ledger_file.__wrapped__.__code__
    streams, exits = [], []
    abort = abort_type("cancel after stream close")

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
            if not frame.f_locals.get("stream_closed", False):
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
    assert escaped is abort
    assert streams and all(item.stream.closed for item in streams)
    assert not list((listed / "research/scratch").glob("*.jsonl"))
    assert len(exits) == 1, "stream cleanup ran twice: " + repr(exits)


PATHS = [r"\\server\share\fu2-private\secret", r"\\?\C:\fu2-private\secret",
         r"\\.\C:\fu2-private\secret", r"\??\C:\fu2-private\secret",
         r"C:\FU2PRI~1\SECRET~1", "file:///C:/fu2-private/secret", "../fu2-private/secret"]


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("path", PATHS, ids=["UNC", "extended", "device", "NT", "short", "file-uri", "relative"])
@pytest.mark.parametrize("rounds", [0, 1, 2, 7, 8, 9, 16])
@pytest.mark.parametrize("route", ["value", "key", "serialized"])
def test_path_decoding_and_cap_fail_closed(listed, door, path, rounds, route):
    for _ in range(rounds):
        path = quote(path, safe="")
    detail = {path: "evidence"} if route == "key" else path
    if route == "serialized":
        detail = json.dumps(json.dumps({"value": path}))
    reply = view(door, detail)
    assert reply["ok"], reply
    for field in strings(reply):
        for _ in range(25):
            field = unquote(field)
        assert "fu2-private" not in field.casefold() and "fu2pri~1" not in field.casefold(), field


@pytest.mark.parametrize("door", ["python", "mcp"])
def test_masked_keys_reserve_suffix_namespace(listed, door):
    mask = "[withheld: possible private path]"
    detail = {"C:/fu2-private/a": "first", "C:/fu2-private/b": "second", mask: "third"}
    detail.update({f"{mask}#0" + (f":{i}" if i else ""): f"reserved-{i}" for i in range(30)})
    detail.update({"%41": "encoded", "A#33": "reserved-decoded", "A": "original"})
    reply = view(door, detail)
    assert reply["ok"], reply
    actual = reply["result"]["view"]["unresolved"][0][1]
    assert len(actual) == len(detail)
    assert set(actual.values()) == set(detail.values())
    assert actual == view(door, detail)["result"]["view"]["unresolved"][0][1]
    assert "fu2-private" not in json.dumps(reply)


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("depth", [63, 64, 65, 240, 2000])
def test_depth_caps_keep_private_leaf_and_valid_envelope(listed, door, depth):
    detail = "C:/fu2-private/deep"
    for _ in range(depth):
        detail = [detail]
    reply = view(door, detail)
    assert reply["warning_card"]["code"] != "G6_E_INVOKE_FAILED", reply
    assert reply["completion_state"] in ("qualified-draft", "blocked-escalated"), reply
    assert "fu2-private" not in json.dumps(reply)


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("size", [99_999, 100_000, 100_001])
def test_field_cap_boundary(listed, door, size):
    detail = "x" * size
    reply = view(door, detail)
    assert reply["ok"], reply
    actual = reply["result"]["view"]["unresolved"][0][1]
    if size <= 100_000:
        assert actual == detail
    else:
        assert actual == "[withheld: possible private path]"


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("kind", ["list", "dict", "text"])
def test_total_size_caps_withhold_without_invocation_failure(listed, door, kind):
    if kind == "list":
        detail = ["ordinary evidence"] * 100_001
    elif kind == "dict":
        detail = {str(i): "ordinary evidence" for i in range(50_001)}
    else:
        detail = ["x" * 90_000] * 24
    reply = view(door, detail)
    assert reply["warning_card"]["code"] != "G6_E_INVOKE_FAILED", reply
    actual = reply["result"]["view"]["unresolved"][0][1]
    assert "[withheld: possible private path]" in list(strings(actual))
    assert len(json.dumps(reply)) < 4_100_000


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("path", ["C%253A%2ffu2-private%255csecret", "file:%2F%252f%2FC:%255cfu2-private%5csecret",
                                 "%255c%5cserver%255cshare%5Cfu2-private%255csecret",
                                 "C%3A%2ffu2-private%255Csecret"])
def test_mixed_path_encodings_do_not_escape(listed, door, path):
    reply = view(door, {path: json.dumps({"detail": path})})
    assert reply["ok"], reply
    for field in strings(reply):
        for _ in range(12):
            field = unquote(field)
        assert "fu2-private" not in field.casefold(), field


@pytest.mark.parametrize("op", ["echa_verify_ledger", "echa_evaluate_claims", "echa_certificate_view"])
@pytest.mark.parametrize("home", ["", "relative-home"])
def test_real_relative_userprofile_is_component_storage_refusal(listed, monkeypatch, op, home):
    from g6.research.component import ResearchBlock, ResearchInput
    monkeypatch.delenv("G6_HOME")
    monkeypatch.setenv("USERPROFILE", home)
    monkeypatch.setenv("HOME", home)
    monkeypatch.delenv("HOMEDRIVE", raising=False)
    monkeypatch.delenv("HOMEPATH", raising=False)
    answer = ResearchBlock().infer(ResearchInput(
        op=op, ledger_jsonl="bad", certificate={}, artifact_sha256="a" * 64)).value
    assert answer["completion_state"] == "blocked-escalated", answer
    assert answer["warning_card"]["code"] == "G6_E_RESEARCH_INPUT_INVALID", answer
    assert answer["warning_card"]["message"].startswith("research scratch storage refused:"), answer


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("second", ["relative", "empty", "none", "oserror"])
def test_home_guard_checks_the_home_storage_actually_uses(listed, monkeypatch, door, second):
    from g6.core import llm, storage
    from g6.research import component
    if not hasattr(component, "_scratch_folder"):
        pytest.skip("base has no separate home-validation lookup; this inter-lookup boundary is new")
    lookups = []
    allocations = []
    real_mkdir = Path.mkdir  # LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): per-run directory allocation seam.

    # LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): observe the per-run directory allocation instead of mkstemp.
    def allocate(path, *args, **kwargs):
        if component._RUN_OWNER.fullmatch(path.name):
            allocations.append(Path(path))
        return real_mkdir(path, *args, **kwargs)

    def changing_home():
        lookups.append(second)
        if len(lookups) == 1:
            return listed
        if second == "none":
            return None
        if second == "oserror":
            raise OSError("home lookup failed C:/fu2-private/home")
        return Path("relative-home" if second == "relative" else "")

    # Isolate the research-side double lookup from the explicitly held provider lookup.
    monkeypatch.setattr(llm, "provider_from_env", lambda: llm.NoModel())
    monkeypatch.delenv("G6_HOME")
    monkeypatch.setattr(storage, "g6_home", changing_home)
    monkeypatch.setattr(Path, "mkdir", allocate)  # LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): new seam.
    reply = invoke(door, "echa_verify_ledger", {"ledger_jsonl": "bad"})
    # LEAD NOTE 2026-12-09 (research-comp-fu repair 3, ruling 2): storage uses the one home object it checked, so there is
    # exactly one lookup and any allocation is only under that checked root (no second reading exists to refuse).
    assert len(lookups) == 1, "storage must use the one home lookup it checked"
    print("HOME_GUARD", {"lookups": len(lookups), "allocated_outside_checked_home":
                         [not path.is_relative_to(listed) for path in allocations]})
    assert all(path.is_relative_to(listed) for path in allocations), "scratch was allocated outside the checked home"
    assert "fu2-private" not in json.dumps(reply)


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
