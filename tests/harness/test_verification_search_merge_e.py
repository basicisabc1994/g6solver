# SPDX-License-Identifier: Apache-2.0
"""An exhausted-budget flag must never replace the search's error formatter."""
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.harness import verification_search as search


@pytest.mark.parametrize("note_only", [False, True])
def test_search_preserves_the_original_check_error(monkeypatch, note_only):
    one = search.ProposedCheck(id="broken", requirement_id="R", intent="preserve", file="test_example.py",
                               source="def test_one():\n    assert True\n", test="test_one")

    def unavailable(*args, **kwargs):
        raise RuntimeError("injected check reader failure")

    monkeypatch.setattr(search, "_run_check", unavailable)
    change = SimpleNamespace(repo=Path.cwd(), files=(), sources=(), base_commit="b" * 40)
    done = search.search(change, [one], {one.id: "test_example.py"}, deadline=search._clock() + 60,
                         artifact="a" * 64, origins={one.id: search.Origin(note_only=note_only)})
    assert done.activities[0]["result"] == "error"
    assert done.activities[0]["reason"] == "RuntimeError: injected check reader failure"
    assert not done.defects and not done.outcomes
    assert bool(done.notes) is note_only
