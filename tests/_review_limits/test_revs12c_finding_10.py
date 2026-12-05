"""Reproduction from s12c#10: a grant is authority for exactly its named passage."""
from g6._context_engine import _support
from g6._context_engine._registry import Dependent, ProjectStore  # LEAD NOTE (CE-2): live grants need a dependency.
from tests.knowledge.corpus.rig import NOW, make


def test_one_passage_grant_does_not_settle_another_passage_of_the_same_version(tmp_path, monkeypatch):
    rig = make(tmp_path, monkeypatch, build=False)
    folder = rig.project / "rules"
    folder.mkdir()
    (folder / "rules.md").write_text("parse_limit convention applies to an empty value. " * 500, encoding="utf-8")
    rig.add(str(folder))
    record = {"function": "pkg.parse_limit", "args": [""], "cited": "parse_limit convention",
              "outcomes": {"A": {"returns": 0}, "B": {"raises": "ValueError"}}}
    found = _support.support_for(rig.local(), record, top_k=20, clock=lambda: NOW)
    assert len(found) >= 2 and len({s.path for s in found}) == 1
    assert len({s.byte_match.reread_sha256 for s in found}) == 1
    assert all(s.authority == "none" for s in found)  # control: retrieval supplies no authority
    one = found[0]
    grant = _support.NormativeGrant(
        id="ng-passage-control", registration_id=one.registration_id, repository=rig.binding.project,
        source_version=one.byte_match.reread_sha256, scenario_sha256=_support.scenario_sha256(record),
        scope="this scenario", granted_at=NOW.isoformat(), attribution_sha256="a" * 64,
        passage_id=one.passage_id, outcome="A")
    ProjectStore(rig.binding).grant_normative(grant.id, grant.model_dump_json(), one.registration_id)
    # LEAD NOTE 2026-12-02 (ruling CE-2): record the dependent that designate() normally writes with a grant; the
    # scope and every assertion are unchanged.
    ProjectStore(rig.binding).depend(Dependent(
        kind="normative_grant", ident=grant.id, registration_id=one.registration_id,
        passage_ids=(one.passage_id,), generation=ProjectStore(rig.binding).published().number))
    again = _support.support_for(rig.local(), record, top_k=20, clock=lambda: NOW)
    named = [s for s in again if s.passage_id == one.passage_id]
    others = [s for s in again if s.passage_id != one.passage_id]
    assert len(named) == 1 and named[0].authority == "normative"  # control: the exact grant works
    assert others and all(s.authority == "none" and not s.grant_id and not s.outcome for s in others)
    assert _support.may_suppress(others)[0] is False
