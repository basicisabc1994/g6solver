# SPDX-License-Identifier: Apache-2.0
"""Byte-preserving merges can be checked without a filesystem or a host."""
import importlib
import json

import pytest


@pytest.fixture
def installer():
    return importlib.import_module("g6.cli.hook_install")


@pytest.mark.parametrize("before", [None, b"{}\n", b'{"description": "my hooks"}',
    b'{"hooks":{}}', b'{"hooks":{"Stop":[]}}',
    b'{"hooks":{"Stop":[{"hooks":[{"type":"command","command":"echo mine"}]}]}}',
    b'\xef\xbb\xbf{\r\n "hooks" : { "Other" : [ 1 ] }\r\n}\r\n'])
def test_merge_adds_hooks_without_rewriting_existing_bytes(installer, before):
    config = {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "g6 stop"}]}],
                        "UserPromptSubmit": [{"hooks": [{"type": "command", "command": "g6 prompt"}]}]}}
    after = installer.merge(before, config)
    # Existing bytes remain an ordered subsequence: only insertions are allowed.
    remaining = iter(after)
    assert all(any(old == new for new in remaining) for old in before or b"")
    parsed = json.loads(after)
    assert all(entry in parsed["hooks"][event] for event, entries in config["hooks"].items() for entry in entries)
    assert installer.merge(after, config) == after


@pytest.mark.parametrize("before", [b"no", b"[]", b'{"hooks":null}', b'{"hooks":{"Stop":{}}}',
                                      b'{"hooks":{},"hooks":{}}', b'{"x":NaN}'])
def test_invalid_json_is_refused(installer, before):
    with pytest.raises(ValueError):
        installer.merge(before, {"hooks": {"Stop": []}})


def test_top_level_event_is_refused_before_setup_offers_a_write(installer, monkeypatch):
    from pathlib import Path
    before = b'{"Stop": [{"hooks": []}], "hooks": {}}'
    target = Path("synthetic-hooks.json")
    monkeypatch.setattr(installer, "_checked", lambda _: (1, 2, before, 0o600))
    said = []
    installer.offer(target, {"hooks": {"Stop": []}},
                    lambda _: pytest.fail("Codex rejects this whole file; do not offer a write"), said.append,
                    code="G6_E_CODEX_HOOK_CONFIG", trust="")
    message = "\n".join(said)
    assert "G6_E_CODEX_HOOK_CONFIG" in message and "Stop" in message
    assert "Codex rejects the whole file until it is corrected" in message


@pytest.mark.parametrize("state", ["absent", "installed", "rejected", "malformed", "unreadable"])
def test_doctor_distinguishes_file_states_from_bytes_only(installer, monkeypatch, state):
    import json
    from g6.cli import doctor
    from g6.harness import codex_hooks
    data = json.dumps(codex_hooks.configuration()).encode()
    if state == "rejected":
        data = data[:-1] + b',"Stop":[]}'
    if state == "malformed":
        data = b"{"
    # R-F3: doctor's read path accepts bytes without the write checks.
    def peek(_):
        if state == "unreadable":
            raise OSError("synthetic unreadable file")
        return None if state == "absent" else data
    monkeypatch.setattr(installer, "peek", peek)
    check = doctor._codex_hook()
    assert "Installed is not trusted; an untrusted hook is skipped without any message." in check.fix
    if state == "absent":
        assert "not installed" in check.detail
    elif state == "installed":
        assert "are installed" in check.detail
    elif state == "rejected":
        assert "installed" in check.detail and "Stop" in check.detail and "rejects" in check.detail
    else:
        assert "unreadable or malformed" in check.detail


def test_doctor_does_not_treat_malformed_hooks_as_an_installation(installer, monkeypatch):
    from g6.cli import doctor
    data = b'{"hooks":{"Stop":null},"Stop":[]}'
    monkeypatch.setattr(installer, "peek", lambda _: data)  # R-F3: doctor reads plainly.
    assert "unreadable or malformed" in doctor._codex_hook().detail
