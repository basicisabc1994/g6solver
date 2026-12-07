"""Helper, not a finding: run each of the four lead-corrected interleaving tests several times in one process, so a
run against 4d94b6e9 or against a mutant that drops the new lock shows how often each one still fails.

Selected with -k; FU1_REPEAT sets the count (default 1, so a plain run at the head is cheap)."""
import importlib.util
import os
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parents[1]
NODES = {
    "lc4_3a": (TESTS / "_review_w5lc4" / "test_lc4_export_race.py",
               "test_lc4_3a_an_export_that_read_before_a_deletion_does_not_outlive_it"),
    "lc4_4": (TESTS / "_review_w5lc4" / "test_lc4_expiry_race.py",
              "test_lc4_4_a_decision_recorded_while_expiry_runs_is_not_removed_with_the_old_chain"),
    "lc4_8": (TESTS / "_review_w5lc4" / "test_lc4_correction_after_deletion.py",
              "test_lc4_8_a_correction_does_not_bring_back_a_task_deleted_while_it_was_applied"),
    "lc3_r3_6": (TESTS / "_review_w5lc3" / "test_lc3_interleave.py",
                 "test_r3_6_an_inspection_written_during_a_task_deletion_does_not_outlive_a_deleted_reply"),
}
REPEAT = int(os.environ.get("FU1_REPEAT", "1"))


def load(path):
    spec = importlib.util.spec_from_file_location("fu1_lead_" + path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("i", range(REPEAT))
@pytest.mark.parametrize("name", sorted(NODES))
def test_repeat(name, i, home, monkeypatch):
    path, func = NODES[name]
    getattr(load(path), func)(home, monkeypatch)
