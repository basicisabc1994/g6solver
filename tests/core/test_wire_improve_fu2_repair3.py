# SPDX-License-Identifier: Apache-2.0
"""Foreign string spellings and nested duplicate pairs survive owned edits."""
import argparse
import copy
import json
import os
from pathlib import Path
import pickle

import pytest

from g6.cli import setup


def test_full_install_preserves_foreign_string_and_number():
    # A parsed command must survive preview's deepcopy before any install write.
    target = setup._claude_settings()
    target.write_bytes(br'{"statusLine":{"type":"command","command":"echo original"},"foreign":"\ud800","number":1E+400}')
    original = target.read_bytes()
    parser = argparse.ArgumentParser()
    setup.add_arguments(parser)
    messages = []
    setup.statusline(parser.parse_args(["--statusline"]), lambda _: "no", messages.append)
    assert "now wraps" in " ".join(messages), messages
    data = target.read_bytes()
    assert b"g6._allowance.statusline" in data
    command = json.dumps(json.loads(data)["statusLine"]["command"]).encode("utf-8")
    assert data == original.replace(b'"echo original"', command, 1)
    parsed = json.loads(data, parse_int=str, parse_float=str)
    assert parsed["foreign"] == "\ud800"
    assert parsed["number"] == "1E+400"


@pytest.mark.parametrize("clone", [copy.copy, copy.deepcopy, pickle.loads], ids=["copy", "deepcopy", "pickle"])
def test_lossless_values_survive_consumer_copy(clone):
    original = setup._json_loads(br'{"\u006b":"\ud800","k":[1E+400,"\u0061"],"command":"echo original"}')
    scalar = original["command"]
    copied_scalar = clone(pickle.dumps(scalar)) if clone is pickle.loads else clone(scalar)
    assert setup._json_bytes(copied_scalar) == b'"echo original"\n'
    copied = clone(pickle.dumps(original)) if clone is pickle.loads else clone(original)
    assert setup._json_bytes(copied) == setup._json_bytes(original)
    copied["command"] = "echo changed"
    assert original["command"] == "echo original"


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch, isolated_claude_config_dir, isolated_codex_home, no_real_host_program):
    for name, child in (("G6_HOME", "state"), ("CLAUDE_CONFIG_DIR", "config"), ("CODEX_HOME", "client")):
        folder = tmp_path / child
        folder.mkdir()
        monkeypatch.setenv(name, str(folder))
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    for name in ("G6_CLAUDE", "G6_CODEX"):
        monkeypatch.setenv(name, "C:" + r"\nonexistent\g6-no-host.exe")
    monkeypatch.setenv("G6_DISABLE_LLM", "1")


@pytest.mark.parametrize("remove", [False, True])
def test_foreign_nested_pairs_and_string_tokens_survive(remove):
    # Dropping object pairs or decoding/re-encoding foreign strings loses tokens.
    foreign = br'"\u0066oreign":{"\u006b":1E+400,"k":-0,"s":"\u0061\/\ud800","s":["\udfff",1e-9999999]}'
    target = setup._claude_settings()
    target.write_bytes(b'{"statusLine":{"type":"command","command":"echo original"},' + foreign + b'}')
    parser = argparse.ArgumentParser()
    setup.add_arguments(parser)
    messages = []
    setup.statusline(parser.parse_args(["--statusline"]), lambda _: "no", messages.append)
    assert "now wraps" in " ".join(messages), messages
    if remove:
        assert setup.remove_statusline(messages.append) == 0, messages
    data = target.read_bytes()
    for token in (br'"\u0066oreign"', br'"\u006b"', b'1E+400', b'-0',
                  br'"\u0061\/\ud800"', br'"\udfff"', b'1e-9999999'):
        assert token in data
    parsed = json.loads(data, parse_int=str, parse_float=str)
    assert parsed["foreign"] == {"k": "-0", "s": ["\udfff", "1e-9999999"]}
    assert not list(Path(os.environ["G6_HOME"]).rglob(".g6-settings-*"))
