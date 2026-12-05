# SPDX-License-Identifier: Apache-2.0
"""Review revs12b, finding 12 (finding 8 of review revs12a, the member of its class the repair left): passages
that may no longer be used because their file changed still fill the candidate window, so an intact passage that
matches is not returned, at this search and at every later one until a refresh.

The repair restricts the full-text query to the registrations in scope ("passages outside the scope never enter the
candidates"). The other filter applied after the window is the same as before: a route is asked for
``top_k * OVERSAMPLE`` candidates, then ``use`` and the re-read drop the ones whose file changed. Their rows stay in
the index and are not excluded by the query, so they take the same places again next time. The reply says the
backend ``answered`` and returns nothing.

Correct behaviour: a search returns the best ``top_k`` passages that may be used; candidates that are denied do not
count against the window."""
from __future__ import annotations

from g6.knowledge._registry import ProjectStore
from tests.knowledge.corpus.rig import make


def _project(tmp_path, monkeypatch):
    rig = make(tmp_path, monkeypatch, build=False)
    folder = rig.project / "notes"
    folder.mkdir()
    for n in range(5):
        (folder / f"draft{n}.md").write_text(f"marimba marimba marimba draft {n}\n", encoding="utf-8")
    filler = " ".join(f"the team reviews item {n} before it ships" for n in range(12))
    (folder / "decision.md").write_text(f"# Decision\n\n{filler} and the marimba vote stands.\n", encoding="utf-8")
    rig.add(str(folder))
    return rig, folder


def test_control_every_note_is_found_and_the_drafts_rank_above_the_decision(tmp_path, monkeypatch):
    rig, _ = _project(tmp_path, monkeypatch)
    paths = [i["path"] for i in rig.items("marimba", top_k=20)]
    assert len(paths) == 6 and paths[-1] == "decision.md"


def test_control_with_a_window_wide_enough_the_intact_passage_is_returned(tmp_path, monkeypatch):
    rig, folder = _project(tmp_path, monkeypatch)
    for n in range(5):
        (folder / f"draft{n}.md").write_text(f"rewritten draft {n}\n", encoding="utf-8")
    found = rig.search("marimba", top_k=20)
    assert [i["path"] for i in found.payload["items"]] == ["decision.md"]
    assert {d.why for d in found.denied} == {"changed"} and len(found.denied) == 5


def test_changed_files_do_not_keep_an_intact_match_out_of_the_results(tmp_path, monkeypatch):
    rig, folder = _project(tmp_path, monkeypatch)
    for n in range(5):
        (folder / f"draft{n}.md").write_text(f"rewritten draft {n}\n", encoding="utf-8")
    first = rig.search("marimba", top_k=1)
    again = rig.search("marimba", top_k=1)           # the changed files are tombstoned by now
    assert [t.reason for t in ProjectStore(rig.binding).tombstones()].count("changed") >= 4
    got = [[i["path"] for i in found.payload["items"]] for found in (first, again)]
    assert got == [["decision.md"], ["decision.md"]], (
        f"the intact note matches and is not returned ({got}); the backend says "
        f"{[(b.state, b.searched) for b in again.backends]} and the reply denies {len(again.denied)} changed passage(s)")
