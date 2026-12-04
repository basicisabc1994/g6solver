"""The impossible variant records the clash G6's own reply names, and nothing it does not name."""
from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

DEMO = Path(__file__).resolve().parents[2] / "examples" / "roster"
HARD = DEMO / "hard"
NAME = "skill_certified_0_night"


def load_relax(monkeypatch):
    monkeypatch.syspath_prepend(str(HARD))
    spec = importlib.util.spec_from_file_location("roster_relax", HARD / "relax.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def evidence(named, minimal, status):
    members = [{"kind": "constraint", "index": 4452, "name": NAME}] if named else []
    return {"constraints": members, "subset_status": status, "subset_infeasible": status == "INFEASIBLE",
            "minimal": minimal,
            "removals": [{"constraint": members[0], "status": "OPTIMAL"}] if minimal else []}


@pytest.mark.parametrize("named,minimal,status", [
    (True, True, "INFEASIBLE"), (True, False, "UNKNOWN"), (False, False, "NOT_RUN"),
])
def test_relax_records_what_the_reply_names(monkeypatch, named, minimal, status):
    relax = load_relax(monkeypatch)
    found = evidence(named, minimal, status)
    clash = relax.clash_from_reply({"result": {"certificate": {"infeasibility": found}}})
    assert clash["g6_named_conflicting_set"] is named
    assert clash["named_members"] == found["constraints"]
    for key in ("subset_status", "subset_infeasible", "minimal", "removals"):
        assert clash[key] == found[key]
    assert clash["author_identified"] is True


def test_relax_invents_nothing_when_the_reply_names_no_set(monkeypatch):
    relax = load_relax(monkeypatch)
    clash = relax.clash_from_reply({"result": {"status": "INFEASIBLE"}})
    assert clash["g6_named_conflicting_set"] is False
    assert clash["named_members"] == []
    assert not {"subset_status", "subset_infeasible", "minimal", "removals"} & set(clash)


def test_saved_reference_records_the_set_its_reply_names():
    ref = json.loads((HARD / "impossible" / "expected.json").read_text(encoding="utf-8"))
    found = ref["reply"]["result"]["certificate"]["infeasibility"]
    clash = ref["clash"]
    assert clash["g6_named_conflicting_set"] is True
    assert clash["named_members"] == found["constraints"]
    assert [m["name"] for m in clash["named_members"]] == [NAME]
    model = json.loads((HARD / "impossible" / "model.json").read_text(encoding="utf-8"))
    for member in clash["named_members"]:
        assert model["constraints"][member["index"]]["name"] == member["name"]
    assert clash["subset_status"] == found["subset_status"] == "INFEASIBLE"
    assert clash["minimal"] is found["minimal"] is True
    assert clash["removals"] == found["removals"]
    calibration = json.loads((HARD / "impossible" / "calibration.json").read_text(encoding="utf-8"))
    assert ref["reply"] == calibration[0]["reply"]
    assert "not a replayable proof log" in clash["proof_scope"]


def test_relax_records_an_unexpected_set_then_stops(tmp_path):
    directory = tmp_path / "impossible"
    directory.mkdir()
    for name in ("problem.json", "model.json"):
        shutil.copy(HARD / "impossible" / name, directory / name)
    other = {"kind": "constraint", "index": 0, "name": "something_else"}
    reply = {"result": {"status": "INFEASIBLE", "certificate": {"infeasibility": {
        "constraints": [other], "subset_status": "INFEASIBLE", "subset_infeasible": True,
        "minimal": False, "removals": []}}}}
    (directory / "expected.json").write_text(json.dumps({"reply": reply}), encoding="utf-8")
    run = subprocess.run([sys.executable, str(HARD / "relax.py"), "--directory", str(directory)],
                         capture_output=True, text=True, timeout=75)
    assert run.returncode != 0
    assert "unexpected G6 conflicting set" in run.stderr
    saved = json.loads((directory / "expected.json").read_text(encoding="utf-8"))
    assert saved["clash"]["named_members"] == [other]
    assert "relaxed" not in saved


def test_guide_says_what_g6_names():
    ref = json.loads((HARD / "impossible" / "expected.json").read_text(encoding="utf-8"))
    for path in (DEMO / "README.md", HARD / "CALIBRATION.md"):
        text = path.read_text(encoding="utf-8")
        assert "conflict core" not in text, path.name
        assert NAME in text, path.name
    calibration = (HARD / "CALIBRATION.md").read_text(encoding="utf-8")
    assert f"{ref['relaxed']['wall_seconds']:.6f} seconds" in calibration
