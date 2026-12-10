# SPDX-License-Identifier: Apache-2.0
"""Follow-up repair 1: private envelopes and cancellation-safe scratch ownership.

MCP cases use invoke_reply, the synchronous handler behind g6_invoke. They do
not open a transport. Ordinary mkdir fixtures keep all state in the worktree.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from uuid import uuid4

import pytest


PATHS = [
    r"C:\fu-r1-private\secret.json",
    r"\\server\share\fu-r1-private\secret.json",
    r"\\?\C:\fu-r1-private\secret.json",
    r"\\?\UNC\server\share\fu-r1-private\secret.json",
    "C:/fu-r1-private/secret.json",
    "/fu-r1-private/secret.json",
    "../fu-r1-private/secret.json",
    "~/fu-r1-private/secret.json",
    r"C:\FUR1PR~1\SECRET~1.JSO",
    r"C:fu-r1-private\secret.json",
]
PATH_IDS = ["drive", "UNC", "extended-drive", "extended-UNC", "forward-drive", "POSIX", "relative", "home",
            "short-name", "drive-relative"]


@pytest.fixture
def listed(monkeypatch):
    from g6.core import registry
    from g6.mcp import catalogue

    # The certificate-bound listing is still deferred; use the reviewers' model.
    monkeypatch.setattr(registry, "_NOT_COMPONENTS", registry._NOT_COMPONENTS - {"research"})
    monkeypatch.setattr(registry, "_REGISTRY", None)
    shipped = catalogue.shipped
    monkeypatch.setattr(catalogue, "shipped", lambda: {**shipped(), "research": "g6.research"})
    home = Path(__file__).resolve().parents[2] / ".build" / "tmp" / ("fu-r1-" + uuid4().hex)
    home.mkdir(parents=True)
    monkeypatch.setenv("G6_HOME", str(home))
    monkeypatch.delenv("G6_ECHA_RESEARCH", raising=False)
    monkeypatch.delenv("G6_MISSION_BRIDGE", raising=False)
    yield home
    scratch = home / "research" / "scratch"
    if scratch.is_dir():
        for path in scratch.glob("*.jsonl"):
            path.unlink()


def invoke(door, op, params):
    params = {**params, "request_id": "fu-r1-request", "run_id": "fu-r1-run"}
    if door == "mcp":
        from g6.mcp import invoke_reply

        return invoke_reply("research", op, json.dumps(params))
    import g6

    return g6.invoke("research", op, params)


def refusal(reply, op, code):
    assert reply["ok"] is False, reply
    for answer in (reply, reply["result"]):
        assert answer["completion_state"] == "blocked-escalated", reply
        assert answer["warning_card"]["code"] == code, reply
        assert answer["run_id"] == "fu-r1-run" and answer["evidence"], reply
    assert reply["result"]["op"] == op and reply["result"]["label"] == "research", reply


def strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, child in value.items():
            yield from strings(key)
            yield from strings(child)
    elif isinstance(value, (list, tuple)):
        for child in value:
            yield from strings(child)


def private(reply):
    for text in strings(reply):
        assert not any(marker in text.casefold() for marker in ("fu-r1-private", "fur1pr~1")), text


def example():
    return invoke("python", "echa_example", {})["result"]["ledger_jsonl"]


@pytest.mark.parametrize("door", ["python", "mcp"])
def test_home_lookup_failure_keeps_storage_refusal(listed, monkeypatch, door):
    scratch = listed / "research" / "scratch"
    scratch.parent.mkdir(parents=True)
    scratch.write_text("occupied", encoding="utf-8")
    for name in ("USERPROFILE", "HOMEDRIVE", "HOMEPATH", "HOME"):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(RuntimeError, match="home directory"):
        Path.home()
    reply = invoke(door, "echa_verify_ledger", {"ledger_jsonl": "bad"})
    refusal(reply, "echa_verify_ledger", "G6_E_RESEARCH_INPUT_INVALID")
    assert reply["warning_card"]["message"].startswith("research scratch storage refused:"), reply
    assert scratch.read_text(encoding="utf-8") == "occupied"


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("path", PATHS, ids=PATH_IDS)
def test_missing_claim_paths_are_private_in_every_field(listed, door, path):
    reply = invoke(door, "echa_evaluate_claims", {"ledger_jsonl": example(), "claim_ids": [path]})
    refusal(reply, "echa_evaluate_claims", "G6_E_RESEARCH_INPUT_INVALID")
    private(reply)
    assert not list((listed / "research" / "scratch").glob("*.jsonl"))


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("path", PATHS, ids=PATH_IDS)
@pytest.mark.parametrize("op", ["echa_verify_ledger", "echa_evaluate_claims", "echa_certificate_view"])
def test_ledger_key_paths_are_private_in_nested_problems(listed, door, path, op):
    rows = [json.loads(line) for line in example().split("\n") if line.strip()]
    rows[0][path] = {"nested": path}
    text = "".join(json.dumps(row) + "\n" for row in rows)
    reply = invoke(door, op, {"ledger_jsonl": text, "certificate": {}, "artifact_sha256": "a" * 64})
    refusal(reply, op, "G6_E_RESEARCH_LEDGER_BROKEN")
    assert reply["result"]["problems"], reply
    private(reply)


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("path", PATHS, ids=PATH_IDS)
def test_successful_view_sanitizes_nested_keys_and_values(listed, door, path):
    artifact = "a" * 64
    body = {"artifact_sha": artifact, "mission_sha": "b" * 64, "standard_sha": "c" * 64,
            "checks": [], "gaps": [], "receipts": [], "predicates": [],
            "state": "qualified-draft", "unresolved": [["detail", {path: [path]}]]}
    reply = invoke(door, "echa_certificate_view", {"certificate": body, "artifact_sha256": artifact})
    assert reply["ok"] is True and reply["completion_state"] == "qualified-draft", reply
    assert reply["result"]["view"]["unresolved"], reply
    private(reply)


@pytest.mark.parametrize("door", ["python", "mcp"])
def test_raw_screen_sanitizes_error_location(listed, door):
    reply = invoke(door, "mission_validate", {"fixture": "coding", "catalogue": {PATHS[0]: []}})
    refusal(reply, "mission_validate", "G6_E_RESEARCH_INPUT_INVALID")
    private(reply)


class Abort(BaseException):
    """Cancellation without asking pytest to interrupt its own run."""


# LEAD NOTE 2026-12-10 (rescomp-fu3 r2): retired by the crash-consistency ruling; see outcome node tests/research/test_research_component_fu3_repair2.py::test_no_fd_closed_by_number
# LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): point the existing retirement at the tracked outcome mapping.
@pytest.mark.skip(reason="Retired by the crash-consistency ruling; see tests/research/RETIRED_fu3_repair2.md")
@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("abort_type", [Abort, KeyboardInterrupt, SystemExit, GeneratorExit])
@pytest.mark.parametrize("deny_unlink", [False, True], ids=["cleanup", "cleanup-denied"])
def test_fdopen_abort_releases_descriptor_and_preserves_exception(listed, monkeypatch, door, abort_type, deny_unlink):
    from g6.research import component

    text = example()
    scratch = listed / "research" / "scratch"
    descriptors = []
    abort = abort_type("before descriptor transfer")
    unlink = Path.unlink

    def interrupted(fd, *args, **kwargs):
        descriptors.append(fd)
        raise abort

    def denied(path, *args, **kwargs):
        if path.parent == scratch:
            raise OSError("cleanup denied")
        return unlink(path, *args, **kwargs)

    escaped = None
    with monkeypatch.context() as fault:
        fault.setattr(component.os, "fdopen", interrupted)
        if deny_unlink:
            fault.setattr(Path, "unlink", denied)
        try:
            invoke(door, "echa_verify_ledger", {"ledger_jsonl": text})
        except BaseException as exc:
            escaped = exc
    leaked = []
    for fd in descriptors:
        try:
            os.fstat(fd)
        except OSError:
            continue
        leaked.append(fd)
        os.close(fd)  # Release pre-repair leaks before asserting, including on Windows.
    leftovers = list(scratch.glob("*.jsonl"))
    for path in leftovers:
        path.unlink()
    assert descriptors, "fdopen was never reached"
    assert leaked == [], "the component retained an untransferred descriptor"
    assert len(leftovers) == (1 if deny_unlink else 0), leftovers
    assert escaped is abort, "cleanup swallowed or replaced the original BaseException"
