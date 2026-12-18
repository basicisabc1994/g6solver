"""Review 3b (S3): a NaN in a same-generation record (EX5R2-1, correction 12-12).

`_state_digest` (library.py:295-297) serialises with allow_nan=False, so a
decoded state holding NaN raises a plain ValueError inside the digest. In
`_check_saved_state` (library.py:332-333) that digest is the same-generation
corruption check. A record of the held generation whose content changed to
hold NaN is corrupt and must answer LIBRARY_CORRUPT at load_state and
save_state, without a rewrite. Control row: the same change without NaN.
"""
import json

import pytest

from support_fu2 import CORRUPT, allow_files, blocked, call, setup, summary  # noqa: F401

pytestmark = pytest.mark.timeout(120)


@pytest.mark.parametrize("door", ["load_state", "save_state"])
@pytest.mark.parametrize("value", ["nan", "finite"])
def test_same_generation_nan_record_is_corrupt(monkeypatch, setup, tmp_path, value, door):
    server, _, _ = setup
    (tmp_path / "bk").mkdir()
    allow_files(monkeypatch, server, tmp_path)
    record = tmp_path / "bk" / "backup.json"
    first = call(monkeypatch, server, "save_state", {"path": "bk/backup.json"})
    assert first.get("saved") == "bk/backup.json", summary(first)
    state = json.loads(record.read_text(encoding="utf-8"))
    # A field outside the validated evaluator settings, so only the digest sees it.
    state["library"]["review_extra"] = float("nan") if value == "nan" else 0.25
    record.write_text(json.dumps(state), encoding="utf-8")
    before = record.read_bytes()
    reply = call(monkeypatch, server, door, {"path": "bk/backup.json"})
    try:
        blocked(reply, CORRUPT)
    finally:
        assert record.read_bytes() == before, ("the corrupt record was rewritten", summary(reply))
