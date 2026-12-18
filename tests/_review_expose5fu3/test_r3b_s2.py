"""Review 3b (S2): corruption is classified before any floor reply (EX5R2-1, correction 12-12).

`_issue_receipts` (library.py:356-360) and `_check_saved_state`
(library.py:333-342) both raise SupersededEvidenceError when a record's
generation is below a held floor. Lead S2: can a corrupt record surface as
that floor refusal instead of LIBRARY_CORRUPT?

Setup: save_state writes bk/backup.json twice (floor = generation 2). The
record is then replaced by a corrupt one. Rows:
- same_gen: generation 2, different content (the correction's corruption);
- older_no_library: generation 1 (below the floor) and no "library" key;
- older_bad_generation: generation -1 (invalid, also below the floor).
Every door (load_state, save_state) must answer LIBRARY_CORRUPT and must not
rewrite the record.
"""
import json

import pytest

from support_fu2 import CORRUPT, allow_files, blocked, call, own_write, setup, summary  # noqa: F401

pytestmark = pytest.mark.timeout(120)


def tamper(record, kind):
    state = json.loads(record.read_text(encoding="utf-8"))
    assert state["generation"] == 2, state["generation"]
    if kind == "same_gen":
        state["library"]["mu"] = 0.5123
    elif kind == "older_no_library":
        state["generation"] = 1
        del state["library"]
    else:
        state["generation"] = -1
    record.write_text(json.dumps(state), encoding="utf-8")


@pytest.mark.parametrize("door", ["load_state", "save_state"])
@pytest.mark.parametrize("kind", ["same_gen", "older_no_library", "older_bad_generation"])
def test_corrupt_record_is_corrupt_not_superseded(monkeypatch, setup, tmp_path, kind, door):
    server, _, _ = setup
    (tmp_path / "bk").mkdir()
    allow_files(monkeypatch, server, tmp_path)
    record = tmp_path / "bk" / "backup.json"
    first = call(monkeypatch, server, "save_state", {"path": "bk/backup.json"})
    assert first.get("saved") == "bk/backup.json", summary(first)
    own_write(monkeypatch, server)
    second = call(monkeypatch, server, "save_state", {"path": "bk/backup.json"})
    assert second.get("saved") == "bk/backup.json", summary(second)
    tamper(record, kind)
    before = record.read_bytes()
    reply = call(monkeypatch, server, door, {"path": "bk/backup.json"})
    try:
        blocked(reply, CORRUPT)
    finally:
        assert record.read_bytes() == before, ("the corrupt record was rewritten", summary(reply))
