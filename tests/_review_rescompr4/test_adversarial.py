"""Review 4 probes. Production must come from run_review.py's named snapshot."""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def safety(monkeypatch, tmp_path):
    import g6
    assert Path(g6.__file__).resolve().is_relative_to(Path.cwd() / "src"), g6.__file__
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex-home"))
    monkeypatch.delenv("G6_ECHA_RESEARCH", raising=False)
    monkeypatch.delenv("G6_MISSION_BRIDGE", raising=False)


@pytest.fixture
def listed(monkeypatch):
    from g6.core import registry
    from g6.mcp import catalogue
    # The owner explicitly defers this certificate-bound listing.
    monkeypatch.setattr(registry, "_NOT_COMPONENTS", registry._NOT_COMPONENTS - {"research"})
    monkeypatch.setattr(registry, "_REGISTRY", None)
    shipped = catalogue.shipped
    monkeypatch.setattr(catalogue, "shipped", lambda: {**shipped(), "research": "g6.research"})
    return Path(os.environ["G6_HOME"])


def invoke(door, op, params):
    params = {**params, "request_id": "r4-request", "run_id": "r4-run"}
    if door == "mcp":
        from g6.mcp import invoke_reply
        return invoke_reply("research", op, json.dumps(params))
    import g6
    return g6.invoke("research", op, params)


def refusal(reply, op, code):
    assert reply["warning_card"]["code"] == code, reply
    assert not reply["ok"] and reply["completion_state"] == "blocked-escalated", reply
    for part in (reply, reply["result"]):
        assert part["warning_card"]["code"] == code, reply
        assert part["completion_state"] == "blocked-escalated", reply
        assert part["run_id"] == "r4-run" and part["evidence"], reply
    assert reply["result"]["label"] == "research" and reply["result"]["op"] == op, reply
    assert reply["result"]["request_id"] == "r4-request", reply


def storage_refusal(reply, op):
    refusal(reply, op, "G6_E_RESEARCH_INPUT_INVALID")
    assert reply["warning_card"]["message"].startswith("research scratch storage refused:"), reply


def strings(value, prefix="reply"):
    if isinstance(value, str):
        yield prefix, value
    elif isinstance(value, dict):
        for key, child in value.items():
            yield prefix + ".<key>", str(key)
            yield from strings(child, prefix + "." + str(key))
    elif isinstance(value, (list, tuple)):
        for i, child in enumerate(value):
            yield from strings(child, f"{prefix}[{i}]")


def private(reply):
    exposed = [(field, text) for field, text in strings(reply)
               if any(marker in text.casefold() for marker in ("rescompr4-private", "rescom~1"))]
    assert exposed == [], "PATH_DISCLOSURE=" + repr(exposed)


def example():
    return invoke("python", "echa_example", {})["result"]["ledger_jsonl"]


@pytest.mark.parametrize("door", ["python", "mcp"])
def test_refusal_when_home_lookup_fails(listed, monkeypatch, door):
    scratch = listed / "research" / "scratch"
    scratch.parent.mkdir(parents=True)
    scratch.write_text("occupied", encoding="utf-8")
    # A real pathlib failure, not a replacement mask function. G6_HOME remains absolute.
    for name in ("USERPROFILE", "HOMEDRIVE", "HOMEPATH", "HOME"):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(RuntimeError, match="home directory"):
        Path.home()
    reply = invoke(door, "echa_verify_ledger", {"ledger_jsonl": "bad"})
    storage_refusal(reply, "echa_verify_ledger")
    assert scratch.read_text(encoding="utf-8") == "occupied"


PATHS = [
    r"C:\rescompr4-private\secret.json",
    r"\\server\share\rescompr4-private\secret.json",
    r"\\?\C:\rescompr4-private\secret.json",
    r"\\?\UNC\server\share\rescompr4-private\secret.json",
    "C:/rescompr4-private/secret.json",
    "/rescompr4-private/secret.json",
    "../rescompr4-private/secret.json",
    "~/rescompr4-private/secret.json",
    r"C:\RESCOM~1\SECRET~1.JSO",
    r"C:rescompr4-private\secret.json",
]
PATH_IDS = ["drive", "UNC", "extended-drive", "extended-UNC", "forward-drive", "POSIX", "relative", "home",
            "short-name", "drive-relative"]


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("path", PATHS, ids=PATH_IDS)
def test_echoed_claim_id_is_private_on_refusal(listed, door, path):
    op = "echa_evaluate_claims"
    reply = invoke(door, op, {"ledger_jsonl": example(), "claim_ids": [path]})
    refusal(reply, op, "G6_E_RESEARCH_INPUT_INVALID")
    private(reply)
    assert not list(listed.rglob("*.jsonl"))


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("op", ["echa_verify_ledger", "echa_evaluate_claims", "echa_certificate_view"])
def test_nested_ledger_problems_are_private(listed, door, op):
    rows = [json.loads(line) for line in example().split("\n") if line.strip()]
    # Unknown outer keys are explicitly reported by the unchanged chain reader.
    rows[0]["C:/rescompr4-private/ledger-field"] = {"nested": "caller data"}
    text = "".join(json.dumps(row) + "\n" for row in rows)
    reply = invoke(door, op, {"ledger_jsonl": text, "certificate": {}, "artifact_sha256": "a" * 64})
    refusal(reply, op, "G6_E_RESEARCH_LEDGER_BROKEN")
    assert reply["result"]["problems"], reply
    private(reply)


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("path", PATHS, ids=PATH_IDS)
def test_pathrefused_path_spellings_are_private(listed, monkeypatch, door, path):
    from g6.core import storage
    fired = []

    def denied(*args, **kwargs):
        fired.append(args)
        raise storage.PathRefused("refused " + path)

    # LEAD NOTE 2026-12-09 (research-comp-fu repair 3, ruling 2): the component no longer calls state_path; the fault is
    # injected at the one storage seam it now calls (contained), and the hook must be seen to fire.
    monkeypatch.setattr(storage, "contained", denied)
    reply = invoke(door, "echa_verify_ledger", {"ledger_jsonl": "bad"})
    assert fired, "the injected storage refusal never fired"
    storage_refusal(reply, "echa_verify_ledger")
    private(reply)


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("detail", ["the device is busy", "retry: the device is busy", "read/write unavailable"])
def test_ordinary_pathrefused_text_is_safe(listed, monkeypatch, door, detail):
    from g6.core import storage
    fired = []

    def denied(*args, **kwargs):
        fired.append(args)
        raise storage.PathRefused(detail)

    # LEAD NOTE 2026-12-09 (research-comp-fu repair 3, ruling 2): the component no longer calls state_path; the fault is
    # injected at the one storage seam it now calls (contained), and the hook must be seen to fire.
    monkeypatch.setattr(storage, "contained", denied)
    reply = invoke(door, "echa_verify_ledger", {"ledger_jsonl": "bad"})
    assert fired, "the injected storage refusal never fired"
    storage_refusal(reply, "echa_verify_ledger")
    print("ORDINARY_DETAIL=", detail, "RETURNED=", reply["warning_card"]["message"])


class ReviewAbort(BaseException):
    """Exercise the KeyboardInterrupt cleanup path without interrupting pytest itself."""


# LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): retired (a): OwnedStream lock/exit state removed; the run finalizer closes and deletes once.
@pytest.mark.skip(reason="Retired by the crash-consistency ruling; see tests/research/RETIRED_fu3_repair2.md")
@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("stage", ["enter", "close", "write-abort", "write-cleanup", "close-cleanup"])
def test_stream_lifecycle(listed, monkeypatch, door, stage):
    from g6.research import component
    text = example()
    scratch = listed / "research" / "scratch"
    fdopen = component.os.fdopen
    unlink = Path.unlink
    observed = []

    class Stream:
        def __init__(self, fd, *args, **kwargs):
            self.inner = fdopen(fd, *args, **kwargs)
            observed.append(self.inner)

        def __enter__(self):
            if stage == "enter":
                # A failed real stream enter implies it is already closed.
                self.inner.close()
                raise OSError("enter denied")
            return self

        def write(self, value):
            self.inner.write(value[:30])
            if stage == "write-abort":
                raise ReviewAbort("cancel mid-write")
            if stage == "write-cleanup":
                raise OSError("write denied")
            return self.inner.write(value[30:])

        def __exit__(self, *args):
            self.inner.close()
            if stage in ("close", "close-cleanup"):
                raise OSError("close denied")

    def denied_cleanup(path, *args, **kwargs):
        if path.parent == scratch:
            raise OSError("cleanup denied")
        return unlink(path, *args, **kwargs)

    try:
        with monkeypatch.context() as fault:
            fault.setattr(component.os, "fdopen", Stream)
            if stage.endswith("cleanup"):
                fault.setattr(Path, "unlink", denied_cleanup)
            if stage == "write-abort":
                with pytest.raises(ReviewAbort):
                    invoke(door, "echa_verify_ledger", {"ledger_jsonl": text})
            else:
                reply = invoke(door, "echa_verify_ledger", {"ledger_jsonl": text})
                storage_refusal(reply, "echa_verify_ledger")
        assert all(stream.closed for stream in observed)
        leftovers = list(scratch.glob("*.jsonl"))
        assert len(leftovers) == (1 if stage.endswith("cleanup") else 0), leftovers
    finally:
        for stream in observed:
            stream.close()
        for path in scratch.glob("*.jsonl"):
            unlink(path)


# LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): retired as moot: per-run dir plus process exit; never close by number.
@pytest.mark.skip(reason="Retired by the crash-consistency ruling; see tests/research/RETIRED_fu3_repair2.md")
@pytest.mark.parametrize("door", ["python", "mcp"])
def test_fdopen_abort_closes_untransferred_descriptor(listed, monkeypatch, door):
    from g6.research import component
    text = example()
    scratch = listed / "research" / "scratch"
    descriptors = []
    def aborted(fd, *args, **kwargs):
        descriptors.append(fd)
        raise ReviewAbort("cancel before stream acquired descriptor")
    escaped = None
    reply = None
    with monkeypatch.context() as fault:
        fault.setattr(component.os, "fdopen", aborted)
        try:
            reply = invoke(door, "echa_verify_ledger", {"ledger_jsonl": text})
        except BaseException as exc:
            escaped = type(exc).__name__
    leaked = []
    for fd in descriptors:
        try:
            os.fstat(fd)
        except OSError:
            continue
        leaked.append(fd)
        os.close(fd)  # Always close our injected leak before asserting.
    leftovers = list(scratch.glob("*.jsonl"))
    print("FDOPEN_ABORT=", {"leaked": leaked, "leftovers": [str(p) for p in leftovers],
                            "escaped": escaped, "reply": reply})
    for path in leftovers:
        path.unlink()
    assert leaked == [], "untransferred fdopen descriptor left open after BaseException"
    assert leftovers == [], "scratch remains after cancellation despite no injected unlink fault"
    assert escaped == "ReviewAbort", "cleanup replaced cancellation"


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("op", ["echa_verify_ledger", "echa_evaluate_claims", "echa_certificate_view"])
def test_real_ledger_refusal_retains_its_code(listed, door, op):
    # All operations accept the outer shape, then see an authentic broken chain.
    rows = [json.loads(line) for line in example().split("\n") if line.strip()]
    rows[0]["entry_sha256"] = "0" * 64
    text = "".join(json.dumps(row) + "\n" for row in rows)
    reply = invoke(door, op, {"ledger_jsonl": text, "certificate": {}, "artifact_sha256": "a" * 64})
    refusal(reply, op, "G6_E_RESEARCH_LEDGER_BROKEN")
    assert not list(listed.rglob("*.jsonl"))


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("op", ["echa_verify_ledger", "echa_evaluate_claims", "echa_certificate_view"])
@pytest.mark.parametrize("stage", ["open", "read"])
def test_reader_file_operations_are_storage_refusals(listed, monkeypatch, door, op, stage):
    text = example()
    scratch = listed / "research" / "scratch"
    real_open = Path.open
    handles = []

    class Unreadable:
        def __init__(self, stream):
            self.stream = stream
            handles.append(stream)

        def __enter__(self):
            return self

        def read(self, *args, **kwargs):
            raise PermissionError("read denied C:/rescompr4-private/input")

        def __exit__(self, *args):
            return self.stream.__exit__(*args)

    def opened(path, *args, **kwargs):
        # LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): the ledger now sits inside its per-run directory under scratch.
        if path.parent.parent == scratch:
            if stage == "open":
                raise PermissionError("open denied C:/rescompr4-private/input")
            return Unreadable(real_open(path, *args, **kwargs))
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", opened)
    reply = invoke(door, op, {"ledger_jsonl": text, "certificate": {}, "artifact_sha256": "a" * 64})
    storage_refusal(reply, op)
    private(reply)
    assert all(stream.closed for stream in handles)
    assert not list(scratch.glob("*/*.jsonl"))  # LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): look in run dirs.


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("error", [OSError, ValueError])
def test_masker_expected_failure_has_safe_fallback(listed, monkeypatch, door, error):
    from g6.context import redact
    scratch = listed / "research" / "scratch"
    scratch.parent.mkdir(parents=True)
    scratch.write_text("occupied", encoding="utf-8")
    def broken(text):
        raise error("masker failed C:/rescompr4-private/input")
    monkeypatch.setattr(redact, "mask_paths", broken)
    reply = invoke(door, "echa_verify_ledger", {"ledger_jsonl": "bad"})
    storage_refusal(reply, "echa_verify_ledger")
    private(reply)


@pytest.mark.parametrize("door", ["python", "mcp"])
def test_cleanup_refusal_supersedes_real_ledger_refusal(listed, monkeypatch, caplog, door):
    text = "not JSON"
    scratch = listed / "research" / "scratch"
    from g6.research import component  # LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): run-directory deletion seam.
    real_rmtree = component.shutil.rmtree
    # LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): deny the per-run directory deletion, not a flat-file unlink.
    def denied(path, *args, **kwargs):
        if Path(path).parent == scratch:
            raise PermissionError("cleanup refused C:/rescompr4-private/input")
        return real_rmtree(path, *args, **kwargs)
    try:
        with monkeypatch.context() as fault:
            fault.setattr(component.shutil, "rmtree", denied)  # LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): new seam.
            reply = invoke(door, "echa_verify_ledger", {"ledger_jsonl": text})
        # LEAD NOTE 2026-12-09 (rescomp-fu2 repair 1, item 2): the original exception now propagates and cleanup
        # failure is secondary. The reply keeps the ORIGINAL G6_E_RESEARCH_LEDGER_BROKEN (was: the cleanup storage
        # refusal, G6_E_RESEARCH_INPUT_INVALID); the cleanup failure is carried as a coded, path-free warning
        # G6_E_RESEARCH_CLEANUP_FAILED, never as INPUT_INVALID.
        refusal(reply, "echa_verify_ledger", "G6_E_RESEARCH_LEDGER_BROKEN")
        cleanup = [record for record in caplog.records
                   if record.name == "g6.research.component" and getattr(record, "code", None) is not None]
        assert any(record.levelname == "WARNING" and record.code == "G6_E_RESEARCH_CLEANUP_FAILED"
                   and record.getMessage().startswith("G6_E_RESEARCH_CLEANUP_FAILED:") for record in cleanup), cleanup
        assert all(record.code != "G6_E_RESEARCH_INPUT_INVALID" for record in cleanup), cleanup
        private({"warnings": [record.getMessage() for record in cleanup]})
        private(reply)
        assert len(list(scratch.glob("*/*.jsonl"))) == 1  # LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): in run dirs.
    finally:
        for path in scratch.glob("*/*.jsonl"):
            real_rmtree(path.parent)  # LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): remove the kept run directory.


@pytest.mark.parametrize("door", ["python", "mcp"])
def test_dispatch_oserror_is_not_storage_refusal(listed, monkeypatch, door):
    from g6.research import component
    def defect(data):
        raise OSError("dispatch defect has no scratch operation")
    monkeypatch.setitem(component._RUN, "echa_verify_ledger", defect)
    if door == "python":
        with pytest.raises(OSError, match="dispatch defect"):
            invoke(door, "echa_verify_ledger", {"ledger_jsonl": "bad"})
    else:
        reply = invoke(door, "echa_verify_ledger", {"ledger_jsonl": "bad"})
        assert reply["warning_card"]["code"] == "G6_E_INVOKE_FAILED", reply


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("op", ["echa_verify_ledger", "echa_evaluate_claims"])
@pytest.mark.parametrize("ending", ["LF", "CRLF", "CR-tail", "no-final-LF", "blanks", "CR-only"])
def test_lf_reader_and_screen_agree(listed, door, op, ending):
    from g6.research.echa import Ledger
    text = example()
    if ending == "CRLF":
        text = text.replace("\n", "\r\n")
    elif ending == "CR-tail":
        text = text.rstrip("\n") + "\r"
    elif ending == "no-final-LF":
        text = text.rstrip("\n")
    elif ending == "blanks":
        text = "\r\n \t\n" + text.replace("\n", "\n\r\n \t\n")
    elif ending == "CR-only":
        text = text.replace("\n", "\r")
    control = listed.parent / "reader-control.jsonl"
    control.write_bytes(text.encode("utf-8"))
    problems = Ledger.audit(control)
    reply = invoke(door, op, {"ledger_jsonl": text})
    if ending == "CR-only":
        assert problems, "the direct reader must refuse a multi-record CR-only file"
        refusal(reply, op, "G6_E_RESEARCH_LEDGER_BROKEN")
    else:
        assert problems == (), problems
        assert reply["ok"] is True, reply
    assert not list(listed.rglob("*.jsonl"))


def test_real_mcp_transport_storage_conflict(listed):
    from fastmcp import Client
    from mcp.types import Implementation
    from g6.core import cloud_consent
    from g6.mcp import build_server
    # Same non-interactive grant API as tests/core/test_model_default.py's cross-provider fallback test.
    source, provider = "component_data", "openai:codex"
    revision = cloud_consent.preview(source, provider)[1]
    assert cloud_consent._grant(source, provider, revision, "synthetic storage-conflict test") == "granted"
    scratch = listed / "research" / "scratch"
    scratch.parent.mkdir(parents=True)
    scratch.write_text("occupied", encoding="utf-8")
    async def call():
        async with Client(build_server(), client_info=Implementation(name="codex", version="test")) as client:
            reply = await client.call_tool("g6_invoke", {
                "component": "research", "op": "echa_verify_ledger",
                "params_json": json.dumps({"ledger_jsonl": "bad", "request_id": "r4-request", "run_id": "r4-run"})})
            return json.loads(next(part.text for part in reply.content if part.type == "text"))
    reply = asyncio.run(call())
    storage_refusal(reply, "echa_verify_ledger")
