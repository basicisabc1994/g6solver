# SPDX-License-Identifier: Apache-2.0
"""Repair 3: scratch refusals stay private and valid Unicode JSONL stays readable.

The MCP cases call the synchronous handler behind g6_invoke, as review 3 does;
they do not claim transport coverage or require a network socket.
"""
from __future__ import annotations

import errno
import json
import os
import re
from pathlib import Path

import pytest


@pytest.fixture
def listed(monkeypatch, tmp_path):
    from g6.core import registry
    from g6.mcp import catalogue

    # The certificate-bound registry listing remains explicitly deferred.
    monkeypatch.setattr(registry, "_NOT_COMPONENTS", registry._NOT_COMPONENTS - {"research"})
    monkeypatch.setattr(registry, "_REGISTRY", None)
    shipped = catalogue.shipped
    monkeypatch.setattr(catalogue, "shipped", lambda: {**shipped(), "research": "g6.research"})
    home = tmp_path / "home"
    monkeypatch.setenv("G6_HOME", str(home))
    monkeypatch.delenv("G6_ECHA_RESEARCH", raising=False)
    monkeypatch.delenv("G6_MISSION_BRIDGE", raising=False)
    yield home
    # Also clean up if the unrepaired implementation raises before assertions.
    scratch = home / "research" / "scratch"
    if scratch.is_dir():
        for path in scratch.glob("*.jsonl"):
            path.unlink()


def invoke(door, op, params):
    params = {**params, "request_id": "repair3-request", "run_id": "repair3-run"}
    if door == "mcp":
        from g6.mcp import invoke_reply

        return invoke_reply("research", op, json.dumps(params))
    import g6

    return g6.invoke("research", op, params)


def storage_refusal(reply, op):
    assert reply["ok"] is False, reply
    for answer in (reply, reply["result"]):
        assert answer["completion_state"] == "blocked-escalated", reply
        assert answer["warning_card"]["code"] == "G6_E_RESEARCH_INPUT_INVALID", reply
        assert answer["warning_card"]["message"].startswith("research scratch storage refused:"), reply
        assert answer["request_id"] and answer["run_id"] == "repair3-run", reply
        assert answer["evidence"], reply
    assert reply["result"]["request_id"] == "repair3-request", reply
    assert reply["result"]["label"] == "research" and reply["result"]["op"] == op, reply


def private_reply(reply, *paths):
    # Check all fields, including repeated outer-door reasons, after JSON unescaping.
    wire = json.dumps(reply, ensure_ascii=False)
    # LEAD NOTE 2026-12-09 (builder test fix): rooted paths only (drive roots and UNC roots); "refused:" is text.
    # A UNC root (two backslashes) is checked on the decoded strings, before the unescaping below collapses it.
    texts = []

    def strings(value):
        if isinstance(value, str):
            texts.append(value)
        elif isinstance(value, dict):
            for key, item in value.items():
                strings(key)
                strings(item)
        elif isinstance(value, (list, tuple)):
            for item in value:
                strings(item)

    strings(reply)
    assert not any("\\\\" in text for text in texts), texts
    while "\\\\" in wire:
        wire = wire.replace("\\\\", "\\")
    for path in paths:
        assert str(path).casefold() not in wire.casefold(), wire
    assert re.search(r"[A-Za-z]:[\\/]|/", wire) is None, wire


# LEAD NOTE 2026-12-10 (rescomp-fu3 r2): retired by the crash-consistency ruling; see outcome node tests/research/test_research_component_fu3_repair2.py::test_scratch_oserrors_keep_storage_envelope
# LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): point the existing retirement at the tracked outcome mapping.
@pytest.mark.skip(reason="Retired by the crash-consistency ruling; see tests/research/RETIRED_fu3_repair2.md")
@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("op", ["echa_verify_ledger", "echa_evaluate_claims", "echa_certificate_view"])
@pytest.mark.parametrize("stage", ["mkstemp", "fdopen", "write", "read", "unlink"])
def test_scratch_oserror_uses_private_storage_envelope(listed, monkeypatch, caplog, door, op, stage):
    from g6.research import component

    text = invoke("python", "echa_example", {})["result"]["ledger_jsonl"]
    scratch = listed / "research" / "scratch"
    descriptors = []
    # LEAD NOTE 2026-12-09 (rescomp-fu2 repair 1, item 5): with {} as the certificate, echa_certificate_view has
    # its own refusal before cleanup runs. The original exception now propagates, so at the unlink stage that
    # ORIGINAL warning_card is kept (taken here from the same call without the fault); the cleanup failure is
    # additional (a coded G6_E_RESEARCH_CLEANUP_FAILED warning), not a replacement. Every other case is unchanged.
    original_kept = stage == "unlink" and op == "echa_certificate_view"
    if original_kept:
        baseline = invoke(door, op, {"ledger_jsonl": text, "certificate": {}, "artifact_sha256": "a" * 64})
        assert not list(scratch.glob("*.jsonl"))
        assert not baseline["warning_card"]["message"].startswith("research scratch storage refused:"), baseline
        caplog.clear()

    def denied(*args, **kwargs):
        raise PermissionError(errno.EACCES, "injected scratch denial", str(scratch))

    with monkeypatch.context() as fault:
        if stage == "mkstemp":
            fault.setattr(component.tempfile, "mkstemp", denied)
        elif stage == "fdopen":
            # A real fdopen failure leaves the descriptor owned by the component.
            def no_stream(fd, *args, **kwargs):
                descriptors.append(fd)
                denied()
            fault.setattr(component.os, "fdopen", no_stream)
        elif stage == "write":
            real_fdopen = component.os.fdopen

            class Unwritable:
                def __init__(self, fd, *args, **kwargs):
                    self.stream = real_fdopen(fd, *args, **kwargs)

                def __enter__(self):
                    self.stream.__enter__()
                    return self

                def write(self, value):
                    denied()

                def __exit__(self, *args):
                    return self.stream.__exit__(*args)

            fault.setattr(component.os, "fdopen", Unwritable)
        elif stage == "read":
            real_read = Path.read_bytes

            def unreadable(path):
                return denied() if path.parent == scratch else real_read(path)

            fault.setattr(Path, "read_bytes", unreadable)
        else:
            real_unlink = Path.unlink

            def undeletable(path, *args, **kwargs):
                return denied() if path.parent == scratch else real_unlink(path, *args, **kwargs)

            fault.setattr(Path, "unlink", undeletable)

        try:
            reply = invoke(door, op, {"ledger_jsonl": text, "certificate": {}, "artifact_sha256": "a" * 64})
        finally:
            # Close leaked test descriptors on the pre-repair version as well.
            # On Windows this also makes their scratch files removable in teardown.
            open_descriptors = []
            for fd in descriptors:
                try:
                    os.fstat(fd)
                except OSError:
                    continue
                open_descriptors.append(fd)
                os.close(fd)

    try:
        if original_kept:
            assert reply["ok"] is False, reply
            # LEAD NOTE 2026-12-09 (rescomp-fu2 repair 3, stale expectation): fu2 repair 2 made the cleanup failure
            # an additive cleanup_warning (G6_E_RESEARCH_CLEANUP_FAILED) on the reply's warning_card, so exact card
            # equality is stale when cleanup failed. The card must contain the original card (every original field
            # equal) plus only that cleanup warning when cleanup failed, and equal the original exactly otherwise.
            cleanup_failed = stage == "unlink"
            for answer, before in ((reply, baseline), (reply["result"], baseline["result"])):
                card, original = answer["warning_card"], before["warning_card"]
                if cleanup_failed:
                    assert {key: card.get(key) for key in original} == original, (answer, before)
                    assert set(card) - set(original) == {"cleanup_warning"}, (answer, before)
                    assert card["cleanup_warning"]["code"] == "G6_E_RESEARCH_CLEANUP_FAILED", answer
                else:
                    assert card == original, (answer, before)
                assert answer["completion_state"] == "blocked-escalated", reply
                assert answer["request_id"] and answer["run_id"] == "repair3-run", reply
                assert answer["evidence"], reply
            assert reply["result"]["request_id"] == "repair3-request", reply
            assert reply["result"]["label"] == "research" and reply["result"]["op"] == op, reply
            code = "G6_E_RESEARCH_CLEANUP_FAILED"
            assert any(getattr(record, "code", None) == code and record.getMessage().startswith(code + ":")
                       for record in caplog.records if record.name == "g6.research.component"), caplog.text
            assert str(scratch).casefold() not in caplog.text.casefold()
        else:
            storage_refusal(reply, op)
        private_reply(reply, listed, scratch)
        assert not open_descriptors, "fdopen refusal leaked its scratch descriptor"
        leftovers = list(scratch.glob("*.jsonl"))
        if stage == "unlink":
            assert len(leftovers) == 1  # OS refusal leaves a file; the answer must say storage refused.
        else:
            assert leftovers == []
    finally:
        for path in scratch.glob("*.jsonl"):
            path.unlink()


@pytest.mark.parametrize("door", ["python", "mcp"])
def test_mkdir_conflict_is_private_storage_refusal(listed, door):
    scratch = listed / "research" / "scratch"
    scratch.parent.mkdir(parents=True)
    original = b"occupied\x00\xff\n"
    scratch.write_bytes(original)
    reply = invoke(door, "echa_verify_ledger", {"ledger_jsonl": "bad"})
    storage_refusal(reply, "echa_verify_ledger")
    private_reply(reply, listed, scratch)
    assert scratch.read_bytes() == original


@pytest.mark.parametrize("door", ["python", "mcp"])
def test_oversize_home_is_private_storage_refusal(listed, monkeypatch, door):
    home = listed / ("x" * 260)
    monkeypatch.setenv("G6_HOME", str(home))
    reply = invoke(door, "echa_verify_ledger", {"ledger_jsonl": "bad"})
    storage_refusal(reply, "echa_verify_ledger")
    private_reply(reply, listed, home, home / "research" / "scratch")


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("detail", [r"C:\private\scratch", r"\\server\share\scratch", "/private/scratch",
                                    "X" * 40000 + "/private/scratch"],
                         ids=["drive", "UNC", "POSIX", "oversize"])
def test_pathrefused_details_fail_closed(listed, monkeypatch, door, detail):
    from g6.core import storage

    fired = []

    def refused(*args, **kwargs):
        fired.append(args)
        raise storage.PathRefused(detail)

    # LEAD NOTE 2026-12-09 (research-comp-fu repair 3, ruling 2): the component no longer calls state_path; the fault is
    # injected at the one storage seam it now calls (contained), and the hook must be seen to fire.
    monkeypatch.setattr(storage, "contained", refused)
    reply = invoke(door, "echa_verify_ledger", {"ledger_jsonl": "bad"})
    assert fired, "the injected storage refusal never fired"
    storage_refusal(reply, "echa_verify_ledger")
    private_reply(reply, listed, detail)


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("op", ["echa_verify_ledger", "echa_evaluate_claims"])
@pytest.mark.parametrize("separator", ["\u0085", "\u2028", "\u2029"], ids=["NEL", "LS", "PS"])
def test_unicode_episode_round_trip(listed, door, op, separator):
    from g6.research.echa import Ledger
    from g6.research.echa.episodes import Episode
    from g6.research.echa.records import StandardRef

    standard = StandardRef.from_text("s", "repair 3 standard", "owner", ["p"])
    ledger = Ledger()
    ledger.add_standard(standard)
    episode = Episode(episode_id="ep", task_id="task", task_family="repair3", repository_or_group_id="group",
                      split_id="split", standard_hash=standard.standard_sha256, executor_version="v1",
                      harness_version="v1", oracle_version="v1", component_versions={}, model_id="none",
                      model_configuration={})
    episode.append("forecast", {"available": False})
    episode.append("action", {"code": "a" + separator + "b"})
    record = episode.freeze(candidate_artifact_hash="", outcome_state="qualified-draft", evidence_refs=[],
                            known_unknowns=[], run_cost=0, latency_seconds=0)
    ledger.add_episode(record)
    text = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in ledger.entries())
    assert separator in text  # Exercise literal Unicode, not an ASCII JSON escape.
    reply = invoke(door, op, {"ledger_jsonl": text, "expect_head": ledger.head()})
    assert reply["ok"] is True, reply
    assert reply["completion_state"] == "qualified-draft", reply
    assert reply["result"]["head"] == ledger.head(), reply
    assert reply["result"]["op"] == op and reply["result"]["label"] == "research", reply
    assert not list((listed / "research" / "scratch").glob("*.jsonl"))
