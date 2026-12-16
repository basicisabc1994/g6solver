# SPDX-License-Identifier: Apache-2.0
"""Final wire repair: settings transactions, activation credit and bounded MCP refusals."""
import argparse
import asyncio
import json
import os
import subprocess
import sys
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.cli import setup
from g6.invariants import check_envelope
from g6.metaharness.surface import Surface
from tests.metaharness import _rig as rig


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch, isolated_claude_config_dir):
    # Consume the repository fixture; never derive a path from the real home.
    assert Path(os.environ["CLAUDE_CONFIG_DIR"]).is_relative_to(tmp_path.parent)
    for name, child in (("G6_HOME", "home"), ("TMP", "tmp"), ("TEMP", "tmp")):
        folder = tmp_path / child
        folder.mkdir(exist_ok=True)
        monkeypatch.setenv(name, str(folder))
    for name in ("G6_CLAUDE", "G6_CODEX"):
        monkeypatch.setenv(name, r"C:\nonexistent\g6-no-host.exe")
    monkeypatch.setenv("G6_DISABLE_LLM", "1")
    monkeypatch.setenv("FASTMCP_CHECK_FOR_UPDATES", "off")
    monkeypatch.setenv("FASTMCP_ENV_FILE", os.devnull)
    monkeypatch.delenv("G6_METAHARNESS", raising=False)


def settings():
    target = Path(os.environ["CLAUDE_CONFIG_DIR"]) / "settings.json"
    original = {"statusLine": {"type": "command", "command": "echo original", "padding": 0}, "theme": "dark"}
    target.write_bytes(json.dumps(original).encode())
    return target, original


def install():
    parser = argparse.ArgumentParser()
    setup.add_arguments(parser)
    said = []
    setup.statusline(parser.parse_args(["--statusline"]), lambda _: pytest.fail("unexpected question"), said.append)
    return said


def read(target):
    return json.loads(target.read_bytes())


def test_edit_after_build_before_replace_is_preserved(monkeypatch):
    target, original = settings()
    newer = {**original, "theme": "user saved"}
    ordinary = setup.os.fdopen

    class EditingStream:
        def __init__(self, stream):
            self.stream = stream

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return self.stream.__exit__(*args)

        def __getattr__(self, key):
            return getattr(self.stream, key)

        def write(self, value):
            result = self.stream.write(value)
            # LEAD NOTE 2026-12-10 (wimp A r3c): the staging write passes memoryview chunks; the hook inspects bytes(value).
            if isinstance(value, (bytes, bytearray, memoryview)):
                value = bytes(value)
            marker = b"g6._allowance.statusline" if isinstance(value, bytes) else "g6._allowance.statusline"
            if marker in value:
                target.write_text(json.dumps(newer), encoding="utf-8")
            return result

    monkeypatch.setattr(setup.os, "fdopen", lambda *a, **k: EditingStream(ordinary(*a, **k)))
    said = install()
    assert read(target) == newer
    assert any("changed" in line for line in said)


class ProcessDied(BaseException):
    pass


@pytest.mark.parametrize("boundary", ["installed", "prepared", "settings"])
def test_transaction_state_stays_in_g6_home_through_recovery_and_removal(monkeypatch, boundary):
    target, original = settings()
    original_bytes = target.read_bytes()
    # LEAD NOTE 2026-12-09 (wimp-fu A fu repair 2, P1 identity keys): evidence is keyed by the settings
    # directory's filesystem identity, not a spelling hash; take the paths from setup's own helpers. Asserts unchanged.
    record, _ = setup._statusline_record(target)
    backup, journal = setup._statusline_files(target)
    ordinary = setup.os.replace

    def die_after(source, destination):
        destination = Path(destination)
        ordinary(source, destination)
        if ((boundary == "settings" and destination == target)
                or (boundary == "prepared" and destination == journal
                    and read(destination)["state"] == "prepared")):
            raise ProcessDied()

    if boundary == "installed":
        install()
    else:
        with monkeypatch.context() as patch:
            patch.setattr(setup.os, "replace", die_after)
            with pytest.raises(ProcessDied):
                install()
    assert {path.name for path in target.parent.iterdir()} == {"settings.json"}
    if boundary == "prepared":
        # LEAD NOTE 2026-12-09 (wimp-fu A, item c): ruling 2026-12-09 (c). Under the journalled design
        # nothing is mutated at "prepared", so there is no backup yet: settings stay byte-identical, and
        # recovery (doctor, then the next setup) clears the journal. The same node also checks the order
        # backup-then-mutate: at the first crash point after the settings write a backup exists. Was: a
        # backup of the original exists at "prepared".
        assert not backup.exists()
        assert target.read_bytes() == original_bytes
    else:
        assert read(backup) == original
    assert read(journal)["state"] == {"settings": "ready"}.get(boundary, boundary)
    assert read(journal)["settings"] == os.path.normcase(str(target.resolve()))
    if boundary == "prepared":
        from g6.cli import doctor
        monkeypatch.setattr(doctor, "_isolation", lambda: doctor.Check("isolation", "ok", "fixture"))
        monkeypatch.setattr(doctor, "_confined_git", lambda: None)
        checks = {check.name: check for check in doctor.run_checks()}
        assert checks["status line"].status == "ok", checks["status line"]
        assert not journal.exists()
        assert target.read_bytes() == original_bytes

    parser = argparse.ArgumentParser()
    setup.add_arguments(parser)
    setup.statusline(parser.parse_args([]), lambda _: "n", lambda _: None)
    assert {path.name for path in target.parent.iterdir()} == {"settings.json"}
    if boundary == "prepared":
        assert read(target) == original
        assert not journal.exists()
        assert not record.exists()
        backed_up = []

        def die_after_settings(source, destination):
            destination = Path(destination)
            if destination == target:
                backed_up.append(backup.exists())
            ordinary(source, destination)
            if destination == target:
                raise ProcessDied()

        with monkeypatch.context() as patch:
            patch.setattr(setup.os, "replace", die_after_settings)
            with pytest.raises(ProcessDied):
                install()
        assert backed_up == [True], "settings were replaced before the backup existed"
        assert "g6._allowance.statusline" in read(target)["statusLine"]["command"]
        assert read(backup) == original
        install()
    assert read(journal)["state"] == "installed"
    assert read(record)["original"] == original["statusLine"]
    assert setup.remove_statusline(lambda _: None) == 0
    assert read(target) == original
    assert {path.name for path in target.parent.iterdir()} == {"settings.json"}
    assert not any(path.exists() for path in (backup, journal, record))


@pytest.mark.parametrize("boundary", ["backup", "prepared", "ready", "settings", "receipt", "installed"])
def test_next_setup_recovers_each_transaction_boundary(monkeypatch, boundary):
    target, original = settings()
    record = setup._statusline_record(target)[0]
    backup = record.with_suffix(".backup.json")
    journal = record.with_suffix(".journal.json")
    ordinary = setup.os.replace
    hit = []

    def die_after(source, destination):
        destination = Path(destination)
        ordinary(source, destination)
        match = ((boundary == "settings" and destination == target)
                 or (boundary == "receipt" and destination == record)
                 or (boundary == "backup" and destination == backup))
        if destination == journal:
            match = read(destination).get("state") == boundary
        if match:
            hit.append(boundary)
            raise ProcessDied()

    with monkeypatch.context() as patch:
        patch.setattr(setup.os, "replace", die_after)
        with pytest.raises(ProcessDied):
            install()
    assert hit == [boundary]
    install()
    assert setup.remove_statusline(lambda _: None) == 0
    assert read(target) == original


def test_failed_arming_preserves_newer_user_save(monkeypatch):
    target, original = settings()
    newer = {**original, "theme": "light", "statusLine": {"type": "command", "command": "echo newer"}}
    record = setup._statusline_record(target)[0]
    ordinary = setup.os.replace

    def fail(source, destination):
        if Path(destination) == record:
            target.write_text(json.dumps(newer), encoding="utf-8")
            raise OSError("receipt full")
        return ordinary(source, destination)

    with monkeypatch.context() as patch:
        patch.setattr(setup.os, "replace", fail)
        install()
    assert read(target) == newer
    setup.remove_statusline(lambda _: None)
    assert read(target) == newer


def test_failed_rollback_reports_installed_wrapper_and_backup(monkeypatch):
    target, original = settings()
    record = setup._statusline_record(target)[0]
    ordinary = setup.os.replace
    replaced = []

    def fail(source, destination):
        if Path(destination) == record:
            raise OSError("receipt full")
        if Path(destination) == target:
            if replaced:
                raise OSError("rollback failed")
            replaced.append(True)
        return ordinary(source, destination)

    with monkeypatch.context() as patch:
        patch.setattr(setup.os, "replace", fail)
        said = "\n".join(install())
    assert "g6._allowance.statusline" in read(target)["statusLine"]["command"]
    assert "nothing was installed" not in said
    assert "rollback failed" in said.lower()
    backup = record.with_suffix(".backup.json")
    # LEAD NOTE 2026-12-10 (wimp fu r3 step 4): the operator step names the file relative to its root, never an absolute path
    assert f"$G6_HOME/setup/statusline/{backup.name}" in said
    assert read(backup) == original
    install()
    assert setup.remove_statusline(lambda _: None) == 0
    assert read(target) == original


@pytest.mark.parametrize("retry", [False, True])
def test_legacy_global_receipt_can_be_removed(monkeypatch, retry):
    from g6._allowance.statusline import preview

    target, original = settings()
    made = preview(original, python=sys.executable, profile="claude", shell="sh", invocation_shell="sh")
    target.write_text(made["settings_line"], encoding="utf-8")
    legacy = Path(os.environ["G6_HOME"]) / "setup/statusline.json"
    setup._write_json(legacy, {"settings": str(target), "original": original["statusLine"]})
    # LEAD NOTE 2026-12-09 (wimp-fu A, item b): ruling R-A, as item 1. This legacy receipt has no
    # installed-value evidence, so (with or without a setup retry first) removal refuses with
    # G6_E_STATUSLINE_CHANGED plus the operator step and changes nothing: settings bytes and the legacy
    # receipt stay as they were. Was: removal restores the original and retires the legacy receipt.
    installed, receipt = target.read_bytes(), legacy.read_bytes()
    if retry:
        install()
    said = []
    assert setup.remove_statusline(said.append) == 2, said
    # LEAD NOTE 2026-12-10 (wimp fu r3 step 4): the operator step names the file relative to its root, never an absolute path
    assert any("G6_E_STATUSLINE_CHANGED" in line and "Edit statusLine in $CLAUDE_CONFIG_DIR/settings.json by hand." in line
               for line in said), said
    assert target.read_bytes() == installed
    assert legacy.read_bytes() == receipt


def test_parallel_directories_keep_independent_originals(tmp_path, monkeypatch):
    first, original = settings()
    second = tmp_path / "second" / "settings.json"
    second.parent.mkdir()
    other = {**original, "statusLine": {"type": "command", "command": "echo second"}}
    second.write_text(json.dumps(other), encoding="utf-8")
    code = ('import argparse; from g6.cli import setup; p=argparse.ArgumentParser(); setup.add_arguments(p); '
            'setup.statusline(p.parse_args(["--statusline"]), lambda _: "no", print)')
    processes = []
    try:
        for target in (first, second):
            processes.append(subprocess.Popen([sys.executable, "-c", code],
                env={**os.environ, "CLAUDE_CONFIG_DIR": str(target.parent)},
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True))
        for process in processes:
            out, err = process.communicate(timeout=30)
            assert process.returncode == 0, err
            assert "now wraps" in out
    finally:
        for process in processes:
            if process.poll() is None:
                process.kill()
                process.communicate()
    for target, want in ((first, original), (second, other)):
        monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(target.parent))
        assert setup.remove_statusline(lambda _: None) == 0
        assert read(target) == want


class Fixed:
    def __init__(self, name, prompt):
        self.name, self.prompt = name, prompt

    def propose(self, view, runner):
        return [{"routing": {"answer": "local"}, "prompt": self.prompt}]


def test_editing_activation_does_not_transfer_approval_credit(tmp_path):
    from g6.core.ledger import ChainLedger
    from g6.metaharness import level2

    wf, _ = rig.build(7)
    strategies = [Fixed("careful", "CAREFUL: add the two numbers digit by digit."), Fixed("brief", "Be brief.")]
    config = {"arith": {"workflow": wf, "workspace": tmp_path / "ws", "clock": rig.Clock(), "strategies": strategies}}
    surface = Surface(config)
    mh = surface.harness("arith")
    assert mh.confirm("Ada")["head_version"] == 0
    proposal = surface.propose("arith", session="repair3")["proposal_digests"][0]
    report = surface.evaluate("arith", proposal)
    decision = surface.decide("arith", report["report_digest"], proposal)
    assert surface.approve("arith", decision["decision_digest"], session="repair3", answer="Ada")["head_version"] == 1
    assert level2.credit(mh)["careful"]["approved"] == 1
    unapproved = mh.propose(strategies[1])["proposals"][0].digest()
    mh.ledger.append("decision", "unapproved-decision", {"workflow_digest": wf.digest(), "proposal_digest": unapproved})
    path = mh.workspace / "store.jsonl"
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    path.unlink()
    chain = ChainLedger(path)
    for row in rows:
        body = row["body"]
        if row["kind"] == "version" and body["kind"] == "activate":
            body["decision_digest"] = "unapproved-decision"
        chain.append(row["kind"], row["id"], body)
    result = Surface(config).propose("arith", session="repair3-again")
    assert result["strategy_choice"]["credit"]["brief"]["approved"] == 0
    assert result["strategy_choice"]["credit"]["careful"]["approved"] == 0


def invalid_mcp(surface):
    from fastmcp import Client, Context, FastMCP
    from mcp.types import Implementation
    from g6.mcp import _metaharness_tools, cloud_consent

    class Dialog:
        async def elicit_form(self, **kwargs):
            return SimpleNamespace(action="accept", content={"value": "Synthetic fixture person"})

    async def flow():
        server = FastMCP("repair3-offline")
        cloud_consent.install(server)
        _metaharness_tools(server, surface, Context)
        for source in ("workflows", "component_data", "model_inputs"):
            grant = await cloud_consent.request_grant(SimpleNamespace(session=Dialog(), request_id="repair3"),
                                                      source, "openai:codex")
            assert grant["status"] == "granted"
        async with Client(server, client_info=Implementation(name="codex", version="fixture")) as client:
            result = await client.call_tool("metaharness_inspect", {"workflow": "arith"}, raise_on_error=False)
            assert not result.is_error, result.content
            reply = result.data if isinstance(result.data, dict) else result.structured_content
            assert reply["completion_state"] == "blocked-escalated"
            assert reply["warning_card"]["code"] == "G6_E_META_WORKFLOW_INVALID"
            assert {"completion_state", "warning_card", "evidence", "request_id", "run_id"} <= reply.keys()
            assert check_envelope(reply) == []

    asyncio.run(flow())


@pytest.mark.parametrize("kind", ["deep", "wide", "bytes", "cycle"])
def test_workflow_limits_return_stable_mcp_envelope(tmp_path, kind):
    wf, _ = rig.build(7)
    value = "WITHHELD"
    if kind == "deep":
        for _ in range(4096):
            value = [value]
    elif kind == "wide":
        value = [0] * 100_001
    elif kind == "bytes":
        value = "WITHHELD" * 150_000
    else:
        value = []
        value.append(value)
    case = replace(wf.suite.held_out[0], expected=value)
    wf = replace(wf, suite=replace(wf.suite, held_out=(case, *wf.suite.held_out[1:])))
    invalid_mcp(Surface({"arith": {"workflow": wf, "workspace": tmp_path / "ws"}}))


@pytest.mark.parametrize("value", ["None", "42", "[None]"])
def test_malformed_workflows_collection_is_refused(tmp_path, monkeypatch, value):
    config = tmp_path / "declared.py"
    config.write_text(f"WORKFLOWS = {value}\n", encoding="utf-8")
    monkeypatch.setenv("G6_METAHARNESS", str(config))
    invalid_mcp(Surface(workflow_root=tmp_path / "workflows"))


@pytest.mark.parametrize("oracle", [None, "not-callable", 42])
def test_noncallable_oracle_is_refused_by_validation_and_mcp(tmp_path, oracle):
    wf, _ = rig.build(7)
    wf = replace(wf, oracle=oracle)
    assert any(code == "G6_E_META_WORKFLOW_INVALID" for code, _ in wf.problems())
    invalid_mcp(Surface({"arith": {"workflow": wf, "workspace": tmp_path / "ws"}}))
