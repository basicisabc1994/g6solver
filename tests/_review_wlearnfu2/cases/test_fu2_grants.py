"""Review wlearn-fu 2, questions (a) and (b): the patch grant pair (base HEAD, patch-tree digest) through the product
door (api.allow_execution with mission_id and files), and the replay that must run exactly what it covers."""
import pytest

import fu2_helpers as h
from g6.workforce import api, coding, coding_learning as cl

PROBE = {"module": "policy.py", "function": "accepts", "input": 3, "expected": True}
OTHER = b"def accepts(x):\n    return x > 100\n"

pytestmark = pytest.mark.skipif(not h.door_takes_a_patch(), reason="this revision's door takes no patch grant")


def _grant(wf, mid, files):
    return api.allow_execution(wf, "project", lambda lines: "Ada", mission_id=mid, files=files)


def test_a_patch_grant_does_not_authorize_a_later_different_patch(tmp_path, monkeypatch):
    wf = h.bind(tmp_path, monkeypatch)
    mid, standard, _ = h.frozen_world(wf, {"policy.py": h.BASE}, permitted=["policy.py"])
    got = _grant(wf, mid, {"policy.py": h.PATCH.decode()})
    assert (got["revision"], got["digest"]) == (h.REVISION, h.tree_digest({"policy.py": h.PATCH}))
    h.never_materialized(monkeypatch)
    result = cl._replay(wf, standard, PROBE, {"policy.py": OTHER.decode()})
    # Either refusal code is the design (MOVED only when the baseline itself is allowed): the point is nothing ran.
    assert result["executed"] is False
    assert result["reason"].startswith((h.CHANGED, "G6_E_WORKFORCE_PROBE_EXECUTION_NOT_ALLOWED:"))


def test_a_patch_grant_names_its_mission_in_the_same_venture(tmp_path, monkeypatch):
    mine = h.bind(tmp_path, monkeypatch)
    mid, _, _ = h.frozen_world(mine, {"policy.py": h.BASE}, permitted=["policy.py"])
    other = h.bind(tmp_path, monkeypatch, venture="other")
    with pytest.raises((ValueError, LookupError)):
        api.allow_execution(other, "project", lambda lines: pytest.fail("another venture's mission was offered"),
                            mission_id=mid, files={"policy.py": h.PATCH.decode()})
    assert list(other.missions.scope.evidence(other.venture_id, kind=coding.EXECUTION_ALLOWED)) == []


def test_a_patch_grant_for_another_repository_is_refused(tmp_path, monkeypatch):
    wf = h.bind(tmp_path, monkeypatch)
    mid, _, _ = h.frozen_world(wf, {"policy.py": h.BASE}, permitted=["policy.py"])
    with pytest.raises(ValueError):
        api.allow_execution(wf, "elsewhere", lambda lines: pytest.fail("another repository's grant was offered"),
                            mission_id=mid, files={"policy.py": h.PATCH.decode()})


def test_crlf_and_bom_bytes_are_granted_and_run_exactly(tmp_path, monkeypatch):
    """The MCP door reads the working tree's bytes and decodes them; the replay re-encodes the patch text. CRLF and a
    BOM must survive both, so the tree that runs is the granted tree byte for byte."""
    wf = h.bind(tmp_path, monkeypatch)
    mid, standard, _ = h.frozen_world(wf, {"policy.py": h.BASE, "notes.txt": b"a\r\nb\r\n"}, permitted=["policy.py"])
    text = "﻿def accepts(x):\r\n    return False\r\n"
    got = _grant(wf, mid, {"policy.py": text})
    granted = {"policy.py": text.encode("utf-8"), "notes.txt": b"a\r\nb\r\n"}
    assert got["digest"] == h.tree_digest(granted)
    seen = h.executing(monkeypatch)
    # LEAD NOTE 2026-12-10 (wlearn-fu2 repair 2, FU2R1-2): the patch grant replays with mission_id.
    result = cl._replay(wf, {**standard, "mission_id": mid}, PROBE, {"policy.py": text})
    assert result["executed"] is True and result["value"] is False
    assert seen == [granted]


def test_a_grant_shows_both_values_it_records(tmp_path, monkeypatch):
    """What the person reads (lines) names the base HEAD and the patch-tree digest that the evidence row records."""
    wf = h.bind(tmp_path, monkeypatch)
    mid, _, _ = h.frozen_world(wf, {"policy.py": h.BASE}, permitted=["policy.py"])
    shown = []
    api.allow_execution(wf, "project", lambda lines: shown.extend(lines) or "Ada", mission_id=mid,
                        files={"policy.py": h.PATCH.decode()})
    [row] = [e["detail"] for e in wf.missions.scope.evidence(wf.venture_id, kind=coding.EXECUTION_ALLOWED)]
    assert row["revision"] == h.REVISION and row["digest"] == h.tree_digest({"policy.py": h.PATCH})
    assert any(h.REVISION in line and row["digest"] in line for line in shown)
    assert row["lines"] == shown
