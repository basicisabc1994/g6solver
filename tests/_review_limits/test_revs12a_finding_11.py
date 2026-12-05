# SPDX-License-Identifier: Apache-2.0
"""Review revs12a, finding 11: a snapshot stops reconstructing after two later publications, although its source is
untouched and its bytes are retained. ``reconstruct`` takes the file's media type from the membership of the
snapshot's generation; ``publish`` deletes the membership of every generation but the newest two; with the member
gone the retained bytes are converted as ``text/plain``, so an HTML file's excerpt is rebuilt from its markup and no
longer equals what was recorded. The snapshot is not invalidated (nothing of its source changed) and the reply still
says ``reconstructed``.

Correct behaviour (commit message: "reconstruct rebuilds the excerpts from the retained bytes and compares them, or
says unavailable with the reason"; design 12.6: "Reconstruction needs retained bytes ... and the exact rendered
excerpts and tool versions"): while the bytes are retained and the source is unchanged, the excerpt is rebuilt
exactly."""
from __future__ import annotations

from g6.knowledge import _snapshots
from g6.knowledge._registry import KEPT_GENERATIONS, ProjectStore
from tests.knowledge.corpus.rig import make

PAGE = ("<html><head><title>Pangolin</title></head><body><h1>The pangolin page</h1>"
        "<p>The pangolin <b>convention</b> must be followed by every caller.</p></body></html>")


def _site(tmp_path, monkeypatch):
    rig = make(tmp_path, monkeypatch, build=False)
    site = rig.project / "site"
    site.mkdir()
    (site / "page.html").write_text(PAGE, encoding="utf-8")
    rig.add(str(site), retention="audit")
    response = rig.search("pangolin convention")
    assert response.payload["items"] and response.snapshot.startswith("snap-")
    assert "<b>" not in response.payload["items"][0]["view"]["text"]        # the page was read as HTML
    return rig, response


def _add_other_folders(rig, count: int) -> None:
    for n in range(count):
        other = rig.project / f"other{n}"
        other.mkdir()
        (other / "note.md").write_text(f"# Note {n}\n\nAn unrelated note number {n}.\n", encoding="utf-8")
        rig.add(str(other))


def test_control_the_snapshot_reconstructs_exactly_while_its_generation_is_kept(tmp_path, monkeypatch):
    rig, response = _site(tmp_path, monkeypatch)
    _add_other_folders(rig, KEPT_GENERATIONS - 1)
    rebuilt = _snapshots.reconstruct(rig.local("fetch"), response.snapshot)
    assert rebuilt["state"] == "reconstructed" and rebuilt["exact"] is True
    assert [i["view_text"] for i in rebuilt["items"]] == [i["view"]["text"] for i in response.payload["items"]]


def test_the_snapshot_still_reconstructs_exactly_after_two_unrelated_publications(tmp_path, monkeypatch):
    rig, response = _site(tmp_path, monkeypatch)
    _add_other_folders(rig, KEPT_GENERATIONS)
    store = ProjectStore(rig.binding)
    assert store.invalidated("snapshot", response.snapshot) == []           # nothing of its source changed
    assert rig.search("pangolin convention").payload["items"]               # and the source is still served
    rebuilt = _snapshots.reconstruct(rig.local("fetch"), response.snapshot)
    recorded = [i["view"]["text"] for i in response.payload["items"]]
    assert rebuilt["state"] == "unavailable" or (
        rebuilt["exact"] is True and [i["view_text"] for i in rebuilt["items"]] == recorded), (
        f"reconstruction of an untouched, retained source came back {rebuilt['state']} with exact={rebuilt.get('exact')}: "
        f"{[i['view_text'][:60] for i in rebuilt['items']]}")
