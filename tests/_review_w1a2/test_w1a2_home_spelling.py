"""Review 2 of W1a: the contract's 'accepted however G6_HOME is spelled' half, observed with a Windows short name."""
import ctypes
import os
from pathlib import Path

import pytest


def short_name(path):
    buffer = ctypes.create_unicode_buffer(1024)
    if not ctypes.windll.kernel32.GetShortPathNameW(str(path), buffer, 1024):
        return None
    return Path(buffer.value)


@pytest.mark.skipif(os.name != "nt", reason="8.3 short names are a Windows file-system feature")
def test_control_a_home_spelled_by_its_short_name_accepts_the_products_folder(tmp_path, monkeypatch):
    from g6.harness import completion_hook, probe_custody
    home = tmp_path / "a-long-home-folder-name"
    home.mkdir()
    short = short_name(home)
    if short is None or short.name == home.name:
        pytest.skip("this volume makes no 8.3 names")
    monkeypatch.setenv("G6_HOME", str(short))
    monkeypatch.delenv("G6_PROBE_CUSTODY", raising=False)
    root = completion_hook.folder("short-home")
    saved = probe_custody.save(root, b"kept", dict(review_sha256="a" * 64, artifact_sha256="b" * 64))
    assert (saved.status, saved.reason) == ("saved", "none")
    assert probe_custody.load(root, saved.check_sha256) == b"kept"
    assert (home / "completion_loop" / root.name / "probe_custody").is_dir()
