# SPDX-License-Identifier: Apache-2.0
"""Old retained review bytes load, while new saves require their patch field."""
import json

import pytest

from g6.harness import completion_records as records


def test_040_record_on_disk_without_review_patch_loads(tmp_path):
    path = tmp_path / "state.json"
    old = {"reviews": [{"verdict": "defect", "file": "test_critic.py",
                         "results": {"test_critic.py": "failed"}}],
           "rounds": [{"tree": None, "failing": ["critic:test_critic.py::test_bug"], "text": "saved"}]}
    path.write_text(json.dumps(old), encoding="utf-8")
    loaded = records.read_state(path.read_bytes())
    assert loaded.readable is True and loaded == old
    assert "patch" not in loaded["reviews"][0]
    with pytest.raises(records.RecordError, match=r"state.reviews\[0\].patch is missing"):
        records.check_state(loaded)


def test_legacy_read_still_refuses_wrong_patch_type():
    with pytest.raises(records.RecordError, match="patch"):
        records.read_state(json.dumps({"reviews": [{"verdict": "defect", "file": "test_x.py",
                                                    "results": {}, "patch": None}]}))
