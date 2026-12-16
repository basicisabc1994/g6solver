"""Review 1 of w2b fu4: capped decoder edges (controls): exactly-at size/depth, UTF-16 depth, a file growing after stat."""
import json
import os
from pathlib import Path

import pytest

from g6.harness import question_transport as qt


def body(depth, size, encoding="utf-8"):
    raw = '{"used":0,"x":' + "[" * (depth - 1) + "0" + "]" * (depth - 1) + "}"
    data = raw.encode(encoding)
    pad = size - len(data)
    assert pad >= 0
    return (raw + " " * (pad // len(" ".encode(encoding)))).encode(encoding) if encoding != "utf-8" else data + b" " * pad


def test_primary_exactly_at_size_and_depth_is_read(tmp_path):
    data = body(qt.MAX_EVIDENCE_DEPTH, qt.MAX_EVIDENCE_BYTES)
    assert len(data) == qt.MAX_EVIDENCE_BYTES
    (tmp_path / qt.SLOTS).write_bytes(data)
    assert qt.used(tmp_path) == 0


@pytest.mark.parametrize("over", ["size", "depth", "utf16-depth"])
def test_primary_just_over_caps_is_spent_cap(tmp_path, over):
    if over == "size":
        data = body(2, qt.MAX_EVIDENCE_BYTES + 1)
    elif over == "depth":
        data = body(qt.MAX_EVIDENCE_DEPTH + 1, 10_000)
    else:
        data = body(qt.MAX_EVIDENCE_DEPTH + 1, 20_000, "utf-16")
    (tmp_path / qt.SLOTS).write_bytes(data)
    assert qt.used(tmp_path) == qt.MAX_QUESTIONS
    assert (tmp_path / qt.SLOTS).read_bytes() == data


def test_file_growing_after_stat_never_reaches_decoder(tmp_path, monkeypatch):
    path = tmp_path / qt.SLOTS
    path.write_bytes(b" " * (qt.MAX_EVIDENCE_BYTES + 10) + b"{}")
    real_stat = Path.stat
    small = os.stat_result((0o100644, 0, 0, 1, 0, 0, 2, 0, 0, 0))

    def stat(self, *args, **kwargs):
        return small if self == path else real_stat(self, *args, **kwargs)

    loads = []
    monkeypatch.setattr(Path, "stat", stat)
    monkeypatch.setattr(qt.json, "loads", lambda *a, **k: loads.append(a) or json.loads(*a, **k))
    with pytest.raises(qt.EvidenceCap):
        qt._evidence_bytes(path)
    assert not loads
