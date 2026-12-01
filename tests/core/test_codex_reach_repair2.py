# SPDX-License-Identifier: Apache-2.0
"""Review 2 rulings: receipt ownership, exact groups and setup's independent hook offer."""
import argparse
import copy
import json
import os
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.cli import hook_install, setup


@pytest.fixture
def target(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "g6"))
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    path = tmp_path / "hooks.json"
    path.write_bytes(b'{"description":"mine","hooks":{}}\n')
    return path


def config(command, timeout=420):
    return {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": command, "timeout": timeout}]}]}}


def offer(target, configuration, *, remove=False):
    said = []
    wrote = hook_install.offer(target, configuration, lambda _: "yes", said.append,
                               code="G6_E_CODEX_HOOK_CONFIG", trust="fixture", remove=remove)
    return wrote, "\n".join(said)


@pytest.mark.parametrize("change", ["atime", "mtime", "content"])
def test_set_aside_ignores_access_time_but_detects_modification_and_same_size_content(target, change):
    # R2-1: compare before the receipt read and after the answer, before rewriting the receipt.
    own = config("fixture")
    before = target.read_bytes()
    assert offer(target, own)[0]
    target.write_bytes(before)
    receipt = hook_install._receipt(target)
    held, status = receipt.read_bytes(), receipt.stat()
    changed = held

    def answer(_):
        nonlocal changed
        if change == "content":
            changed = held.replace(b"installed_sha256", b"installed_shb256")
            assert changed != held and len(changed) == len(held)
            receipt.write_bytes(changed)
        os.utime(receipt, ns=(status.st_atime_ns + 3 * 86400 * 10**9,
                             status.st_mtime_ns + (10**9 if change == "mtime" else 0)))
        return "yes"

    said = []
    wrote = hook_install.offer(target, own, answer, said.append,
                               code="G6_E_CODEX_HOOK_CONFIG", trust="fixture")
    assert wrote is (change == "atime"), "\n".join(said)
    if change != "atime":
        assert target.read_bytes() == before and receipt.read_bytes() == changed
        assert "its installation receipt changed while setup waited" in "\n".join(said)


@pytest.mark.parametrize("edit_after", [False, True])
def test_set_aside_retains_only_old_groups_still_present_and_removes_both_generations(target, edit_after):
    # R2-2: losing old groups from either the ownership list or rollback leaves old commands behind.
    older, newer = config("old-python"), config("new-python")
    older["hooks"]["Stop"].append(config("old-but-deleted")["hooks"]["Stop"][0])
    assert offer(target, older)[0]
    data = hook_install.document(target.read_bytes())
    data["hooks"]["Stop"].pop()
    target.write_bytes(json.dumps(data).encode() + b"\n")
    before = target.read_bytes()
    assert offer(target, newer)[0]
    record = json.loads(hook_install._receipt(target).read_bytes())
    assert record["hooks"] == {"Stop": [newer["hooks"]["Stop"][0], older["hooks"]["Stop"][0]]}
    if edit_after:
        target.write_bytes(target.read_bytes() + b"\n")
    assert offer(target, newer, remove=True)[0]
    assert hook_install.document(target.read_bytes()) == {"description": "mine", "hooks": {"Stop": []}}
    # All bytes outside the old group's removal survive the rollback.
    if not edit_after:
        assert target.read_bytes() == hook_install.subtract(before, older["hooks"])[0]


@pytest.mark.parametrize("original,replacement", [(420, 420.0), (1, True), (True, 1), (1.0, True)])
def test_merge_and_removal_distinguish_nested_number_types(original, replacement):
    # R2-3: Python numeric equality must not claim the person's distinct JSON group.
    own = config("fixture", original)
    person = copy.deepcopy(own)
    person["hooks"]["Stop"][0]["hooks"][0]["timeout"] = replacement
    data = json.dumps(person).encode()
    assert not hook_install.installed(data, own)
    assert hook_install.subtract(data, own["hooks"]) == (data, {})
    merged = hook_install.document(hook_install.merge(data, own))["hooks"]["Stop"]
    assert len(merged) == 2
    assert type(merged[0]["hooks"][0]["timeout"]) is type(replacement)
    assert type(merged[1]["hooks"][0]["timeout"]) is type(original)


def test_failed_receipt_write_discards_the_created_file(target, monkeypatch):
    # Section 3: failure inside stream.write must use the same cleanup as a failed replace.
    receipt = hook_install._receipt(target)
    before = target.read_bytes()
    real_fdopen = hook_install.os.fdopen

    class FailedWrite:
        def __init__(self, stream):
            self.stream = stream

        def __enter__(self):
            return self

        def __exit__(self, *args):
            self.stream.close()

        def write(self, data):
            raise OSError("fixture receipt write failed")

    monkeypatch.setattr(hook_install.os, "fdopen", lambda *a, **k: FailedWrite(real_fdopen(*a, **k)))
    wrote, text = offer(target, config("fixture"))
    assert not wrote and target.read_bytes() == before and not receipt.exists()
    assert "(OSError)" in text


def test_nothing_to_match_reports_receipt_unlink_failure(target, monkeypatch):
    # Section 3 / R-F1 point 5: unlink failure names the retained receipt and recovery step.
    own = config("fixture")
    before = target.read_bytes()
    assert offer(target, own)[0]
    target.write_bytes(before)
    receipt = hook_install._receipt(target)
    held = receipt.read_bytes()
    real_unlink = Path.unlink

    def unlink(path, *args, **kwargs):
        if path == receipt:
            raise PermissionError("fixture")
        return real_unlink(path, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", unlink)
    wrote, text = offer(target, own, remove=True)
    assert not wrote and target.read_bytes() == before and receipt.read_bytes() == held
    assert (f"G6 could not remove its installation receipt {receipt} (PermissionError); "
            "the next g6 setup sets it aside because it no longer matches the file.") in text
    assert "G6 removed its installation receipt" not in text


def register(monkeypatch, clients, run):
    import g6.cli
    parser = argparse.ArgumentParser()
    setup.add_arguments(parser)
    args = parser.parse_args([part for client in clients for part in ("--client", client)])
    said, offers = [], []
    monkeypatch.setattr("g6.core.outside.find_program", lambda client: "fixture-" + client)
    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(g6.cli, "main", lambda *a: 0)
    monkeypatch.setattr(setup, "codex_agents", lambda *a: offers.append("agents"))
    monkeypatch.setattr(setup, "codex_hooks", lambda *a: offers.append("hooks"))
    code = setup.register_clients(args, clients, said.append, lambda _: "no")
    return code, offers, "\n".join(said)


@pytest.mark.parametrize("error", [OSError("fixture"), subprocess.TimeoutExpired("fixture", 30)])
@pytest.mark.parametrize("clients", [["codex"], ["claude", "codex"]])
def test_registration_errors_still_offer_codex_hooks(target, monkeypatch, error, clients):
    # R2-8: neither a failed start nor an earlier client's failure can suppress the offer.
    def run(*args, **kwargs):
        raise error
    code, offers, text = register(monkeypatch, clients, run)
    assert code == 2 and offers == ["agents", "hooks"]
    assert "registration did not finish" in text
    assert setup.REVIEW_ALLOWED not in text


def test_existing_entry_discards_unread_output_and_keeps_its_allowances(target, monkeypatch):
    # R2-7 / R2-9: a get needs only its exit code; an existing entry gets no new allowance claim.
    def run(command, **kwargs):
        if command[2] == "get":
            assert kwargs == {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "timeout": 30}
            return SimpleNamespace(returncode=0)
        return SimpleNamespace(returncode=1)
    code, offers, text = register(monkeypatch, ["codex"], run)
    assert code == 0 and offers == ["agents", "hooks"] and "already registered" in text
    assert "with the allowances it was registered with" in text
    assert setup.REVIEW_ALLOWED not in text and setup.FIRST_REVIEW not in text


def test_refused_setup_record_path_says_one_line_and_continues(target, monkeypatch):
    # R2-6: PathRefused is a ValueError, not an OSError.
    from g6.core.storage import PathRefused

    def refused(*args):
        raise PathRefused("fixture private path")
    monkeypatch.setattr("g6.core.storage.state_path", refused)
    code, offers, text = register(monkeypatch, ["codex"], lambda *a, **k: SimpleNamespace(returncode=0))
    assert code == 0 and offers == ["agents", "hooks"]
    assert text.count("could not record this Codex setup") == 1 and "(PathRefused)" in text
    assert "fixture private path" not in text
