"""Last follow-up review: independent probes against named production snapshots."""
from __future__ import annotations

import ast
import asyncio
import inspect
import json
import os
from pathlib import Path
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
    params = {"request_id": "fu4-request", "run_id": "fu4-run", **params}
    if door == "mcp":
        from g6.mcp import invoke_reply
        return invoke_reply("research", op, json.dumps(params))
    import g6
    return g6.invoke("research", op, params)


def view(door, detail, **extra):
    certificate = {"artifact_sha": "a" * 64, "mission_sha": "b" * 64, "standard_sha": "c" * 64,
                   "checks": [], "gaps": [], "receipts": [], "predicates": [],
                   "state": "qualified-draft", "unresolved": [["detail", detail]]}
    return invoke(door, "echa_certificate_view", {"certificate": certificate,
                  "artifact_sha256": "a" * 64, **extra})


def storage_refusal(reply):
    for part in (reply, reply["result"]):
        assert part["completion_state"] == "blocked-escalated", reply
        assert part["warning_card"]["code"] == "G6_E_RESEARCH_INPUT_INVALID", reply
        assert part["warning_card"]["message"].startswith("research scratch storage refused:"), reply
    assert "fu4-private" not in json.dumps(reply)


OPS = ["echa_verify_ledger", "echa_evaluate_claims", "echa_certificate_view"]
PARAMS = {"ledger_jsonl": '{"kind":"probe","body":{}}\n',
          "certificate": {}, "artifact_sha256": "a" * 64}


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("op", OPS)
@pytest.mark.parametrize("source", ["environment", "default-home"])
# LEAD NOTE 2026-12-09 (rescomp-fu2 repair 1, item 3): a local extended drive home (\\?\C:\...) is now ACCEPTED,
# so the old "extended" case moved to test_local_extended_home_is_accepted below. The extended prefix stays covered
# here by the forms still refused before any native call: extended UNC and an extended device root.
@pytest.mark.parametrize("raw_home", [r"\\review.invalid\share\fu4-private", "//review.invalid/share/fu4-private",
                                    r"\\?\UNC\review.invalid\share\fu4-private",
                                    r"\\?\GLOBALROOT\Device\fu4-private", r"\\.\pipe\fu4-private"],
                         ids=["unc", "unc-forward", "extended-unc", "extended-device", "device-pipe"])
def test_nonlocal_home_refused_before_native_resolution(listed, monkeypatch, door, op, source, raw_home):
    """Stop at the last Python boundary, before Windows could open a share/device.

    No network/device is contacted. Resolving a prohibited root is itself the
    observation; OSError models the refusal a real resolver might return later.
    """
    from g6.core import llm
    from g6.research import component
    if os.name != "nt":
        pytest.skip("Windows network/device path semantics")
    assert Path(raw_home).is_absolute()
    resolves, allocations = [], []
    real_resolve = Path.resolve

    def resolve(path, *args, **kwargs):
        if str(path).startswith(("\\\\", "//")):
            resolves.append(str(path))
            raise OSError("review stopped native network/device resolution")
        return real_resolve(path, *args, **kwargs)

    real_mkdir = Path.mkdir  # LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): per-run directory allocation seam.

    # LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): the allocation sentinel sits on the per-run directory, not mkstemp.
    def allocate(path, *args, **kwargs):
        if component._RUN_OWNER.fullmatch(path.name):
            allocations.append(str(path))
            raise AssertionError("unsafe home reached scratch allocation")
        return real_mkdir(path, *args, **kwargs)

    monkeypatch.setattr(llm, "provider_from_env", lambda: llm.NoModel())
    if source == "environment":
        monkeypatch.setenv("G6_HOME", raw_home)
    else:
        monkeypatch.delenv("G6_HOME")
        monkeypatch.setattr(Path, "home", classmethod(lambda cls: Path(raw_home)))
    monkeypatch.setattr(Path, "resolve", resolve)
    monkeypatch.setattr(Path, "mkdir", allocate)  # LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): new seam.
    reply = invoke(door, op, PARAMS)
    storage_refusal(reply)
    assert not allocations
    assert not resolves, f"prohibited home passed to native resolver: {resolves!r}"


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("op", OPS)
@pytest.mark.parametrize("source", ["environment", "default-home"])
def test_local_extended_home_is_accepted(listed, monkeypatch, door, op, source):
    """The restated "extended" cases of test_nonlocal_home_refused_before_native_resolution."""
    # LEAD NOTE 2026-12-09 (rescomp-fu2 repair 1, item 3): was "extended" (\\?\C:\fu4-private) asserted refused.
    # The ruling accepts a local extended drive home: the operation proceeds with that home, spelled as its local
    # drive path, and no extended/UNC spelling reaches the native resolver. The home is this test's own temporary
    # folder in extended spelling, so nothing is written outside it.
    from g6.core import llm
    from g6.research import component
    if os.name != "nt":
        pytest.skip("Windows extended path semantics")
    raw_home = "\\\\?\\" + str(listed)
    local = listed if source == "environment" else listed / ".g6"
    assert Path(raw_home).is_absolute()
    resolves, allocations = [], []
    # LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): per-run directory allocation seam replaces mkstemp.
    real_resolve, real_mkdir = Path.resolve, Path.mkdir

    def resolve(path, *args, **kwargs):
        if str(path).startswith(("\\\\", "//")):
            resolves.append(str(path))
            raise OSError("review stopped native network/device resolution")
        return real_resolve(path, *args, **kwargs)

    # LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): record the folder a run directory is allocated in, as mkstemp's dir.
    def allocate(path, *args, **kwargs):
        if component._RUN_OWNER.fullmatch(path.name):
            allocations.append(Path(path.parent))
        return real_mkdir(path, *args, **kwargs)

    monkeypatch.setattr(llm, "provider_from_env", lambda: llm.NoModel())
    if source == "environment":
        monkeypatch.setenv("G6_HOME", raw_home)
    else:
        monkeypatch.delenv("G6_HOME")
        monkeypatch.setattr(Path, "home", classmethod(lambda cls: Path(raw_home)))
    monkeypatch.setattr(Path, "resolve", resolve)
    monkeypatch.setattr(Path, "mkdir", allocate)  # LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): new seam.
    reply = invoke(door, op, PARAMS)
    assert not resolves, f"extended home passed to native resolver: {resolves!r}"
    assert allocations == [local / "research" / "scratch"], allocations
    for part in (reply, reply["result"]):
        message = str((part.get("warning_card") or {}).get("message", ""))
        assert not message.startswith("research scratch storage refused:"), reply
    assert reply["result"]["op"] == op, reply
    assert not list(local.rglob("*.jsonl"))


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("route", ["value", "key", "json-json"])
@pytest.mark.parametrize("raw", [r"\\srv\share\fu4-private", r"\\?\C:\fu4-private",
                                r"\\.\pipe\fu4-private", r"\??\C:\fu4-private",
                                "C:fu4-private", r"C:\FU4PRI~1\SECRET~1"])
@pytest.mark.parametrize("rounds", [0, 1, 7, 8, 9])
def test_alternating_encoding_depths_are_withheld(listed, door, route, raw, rounds):
    fragments = []
    for i, char in enumerate(raw):
        encoded = char
        for _ in range(rounds + i % 3):
            encoded = quote(encoded, safe="")
        fragments.append(encoded)
    field = "observation%2541 " + "".join(fragments)
    detail = {field: "evidence"} if route == "key" else field
    if route == "json-json":
        detail = json.dumps(json.dumps({"observed": field}))
    reply = view(door, detail)
    assert reply["ok"], reply
    actual = reply["result"]["view"]["unresolved"][0][1]
    assert "observation" not in json.dumps(actual), actual
    rendered = json.dumps(reply).casefold()
    for _ in range(24):
        rendered = unquote(rendered)
    assert "fu4-private" not in rendered and "fu4pri~1" not in rendered


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("rounds", [6, 7, 8, 9])
def test_cap_retains_original_or_withholds_unfinished(listed, door, rounds):
    field = "%41"
    for _ in range(rounds - 1):
        field = quote(field, safe="")
    reply = view(door, field)
    actual = reply["result"]["view"]["unresolved"][0][1]
    assert actual == (field if rounds < 8 else "[withheld: possible private path]")


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("size", [99_999, 100_000, 100_001])
def test_exact_field_cap_preserves_benign_bytes(listed, door, size):
    field = "A" * (size - 3) + "%41"
    actual = view(door, field)["result"]["view"]["unresolved"][0][1]
    assert actual == (field if size <= 100_000 else "[withheld: possible private path]")


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("field", ["%FF%FE%80", "observed%00literal", "%2522%22", "%2G%", "95%25",
                                  "observed%2541", "%E2%98%83", "observed\u2603"])
def test_path_free_bytes_and_identifiers_retained(listed, door, field):
    # Avoid the already held slash/backslash-prose limit: JSON's ASCII unicode
    # escape introduces a backslash even though the decoded Unicode is benign.
    serialized = json.dumps({"nested": field}, ensure_ascii=False)
    reply = view(door, {field: [field, serialized]}, request_id=field, run_id=field)
    assert reply["ok"], reply
    assert reply["result"]["view"]["unresolved"][0][1] == {field: [field, serialized]}
    assert reply["result"]["request_id"] == field
    assert reply["result"]["run_id"] == field


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("op", OPS)
@pytest.mark.parametrize("fault", [FileNotFoundError, PermissionError, NotADirectoryError, UnicodeError, ValueError])
def test_actual_contained_resolution_faults_have_stable_code(listed, monkeypatch, door, op, fault):
    from g6.core import llm
    real_resolve = Path.resolve
    fired = []

    def resolve(path, *args, **kwargs):
        if path == listed:
            fired.append(True)
            raise fault("cannot resolve C:/fu4-private/home")
        return real_resolve(path, *args, **kwargs)

    monkeypatch.setattr(llm, "provider_from_env", lambda: llm.NoModel())
    monkeypatch.setattr(Path, "resolve", resolve)
    reply = invoke(door, op, PARAMS)
    assert fired
    storage_refusal(reply)


ABORTS = [KeyboardInterrupt, SystemExit, GeneratorExit, asyncio.CancelledError]


# LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): retired (a): marker/retry completion replaced by dead-owner crash recovery.
@pytest.mark.skip(reason="Retired by the crash-consistency ruling; see tests/research/RETIRED_fu3_repair2.md")
@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("boundary", ["fdopen", "enter", "write", "reader", "unlink"])
@pytest.mark.parametrize("abort_type", ABORTS)
def test_cancellation_at_other_io_boundaries(listed, monkeypatch, caplog, door, boundary, abort_type):
    """Independent controls; the known helper-before/after-exit findings are excluded."""
    from g6.research import component
    real_fdopen, real_unlink = os.fdopen, Path.unlink
    streams, exits, fired = [], [], []
    abort = abort_type("cancel at " + boundary)

    def interrupt(where):
        if boundary == where and not fired:
            fired.append(where)
            raise abort

    class Stream:
        def __init__(self, stream):
            self.stream = stream

        def __enter__(self):
            interrupt("enter")
            self.stream.__enter__()
            return self

        def write(self, value):
            self.stream.write(value)
            interrupt("write")

        def __exit__(self, *exc):
            exits.append(exc)
            return self.stream.__exit__(*exc)

    def fdopen(fd, *args, **kwargs):
        interrupt("fdopen")
        stream = Stream(real_fdopen(fd, *args, **kwargs))
        streams.append(stream)
        return stream

    def validate(text):
        interrupt("reader")

    def unlink(path, *args, **kwargs):
        if path.suffix == ".jsonl":
            interrupt("unlink")
        return real_unlink(path, *args, **kwargs)

    escaped = None
    with monkeypatch.context() as fault:
        fault.setattr(component.os, "fdopen", fdopen)
        fault.setattr(component, "_validate_echa_records", validate)
        fault.setattr(Path, "unlink", unlink)
        try:
            invoke(door, "echa_verify_ledger", PARAMS)
        except BaseException as exc:
            escaped = exc
    leftovers = list(listed.rglob("*.jsonl"))
    closed = [item.stream.closed for item in streams]
    for item in streams:
        item.stream.close()
    for path in leftovers:
        real_unlink(path)
    assert fired == [boundary]
    assert escaped is abort
    assert all(closed)
    assert len(exits) == int(boundary != "fdopen")
    # LEAD NOTE 2026-12-09 (rescomp-fu2 repair 1, item 4): cleanup now finishes removal before re-raising a
    # cancellation at the unlink boundary, so 0 scratch files are left (was: exactly 1 for "unlink"); the original
    # abort still propagates (above), and the interrupted unlink is REPORTED with the coded
    # G6_E_RESEARCH_CLEANUP_FAILED warning or note.
    assert len(leftovers) == 0
    if boundary == "unlink":
        code = "G6_E_RESEARCH_CLEANUP_FAILED"
        warned = any(getattr(record, "code", None) == code and record.getMessage().startswith(code + ":")
                     for record in caplog.records if record.name == "g6.research.component")
        noted = any(note.startswith(code + ":") for note in getattr(escaped, "__notes__", []))
        assert warned or noted, "interrupted scratch unlink was not reported"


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


def test_g6_invoke_handler_signature():
    """The runner archives source; this pin records the public wrapper's shape."""
    from g6.mcp import invoke_reply
    assert list(inspect.signature(invoke_reply).parameters) == [
        "component", "op", "params_json", "registry", "allow_sensitive"]
