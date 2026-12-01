# SPDX-License-Identifier: Apache-2.0
"""Byte-preserving merges can be checked without a filesystem or a host."""
import importlib
import errno
import json
import os
from pathlib import Path

import pytest


@pytest.fixture
def installer():
    return importlib.import_module("g6.cli.hook_install")


def test_receipt_limits_are_stated_verbatim(installer):
    limits = (
        "Limit: a hard stop between removing the old receipt and writing the new one's last byte loses the old receipt.",
        "Limit: if the cleanup's own removal of a partial file fails, that error is not reported and the partial file "
        "stays at the named path; the reply still gives the ruled line with the original error.",
        "Limit: discard and restore act by path name, so a second setup that runs inside the first one's write window "
        "can lose its receipt when the first fails.",
        "Limit: after a stop before the write, the ruled {what} text says the file was changed after G6 wrote it, "
        "although G6 never wrote it; the ruled wording is kept verbatim.",
    )
    for sentence in limits:
        assert sentence in installer.__doc__


def test_control_rf2_a_failing_cleanup_still_says_the_ruled_line_with_the_original_error(
        installer, tmp_path, monkeypatch):
    """Ported from review reachfu1: cleanup's EBUSY must not replace the original PermissionError."""
    from g6.cli import setup
    from g6.harness import codex_hooks

    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex"))
    monkeypatch.setenv("G6_HOME", str(tmp_path / "g6"))
    target = codex_hooks.hook_path()
    target.parent.mkdir()
    target.write_bytes(b'{"description":"my hooks","hooks":{}}\n')

    def config(command):
        return {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": command, "timeout": 5}]}]}}

    def offer():
        said = []
        wrote = setup.codex_hooks(lambda _: "yes", said.append)
        return wrote, "\n".join(said)

    monkeypatch.setattr(codex_hooks, "configuration", lambda: config("old-python -P -m g6 stop"))
    assert offer()[0]
    target.write_bytes(target.read_bytes() + b"\n")
    monkeypatch.setattr(codex_hooks, "configuration", lambda: config("new-python -P -m g6 stop"))
    receipt, file_bytes = installer._receipt(target), target.read_bytes()
    real_open, real_fdopen, real_replace, real_unlink = os.open, os.fdopen, os.replace, Path.unlink
    counts, partial_fds = {"open": 0, "unlink": 0}, set()

    def open_receipt(path, flags, mode=0o777, *args, **kwargs):
        fd = real_open(path, flags, mode, *args, **kwargs)
        if Path(path) == receipt:
            counts["open"] += 1
            if counts["open"] == 2:
                partial_fds.add(fd)
        return fd

    def fdopen(fd, *args, **kwargs):
        stream = real_fdopen(fd, *args, **kwargs)
        if fd in partial_fds:
            partial_fds.discard(fd)
            real_write = stream.write

            def write(data):
                real_write(data[:len(data) // 2])
                stream.flush()
                raise OSError(errno.ENOSPC, "fixture: no space left on the device")

            stream.write = write
        return stream

    def replace(src, dst, *args, **kwargs):
        if Path(dst) == target:
            raise PermissionError(13, "fixture: the hooks file is held open")
        return real_replace(src, dst, *args, **kwargs)

    def unlink(path, *args, **kwargs):
        if path == receipt:
            counts["unlink"] += 1
            if counts["unlink"] == 3:
                raise OSError(errno.EBUSY, "fixture: busy")
        return real_unlink(path, *args, **kwargs)

    monkeypatch.setattr(os, "open", open_receipt)
    monkeypatch.setattr(os, "fdopen", fdopen)
    monkeypatch.setattr(os, "replace", replace)
    monkeypatch.setattr(Path, "unlink", unlink)
    wrote, text = offer()
    assert not wrote and target.read_bytes() == file_bytes and counts["unlink"] == 3
    expected = (f"[{codex_hooks.CONFIG_ERROR}] G6 left {target} as it was: "
                "the hook edit could not finish (PermissionError); "
                f"G6's record of its earlier entries could not be put back at {receipt}.")
    assert text.splitlines()[-1] == expected, text.splitlines()[-1]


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
