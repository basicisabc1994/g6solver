# SPDX-License-Identifier: Apache-2.0
"""Repair 1: receipt recovery, byte retention, setup and informational doctor checks."""
import argparse
import base64
import errno
import json
import os
import random
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.cli import doctor, hook_install as hi, setup
from g6.harness import codex_hooks

FOREIGN = b'{\r\n "hooks": {"Stop": [{ "hooks": [{"command":"echo mine"}]}]}\r\n}\r\n'


@pytest.fixture
def target(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "g6"))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex"))
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    path = codex_hooks.hook_path()
    path.parent.mkdir()
    return path


def offer(target, answer="yes", *, remove=False):
    said = []
    result = setup.codex_hooks(lambda _: answer, said.append, remove=remove)
    return result, "\n".join(said)


@pytest.mark.parametrize("error", [OSError(errno.EXDEV, "fixture"), PermissionError("fixture")])
def test_failed_replace_leaves_no_receipt(target, monkeypatch, error):
    target.write_bytes(FOREIGN)
    def broken(*args):
        raise error
    monkeypatch.setattr(os, "replace", broken)
    assert not offer(target)[0]
    assert not hi._receipt(target).exists()
    assert target.read_bytes() == FOREIGN
    assert not list(hi._receipt(target).parent.glob(".hook-*"))


@pytest.mark.parametrize("absent", [True, False])
def test_stale_receipt_is_kept_on_no_and_replaced_on_yes(target, absent):
    offer(target)
    receipt = hi._receipt(target)
    old = receipt.read_bytes()
    if absent:
        target.unlink()
    else:
        target.write_bytes(FOREIGN)
    assert not offer(target, "no")[0] and receipt.read_bytes() == old
    wrote, text = offer(target)
    assert wrote and str(receipt) in text and "no longer matches" in text
    assert json.loads(receipt.read_bytes())["before"] == (None if absent else base64.b64encode(FOREIGN).decode())


def random_json(rng, depth=0):
    kind = rng.choice("sndlob" if depth < 3 else "snb")
    if kind == "s":
        return rng.choice(["", "x", "é ☃", 'a"b\\c', "]}", "\u2028", "Stop", "hooks", "\U0001F600"])
    if kind == "n":
        return rng.choice([0, -1, 1.5, 1e20, 5220])
    if kind == "b":
        return rng.choice([True, False, None])
    if kind == "l":
        return [random_json(rng, depth + 1) for _ in range(rng.randrange(4))]
    return {f"k{i}{rng.choice(['', ' ', 'é'])}": random_json(rng, depth + 1) for i in range(rng.randrange(4))}


def spaced(rng, value, ascii_only):
    def pad():
        return rng.choice(["", " ", "\t", "\n", "\r\n", "  \r\n\t"])
    if isinstance(value, dict):
        return "{" + pad() + ("," + pad()).join(
            json.dumps(k, ensure_ascii=ascii_only) + pad() + ":" + pad() + spaced(rng, v, ascii_only) + pad()
            for k, v in value.items()) + "}"
    if isinstance(value, list):
        return "[" + pad() + ("," + pad()).join(spaced(rng, v, ascii_only) + pad() for v in value) + "]"
    return json.dumps(value, ensure_ascii=ascii_only)


def documents():
    """Rebuild the first forty review shapes locally; never import acceptance tests."""
    rng = random.Random(20261130)
    for number in range(40):
        root = {}
        if rng.random() < 0.5:
            root["description"] = random_json(rng, 3)
        if rng.random() < 0.8:
            events = rng.sample(["Stop", "UserPromptSubmit", "PreToolUse", "SessionStart", "Other é"], rng.randrange(5))
            root["hooks"] = {event: [{"matcher": "x", "hooks": [random_json(rng) for _ in range(rng.randrange(3))]}
                                    for _ in range(rng.randrange(3))] for event in events}
        if rng.random() < 0.5:
            root = dict(reversed(list(root.items())))
        ascii_only = rng.random() < 0.5
        text = rng.choice(["", " ", "\r\n"]) + spaced(rng, root, ascii_only) + rng.choice(["", "\n", "\r\n\r\n ", "\t"])
        yield (b"\xef\xbb\xbf" if rng.random() < 0.3 else b"") + text.encode("utf-8")


def test_changed_file_removal_keeps_every_other_byte_and_modified_timeout(target):
    own = codex_hooks.configuration()["hooks"]
    for before in documents():
        target.write_bytes(before)
        assert offer(target)[0]
        modified = json.loads(json.dumps(own["Stop"][0]))
        modified["hooks"][0]["timeout"] += 1
        after = hi.merge(target.read_bytes(), {"hooks": {"Stop": [{"hooks": ["person"]}, modified]}})
        target.write_bytes(after)
        assert offer(target, remove=True)[0]
        result = target.read_bytes()
        rest = iter(after)
        assert all(any(old == new for new in rest) for old in result)
        parsed = hi.document(result)
        for event, entries in own.items():
            assert all(one not in parsed["hooks"][event] for one in entries)
        for event, entries in hi.document(before).get("hooks", {}).items():
            assert parsed["hooks"][event][:len(entries)] == entries
        assert parsed["hooks"]["Stop"][-2:] == [{"hooks": ["person"]}, modified]


def test_removal_uses_the_receipts_earlier_configuration(target, monkeypatch):
    offer(target)
    target.write_bytes(target.read_bytes() + b" ")
    monkeypatch.setattr(codex_hooks, "configuration", lambda: {"hooks": {"Stop": [{"hooks": ["new"]}]}})
    assert offer(target, remove=True)[0]
    assert all(not entries for entries in hi.document(target.read_bytes())["hooks"].values())


def test_matching_receipt_for_another_configuration_is_kept(target, monkeypatch):
    target.write_bytes(FOREIGN)
    assert offer(target)[0]
    receipt = hi._receipt(target)
    before, saved = target.read_bytes(), receipt.read_bytes()
    monkeypatch.setattr(codex_hooks, "configuration", lambda: {"hooks": {"Stop": [{"hooks": ["other Python"]}]}})
    wrote, text = offer(target)
    assert not wrote and "earlier installation receipt exists" in text
    assert str(receipt) in text and "--remove-codex-hooks" in text
    assert target.read_bytes() == before and receipt.read_bytes() == saved


@pytest.mark.parametrize("mask", range(16))
def test_subtract_handles_prefix_suffix_and_adjacent_groups(mask):
    entries = [{"hooks": [number]} for number in range(4)]
    data = ('\ufeff{\r\n "hooks" : { "Stop" : [ ' + ' ,\r\n '.join(json.dumps(one) for one in entries)
            + ' ] }, "description": "é" }\n').encode()
    own = [one for index, one in enumerate(entries) if mask & (1 << index)]
    after, removed = hi.subtract(data, {"Stop": own})
    assert hi.document(after)["hooks"]["Stop"] == [one for one in entries if one not in own]
    assert removed == ({"Stop": own} if own else {})
    remaining = iter(data)
    assert all(any(old == new for new in remaining) for old in after)
    assert after.startswith(b"\xef\xbb\xbf") and b'"description": "\xc3\xa9"' in after


def args(*flags):
    parser = argparse.ArgumentParser()
    setup.add_arguments(parser)
    return parser.parse_args(list(flags))


@pytest.mark.parametrize("receipt", [True, False])
def test_nothing_to_match_exits_two_and_clears_stale_receipt(target, receipt):
    if receipt:
        offer(target)
        target.unlink()
    said = []
    path = hi._receipt(target)
    assert setup.main(args("--remove-codex-hooks"), ask=lambda _: "yes", say=said.append) == 2
    assert not path.exists()
    text = "\n".join(said)
    assert str(path) in text if receipt else "none of G6's hook commands are in it" in text


def test_receipt_created_during_answer_is_never_overwritten(target):
    receipt, said = hi._receipt(target), []
    def answer(_):
        receipt.parent.mkdir(parents=True, exist_ok=True)
        receipt.write_bytes(b"person's concurrent receipt")
        return "yes"
    assert not setup.codex_hooks(answer, said.append)
    assert receipt.read_bytes() == b"person's concurrent receipt" and not target.exists()
    assert "G6_E_CODEX_HOOK_CONFIG" in "\n".join(said)


def test_receipt_modes_are_requested(target, monkeypatch):
    mkdir, opened, real_mkdir, real_open = [], [], os.mkdir, os.open
    def make(path, mode=0o777, **kw):
        mkdir.append((Path(path), mode))
        return real_mkdir(path, mode, **kw)
    def create(path, flags, mode=0o777, **kw):
        opened.append((Path(path), flags, mode))
        return real_open(path, flags, mode, **kw)
    monkeypatch.setattr(os, "mkdir", make)
    monkeypatch.setattr(os, "open", create)
    assert offer(target)[0]
    receipt = hi._receipt(target)
    assert all(mode == 0o700 for path, mode in mkdir if path == receipt.parent)
    assert any(path == receipt and mode == 0o600 and flags & os.O_EXCL for path, flags, mode in opened)


def test_receipt_unlink_failure_does_not_hide_success(target, monkeypatch):
    target.write_bytes(FOREIGN)
    offer(target)
    receipt, real = hi._receipt(target), Path.unlink
    def unlink(path, *a, **kw):
        if path == receipt:
            raise PermissionError("fixture")
        return real(path, *a, **kw)
    monkeypatch.setattr(Path, "unlink", unlink)
    wrote, text = offer(target, remove=True)
    assert wrote and target.read_bytes() == FOREIGN
    assert "were removed from" in text and "as it was" not in text
    assert str(receipt) in text and "PermissionError" in text


@pytest.mark.parametrize("record", ["none", "receipt", "setup"])
@pytest.mark.parametrize("state", ["absent", "installed", "rejected", "malformed"])
def test_doctor_level_depends_only_on_g6_records(target, record, state):
    data = json.dumps(codex_hooks.configuration()).encode()
    if state == "rejected":
        data = data[:-1] + b',"Stop":[]}'
    if state != "absent":
        target.write_bytes(b"{" if state == "malformed" else data)
    if record != "none":
        from g6.core.storage import state_path
        path = hi._receipt(target) if record == "receipt" else state_path("setup", "codex.json")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"{}")
    check = doctor._codex_hook()
    expected = "ok" if record == "none" else "warn"
    assert check.status == expected and doctor.report([check])["status"] == expected


def test_run_checks_includes_both_new_checks(target, monkeypatch):
    from g6.core import keys
    monkeypatch.setattr(keys, "read", lambda: {})
    monkeypatch.setattr(doctor, "_keys", lambda: doctor.Check("keys", "ok", "fixture"))
    assert {"Codex hooks", "patch review"} <= {check.name for check in doctor.run_checks({})}


@pytest.mark.parametrize("setting,expected", [("", "ok"), ("patch_review.review", "ok"), ("adapt_healing", "warn")])
def test_patch_review_status(setting, expected):
    assert doctor._patch_review(setting).status == expected


def test_terminal_patch_review_check_shows_client_allowance_location():
    check = doctor._patch_review("")
    assert check.status == "ok"
    shown = doctor.render([check])
    assert "Client registrations keep their own allowances" in shown
    assert "g6 setup --client codex or --client claude" in shown


def registering(monkeypatch, *, get=0, add=1, client="codex"):
    import g6.cli
    commands, offers, said = [], [], []
    monkeypatch.setattr("g6.core.outside.find_program", lambda name: "fixture-client")
    def run(command, **kw):
        commands.append(command)
        # R2-7: get uses only the exit code and must not capture or decode output.
        assert kw == ({"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "timeout": 30}
                      if command[2] == "get" else {"capture_output": True, "text": True, "timeout": 30})
        if command[2] == "get" and isinstance(get, Exception):
            raise get
        return SimpleNamespace(returncode=add if command[2] == "add" else get)
    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(g6.cli, "main", lambda *a: 0)
    monkeypatch.setattr(setup, "codex_agents", lambda *a: offers.append("agents"))
    monkeypatch.setattr(setup, "codex_hooks", lambda *a: offers.append("hooks"))
    code = setup.register_clients(args("--client", client), [client], said.append, lambda _: "no")
    return code, commands, offers, "\n".join(said)


def test_existing_registration_offers_hooks_without_new_allowance_lines(target, monkeypatch):
    code, commands, offers, text = registering(monkeypatch)
    assert code == 0 and [c[2] for c in commands] == ["add", "get"]
    assert "already registered" in text and offers == ["agents", "hooks"]
    assert "Registered G6 for codex" not in text
    assert all(line not in text for line in (setup.REVIEW_ALLOWED, setup.FIRST_REVIEW, setup.NOT_ALLOWED))
    from g6.core.storage import state_path
    assert json.loads(state_path("setup", "codex.json").read_bytes())["client"] == "codex"


@pytest.mark.parametrize("get", [1, OSError("fixture"), subprocess.TimeoutExpired("fixture", 30)])
def test_failed_get_still_offers_hooks_and_keeps_refusal_exit(target, monkeypatch, get):
    # D-1's adopted fallback supersedes the original T-S2b no-offer assertion.
    code, commands, offers, text = registering(monkeypatch, get=get)
    assert code == 2 and "codex refused registration" in text
    assert offers == ["agents", "hooks"] and [c[2] for c in commands] == ["add", "get"]
    assert setup.REVIEW_ALLOWED not in text and setup.FIRST_REVIEW not in text


def test_ready_boundary_has_no_missing_boundary_line(target, monkeypatch):
    monkeypatch.setattr("g6.core.confine.backend", lambda *a, **k: ("fixture", ""))
    code, _, _, text = registering(monkeypatch, add=0)
    assert code == 0 and setup.REVIEW_ALLOWED in text and setup.NO_BOUNDARY_REVIEW not in text


@pytest.mark.parametrize("client", ["codex", "claude"])
def test_only_codex_records_setup(target, monkeypatch, client):
    code, _, _, _ = registering(monkeypatch, add=0, client=client)
    from g6.core.storage import state_path
    path = state_path("setup", "codex.json")
    assert code == 0 and path.exists() == (client == "codex")


def test_setup_record_failure_is_said_and_offers_continue(target, monkeypatch):
    from g6.core import storage
    real = storage.state_path
    def path(*parts):
        if parts == ("setup", "codex.json"):
            raise OSError("PRIVATE")
        return real(*parts)
    monkeypatch.setattr(storage, "state_path", path)
    code, _, offers, text = registering(monkeypatch, add=0)
    assert code == 0 and offers == ["agents", "hooks"]
    assert "could not record this Codex setup" in text and "(OSError)" in text and "PRIVATE" not in text


def test_configuration_refusal_is_for_the_person():
    from g6.core import refusals
    assert refusals.LAYERS["G6_E_CODEX_HOOK_CONFIG"][0] == "person"


def test_readme_states_the_adopted_limits():
    readme = " ".join((Path(__file__).parents[2] / "plugins/g6/README.md").read_text(encoding="utf-8").split())
    limits = ("Limits. A Stop that G6 refuses before any review (no operating-system boundary, or no task) records "
              "`loop_ended` with `hook_present` 0 and no `turn_unchecked`, for both clients, so a count of unchecked "
              "turns misses these turns. Codex's Stop event names the model, and G6 does not record it: a Codex run "
              "records no agent model. A Codex Stop with no prompt hook before it tests nothing, as G6 reads no "
              "Codex transcript to find the task. `g6 doctor` run in a terminal says whether patch review is allowed "
              "in its own process only; each client registration keeps its own allowance, which doctor does not read. "
              "`--refuse-patch-review` is not remembered: a later plain setup allows the review again and says so "
              "when setup registers G6 anew; an entry Codex already holds keeps its allowances until you remove it. "
              "`G6_E_CODEX_HOOK_OUTPUT_UNSUPPORTED` is not reached by G6's own hook results; it guards against a "
              "result shape the adapter cannot express.")
    assert limits in readme
