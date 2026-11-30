# SPDX-License-Identifier: Apache-2.0
"""The only Codex-home file lifecycle installation touches is hooks.json."""
import json

import pytest

from g6.cli import setup, doctor


def test_setup_and_doctor_expose_codex_hook_support():
    assert hasattr(setup, "codex_hooks"), "setup has no Codex lifecycle hook offer"
    assert hasattr(doctor, "_codex_hook"), "doctor has no Codex hook check"


def test_removal_cli_does_not_start_or_register_a_client(monkeypatch):
    from g6.cli import main
    calls = []
    monkeypatch.setattr(setup, "codex_hooks", lambda *a, **k: calls.append(k) or True)  # R-F1/F6: wrote.
    monkeypatch.setattr(setup, "STEPS", (lambda *a: pytest.fail("removal must precede isolation/setup"),))
    assert main(["setup", "--remove-codex-hooks"]) == 0 and calls == [{"remove": True}]


@pytest.fixture
def target(tmp_path, monkeypatch):
    home = tmp_path / "codex"
    home.mkdir()
    monkeypatch.setenv("CODEX_HOME", str(home))
    monkeypatch.setenv("G6_HOME", str(tmp_path / "g6"))
    return home / "hooks.json"


def install(target, answer="yes", *, remove=False):
    assert hasattr(setup, "codex_hooks"), "setup has no Codex lifecycle hook offer"
    shown = []
    before = target.read_bytes() if target.exists() else None

    def ask(question):
        assert (target.read_bytes() if target.exists() else None) == before
        assert '"Stop"' in "\n".join(shown) and '"UserPromptSubmit"' in "\n".join(shown)
        return answer

    setup.codex_hooks(ask, shown.append, remove=remove)
    return "\n".join(shown)


def test_shown_before_write_only_on_yes_and_trust_step(target):
    install(target, "no")
    assert not target.exists()
    shown = install(target)
    assert target.exists() and "/hooks" in shown and "trust" in shown.lower()
    document = json.loads(target.read_bytes())
    assert set(document["hooks"]) == {"Stop", "UserPromptSubmit"}
    assert "matcher" not in document["hooks"]["Stop"][0]
    assert {p.name for p in target.parent.iterdir()} == {"hooks.json"}


def test_second_install_changes_nothing_and_removal_restores_absence(target):
    install(target)
    before, stamp = target.read_bytes(), target.stat().st_mtime_ns
    setup.codex_hooks(lambda _: pytest.fail("already installed must not ask"), lambda _: None)
    assert target.read_bytes() == before and target.stat().st_mtime_ns == stamp
    setup.codex_hooks(lambda _: "yes", lambda _: None, remove=True)
    assert not target.exists()


def test_foreign_entries_are_never_rewritten_and_removal_restores_bytes(target):
    before = b'{\r\n "description" : "my hooks", "hooks": {"Stop": [ { "hooks": [{"type":"command", "command":"echo mine"}]} ]}\r\n}\r\n'
    target.write_bytes(before)
    install(target)
    after = target.read_bytes()
    assert b'{ "hooks": [{"type":"command", "command":"echo mine"}]} ' in after
    assert b'"description" : "my hooks"' in after
    assert json.loads(after)["hooks"]["Stop"][0] == json.loads(before)["hooks"]["Stop"][0]
    setup.codex_hooks(lambda _: "yes", lambda _: None, remove=True)
    assert target.read_bytes() == before


@pytest.mark.parametrize("content", [b"{no json", b"[]", b'{"hooks": 1}', b'{"hooks":{"Stop":{}}}',
                                        b'{"hooks":{},"hooks":{}}'])
def test_malformed_or_ambiguous_json_refused_untouched(target, content):
    target.write_bytes(content)
    assert hasattr(setup, "codex_hooks"), "setup has no Codex lifecycle hook offer"
    said = []
    setup.codex_hooks(lambda _: pytest.fail("malformed input must not ask"), said.append)
    assert target.read_bytes() == content and "G6_E_CODEX_HOOK_CONFIG" in "\n".join(said)


def test_changed_during_question_is_left_alone(target):
    assert hasattr(setup, "codex_hooks"), "setup has no Codex lifecycle hook offer"
    target.write_text("{}", encoding="utf-8")
    def ask(_):
        target.write_text('{"changed":true}', encoding="utf-8")
        return "yes"
    setup.codex_hooks(ask, lambda _: None)
    assert target.read_bytes() == b'{"changed":true}'


def test_removal_refuses_changes_it_did_not_write(target):
    install(target)
    changed = target.read_bytes() + b"\n"
    target.write_bytes(changed)
    said = []
    setup.codex_hooks(lambda _: "yes", said.append, remove=True)
    # LEAD NOTE 2026-12-01 (ruling R-F1 point 6; node name kept as the consent-inventory key): a file changed after
    # G6 wrote it is no longer refused; on a yes G6 removes only its own entries, keeps every other byte, and says so.
    text = "\n".join(said)
    assert target.read_bytes() != changed and "G6_E_CODEX_HOOK_CONFIG" not in text
    assert "does not match G6's write" in text and "G6's hook commands were removed from" in text


def test_doctor_reports_installed_and_not_installed(target):
    assert hasattr(doctor, "_codex_hook"), "doctor has no Codex hook check"
    assert "not installed" in doctor._codex_hook().detail
    install(target)
    check = doctor._codex_hook()
    assert "installed" in check.detail and "not installed" not in check.detail
    assert "trust" in check.detail.lower() + check.fix.lower()
