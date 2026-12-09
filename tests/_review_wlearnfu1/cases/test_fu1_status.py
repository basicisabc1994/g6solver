"""Review wlearn-fu 1, question (c): controls for the learning block and coding.last_review after 0a979fa6."""
import pytest

import fu1_helpers as h
from g6.workforce import api, coding, coding_learning as cl
from g6.workforce.runs import artifact_sha


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    wf = api.bind(db_dir=tmp_path / "workforce")
    root = api.repository_dir(wf) / "frozen"
    root.mkdir(parents=True)
    (root / "policy.py").write_bytes(h.BASE)
    return wf, h.standard_for(wf, root, "a" * 40)


def test_status_learning_block_is_this_missions_only(world, monkeypatch):
    wf, standard = world
    quiet, closing = h.closed_mission(wf, standard), h.closed_mission(wf, standard)
    h.activate_probe(wf)
    with monkeypatch.context() as patched:
        h.patch_lookup(patched, wf, {"policy.py": h.PATCH.decode()})
        assert cl.at_close(wf, closing)  # refused (no grant): a NOT_RUN row on this mission only
    assert "learning" not in api.status(wf, quiet)
    shown = api.status(wf, closing)["learning"]
    assert [p["status"] for p in shown["review"]["probes"]] == [cl.NOT_RUN]
    text = repr(shown)
    assert str(wf.db_dir) not in text and quiet not in text


def test_a_real_patch_artifact_keeps_its_held_review(world, monkeypatch):
    """A ledger artifact always carries sha256 (runs.py writes it); the 0a979fa6 guard must not hide that review."""
    wf, standard = world
    mid = h.closed_mission(wf, standard)
    artifact = {"files": {"policy.py": h.PATCH.decode()}}
    coding.record_review(wf.missions, mid, artifact, {"outcome": "refuted", "artifact_digest": "d" * 64,
                                                      "reasons": [], "held": True})
    monkeypatch.setattr(type(wf.ledger), "last_artifact", lambda self, *a: {
        "artifact_id": "x", "content": artifact, "sha256": artifact_sha(artifact)})
    assert coding.last_review(wf.missions, wf.ledger, mid).get("held") is True
