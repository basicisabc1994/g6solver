"""Review wlearn-fu 1, question (b) and ruling d-1: the grant a person gives through the product door, compared with
the digest of the bytes the replay would run. Grants here are recorded by api.allow_execution (the only door that
records one: execution_terms on a clean git repository), never by writing a digest the test computed."""
import pytest

import fu1_helpers as h
from g6.workforce import api, bench, coding, coding_learning as cl

LAYOUTS = {
    # A README beside lower-case sources: nearly every repository. WindowsPath sorting folds case; str sorting does not.
    "readme": {"README.md": b"# project\n", "policy.py": h.BASE},
    # A folder beside a same-stem module: Path sorting is by component, str sorting puts "." before "/" (every OS).
    "dir_prefix": {"extra.py": b"A = 1\n", "extra/helper.py": b"B = 2\n", "policy.py": h.BASE},
}


@pytest.fixture
def wf(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    return api.bind(db_dir=tmp_path / "workforce")


@pytest.mark.parametrize("layout", list(LAYOUTS))
def test_product_grant_digest_is_the_digest_replay_and_clarify_compare(wf, layout):
    """The digest execution_terms records (coding.content_digest) must equal bench._digest of the copy G6 freezes from
    the same unchanged repository: coding.clarify (coding.py:652) and the replay (coding_learning.py:342 and :370)
    compare a product grant with bench._digest / _tree_digest values."""
    source = api.repository_dir(wf) / "project"
    source.mkdir(parents=True)
    h.write_tree(source, LAYOUTS[layout])
    snapshot = h.frozen_copy(wf, source)
    assert coding.content_digest(source) == bench._digest(snapshot)


@pytest.mark.parametrize("layout", list(LAYOUTS))
def test_product_grant_replays_the_unchanged_baseline(wf, monkeypatch, layout):
    source, revision = h.repository(wf, "project", LAYOUTS[layout])
    h.allow(wf, "project")
    standard = h.standard_for(wf, h.frozen_copy(wf, source), revision)
    seen = h.executing(monkeypatch)
    assert cl._allowed(wf, standard), "the person's grant for this exact revision and content is not recognized"
    result = cl._replay(wf, standard, h.PROBE, {})
    assert result["executed"] is True, result["reason"]
    assert seen == [LAYOUTS[layout]]


def test_product_grant_lets_the_clarification_prepare(wf, monkeypatch):
    """MCP's replay-clarification path (g6_mission_create -> clarify): a person allowed the repository, then answers."""
    source, revision = h.repository(wf, "project", LAYOUTS["readme"])
    h.allow(wf, "project")
    snapshot = h.frozen_copy(wf, source, "coding-intake-review")
    request = {"version": 1, "repository": {"repo": "project"}, "snapshot": snapshot.name,
               "baseline_revision": revision, "baseline_digest": bench._digest(snapshot), "declared_risk": "R2",
               "question": {"options": []}}
    mid = wf.missions.create(wf.venture_id, objective="preserve accepts", risk_tier="R2", budget_cents=0,
                             actor="code", template="code_change", materials={"coding_intake": request})

    class Reached(Exception):
        pass

    real = coding.execution_allowed

    def spy(*args):
        if real(*args):
            raise Reached  # the grant was recognized: stop before preparation runs anything
        return False

    monkeypatch.setattr(coding, "execution_allowed", spy)
    with pytest.raises(Reached):
        coding.clarify(wf, mid, {"replay_semantics": coding.REPLAY_ANSWER})


def test_person_allowed_change_is_replayed_at_close(wf, monkeypatch):
    """Owner direction (no functionality present but not accessible): a person who wants a learned probe to judge a
    change can allow the repository through the product door before and after committing that change. The close's
    replay of the change should then run. A one-file tree keeps sort order out of this test."""
    source, revision = h.repository(wf, "project", {"policy.py": h.BASE})
    h.allow(wf, "project")
    # LEAD NOTE 2026-12-10 (wlearn-fu2 repair 2, FU2R1-2): the mission permits policy.py, so it can grant its patch.
    standard = {**h.standard_for(wf, h.frozen_copy(wf, source), revision), "permissions": {"files": ["policy.py"]}}
    mid = h.closed_mission(wf, standard)
    assert cl._allowed(wf, standard)
    # The door refuses the change while it is uncommitted ...
    (source / "policy.py").write_bytes(h.PATCH)
    with pytest.raises(ValueError):
        h.allow(wf, "project")
    # ... and records a grant for it once committed (another revision).
    h.git(source, "commit", "-qam", "the change")
    allowed = h.allow(wf, "project")
    assert allowed["digest"] == coding.content_digest(source)
    # LEAD NOTE 2026-12-10 (wlearn-fu2 repair 2, FU2R1-2): no grant for this mission's patch is not a content change.
    unauthorized = cl._replay(wf, {**standard, "mission_id": mid}, h.PROBE, {"policy.py": h.PATCH.decode()})
    assert unauthorized["executed"] is False, unauthorized
    assert not unauthorized["reason"].startswith("G6_E_WORKFORCE_PROBE_CONTENT_CHANGED"), unauthorized
    assert "mission" in unauthorized["reason"].lower(), unauthorized
    # LEAD NOTE 2026-12-10 (wlearn-fu2 repair 2, FU2R1-2): a mission patch grant is the replay authority.
    # It replaces the repo-level grant of the committed tree; the product door records it.
    granted = h.grant_through_door(wf, mid, standard, {"policy.py": h.PATCH.decode()})
    assert granted["digest"] == h.tree_digest({"policy.py": h.PATCH})
    h.activate_probe(wf)
    h.patch_lookup(monkeypatch, wf, {"policy.py": h.PATCH.decode()})
    seen = h.executing(monkeypatch)
    row = cl.at_close(wf, mid)
    [finding] = row["review"]["probes"]
    assert finding["status"] in (cl.AGREES, cl.DISAGREES), finding["reason"]
    assert seen == [{"policy.py": h.PATCH}]


def test_another_ventures_grant_does_not_authorize(wf, tmp_path, monkeypatch):
    """Control: the same repository name, revision and content allowed in another venture of the same root."""
    other = api.bind(venture="other", db_dir=tmp_path / "workforce")
    files = {"policy.py": h.BASE}
    source, revision = h.repository(other, "project", files)
    h.allow(other, "project")
    mine = api.repository_dir(wf) / "frozen"
    mine.mkdir(parents=True)
    h.write_tree(mine, files)
    standard = h.standard_for(wf, mine, revision)
    assert coding.execution_allowed(other, "project", revision, standard["baseline_digest"])
    seen = h.executing(monkeypatch)
    result = cl._replay(wf, standard, h.PROBE, {})
    assert result["executed"] is False and result["reason"].startswith("G6_E_WORKFORCE_PROBE_EXECUTION_NOT_ALLOWED:")
    assert seen == []
