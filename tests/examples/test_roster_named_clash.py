"""Keep the impossible reference faithful to G6's actual conflict evidence."""
from __future__ import annotations

import copy
import importlib.util
import json
from pathlib import Path

import pytest

HARD = Path(__file__).resolve().parents[2] / "examples" / "roster" / "hard"


def load_relax(monkeypatch):
    monkeypatch.syspath_prepend(str(HARD))
    spec = importlib.util.spec_from_file_location("roster_relax", HARD / "relax.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def reference():
    return json.loads((HARD / "impossible" / "expected.json").read_text(encoding="utf-8"))


def test_saved_clash_matches_verbatim_reply():
    ref = reference()
    evidence = ref["reply"]["result"]["certificate"]["infeasibility"]
    clash = ref["clash"]
    assert clash["author_identified"] is True
    assert clash["g6_named_conflicting_set"] is True
    assert clash["named_members"] == evidence["constraints"]
    assert [m["name"] for m in clash["named_members"]] == ["skill_certified_0_night"]
    model = json.loads((HARD / "impossible" / "model.json").read_text(encoding="utf-8"))
    for member in clash["named_members"]:
        assert member["kind"] == "constraint"
        assert model["constraints"][member["index"]]["name"] == member["name"]
    assert clash["subset_status"] == evidence["subset_status"] == "INFEASIBLE"
    assert clash["subset_infeasible"] is evidence["subset_infeasible"] is True
    assert clash["minimal"] is evidence["minimal"]
    assert clash["removals"] == evidence["removals"]
    assert evidence["minimal"] is (
        len(evidence["removals"]) == len(evidence["constraints"])
        and all(r["status"] in ("OPTIMAL", "FEASIBLE") for r in evidence["removals"])
    )
    calibration = json.loads((HARD / "impossible" / "calibration.json").read_text(encoding="utf-8"))
    assert ref["reply"] == calibration[0]["reply"]
    assert "not a replayable proof log" in clash["proof_scope"]


@pytest.mark.parametrize("named,minimal,status", [
    (True, True, "INFEASIBLE"), (True, False, "UNKNOWN"), (False, False, "NOT_RUN"),
])
def test_relax_records_reply_evidence_without_hard_coded_flags(monkeypatch, named, minimal, status):
    relax = load_relax(monkeypatch)
    members = [{"kind": "constraint", "index": 12, "name": "skill_certified_0_night"}] if named else []
    evidence = {"constraints": members, "subset_status": status,
                "subset_infeasible": status == "INFEASIBLE", "minimal": minimal,
                "removals": [{"constraint": members[0], "status": "OPTIMAL"}] if minimal else []}
    reply = {"result": {"certificate": {"infeasibility": evidence}}}
    before = copy.deepcopy(reply)
    clash = relax.clash_from_reply(reply)
    assert clash["g6_named_conflicting_set"] is named
    assert clash["named_members"] == members
    for key in ("subset_status", "subset_infeasible", "minimal", "removals"):
        assert clash[key] == evidence[key]
    assert reply == before


def test_relax_does_not_invent_missing_evidence(monkeypatch):
    clash = load_relax(monkeypatch).clash_from_reply({"result": {"status": "INFEASIBLE"}})
    assert clash["author_identified"] is True
    assert clash["g6_named_conflicting_set"] is False
    assert clash["named_members"] == []
    assert not {"subset_status", "subset_infeasible", "minimal", "removals"}.intersection(clash)


def test_relax_saves_unexpected_set_then_stops(monkeypatch, tmp_path):
    relax = load_relax(monkeypatch)
    directory = tmp_path / "impossible"
    directory.mkdir()
    for name in ("problem.json", "model.json"):
        (directory / name).write_bytes((HARD / "impossible" / name).read_bytes())
    ref = reference()
    members = [{"kind": "constraint", "index": 0, "name": "hours_0"},
               {"kind": "constraint", "index": 1, "name": "overtime_0"}]
    ref["reply"]["result"]["certificate"] = {"infeasibility": {"constraints": members}}
    ref.pop("clash", None)
    ref.pop("relaxed", None)
    target = directory / "expected.json"
    target.write_text(json.dumps(ref), encoding="utf-8")
    monkeypatch.setattr(relax, "HERE", tmp_path)
    with pytest.raises(ValueError, match="unexpected G6 conflicting set"):
        relax.main()
    saved = json.loads(target.read_text(encoding="utf-8"))
    assert saved["reply"] == ref["reply"]
    assert saved["clash"]["named_members"] == members
    assert saved["clash"]["g6_named_conflicting_set"] is True
    assert "relaxed" not in saved
