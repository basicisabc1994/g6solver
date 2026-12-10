"""(a): every plain spelling of one named file maps to one key through the MCP path door."""
import ctypes
import os

import pytest

from support_x4 import allow_files, setup  # noqa: F401


def short(path):
    buf = ctypes.create_unicode_buffer(1024)
    n = ctypes.windll.kernel32.GetShortPathNameW(str(path), buf, 1024)
    return buf.value if n else None


@pytest.mark.skipif(os.name != "nt", reason="Windows spellings")
@pytest.mark.parametrize("exists", [True, False])
def test_spellings_of_one_named_file_share_one_key(monkeypatch, setup, tmp_path, exists):
    server, _, _ = setup
    folder = tmp_path / "LongFolderName"
    folder.mkdir()
    allow_files(monkeypatch, server, tmp_path)
    target = folder / "statefile.json"
    if exists:
        target.write_text("{}", encoding="utf-8")
    spellings = ["LongFolderName/statefile.json", "longfoldername\\STATEFILE.JSON",
                 str(target), "./LongFolderName/../LongFolderName/statefile.json",
                 "LongFolderName\\statefile.json\\", "LongFolderName/statefile.json.",
                 "LongFolderName/statefile.json "]
    alias = short(folder)
    if alias and os.path.basename(alias).lower() != "longfoldername":
        spellings.append(os.path.join(alias, "statefile.json"))
    keys = {s: server._inside_dir(s) for s in spellings}
    assert len(set(keys.values())) == 1, keys
    # Different named files never share a key.
    assert server._inside_dir("LongFolderName/other.json") not in set(keys.values())
