# SPDX-License-Identifier: Apache-2.0
"""FU2 repair 3: opaque collection ids, device selections and late patch grants."""
import json

import pytest

from g6.core.door import blocked_reply
from g6.harness import patch_review
from g6.mcp import mission
from g6.workforce import bench, calls, coding, repo_tests, truth

from . import test_wire_learn_fu2_repair1 as prior
from .test_wire_learn_fu2_repair1 import _grants, _submit_mcp

submitted_patch = prior.submitted_patch


@pytest.mark.parametrize("parameter", ["hello world", "a,b", "", "x/y", "caf\u00e9"])
def test_collected_parameter_is_opaque_but_caller_selection_is_checked(tmp_path, parameter):
    """Applying caller grammar to collected ids would erase available collection evidence."""
    node = f"tests/test_ids.py::test_ids[{parameter}]"
    report = tmp_path / "collection.json"
    report.write_text(json.dumps({"exit": 0, "root": str(tmp_path), "nodes": [node]}), encoding="utf-8")

    answer = repo_tests._read_collection(report, 0, tmp_path, evidence=({}, False))

    assert answer == {"status": "available", "nodes": [node]}
    assert repo_tests.shape_problem(node, "test").startswith("G6_E_INPUT_VALIDATION:")
    # Opaque means exact identity: a valid, differently spelled selection cannot match it.
    assert "tests/test_ids.py::test_ids[literal]" not in answer["nodes"]


DEVICE_COMPONENTS = ["CON", "prn", "Aux.txt", "nul", "COM1", "lpt9.py",
                     *[f"com{digit}.txt" for digit in range(2, 10)],
                     *[f"LPT{digit}" for digit in range(1, 9)]]


@pytest.mark.parametrize("door", ["bench", "bench-in-place", "truth", "in-place", "collection"])
@pytest.mark.parametrize("placement", ["{stem}", "tests/{stem}", "tests/{stem}/test_ids.py"])
@pytest.mark.parametrize("stem", DEVICE_COMPONENTS)
def test_device_selection_refuses_before_repository_reads_or_runner(tmp_path, monkeypatch, door, placement, stem):
    """A device component must fail lexically at every execution and collection door."""
    node = placement.format(stem=stem) + "::test_ids"

    def never(*args, **kwargs):
        pytest.fail("device selection reached a repository read, scratch folder, write or runner")

    monkeypatch.setattr(bench, "_repo", never)
    monkeypatch.setattr(bench, "_inside", never)
    monkeypatch.setattr(bench.confine, "run_folder", never)
    monkeypatch.setattr(bench, "_write", never)
    monkeypatch.setattr(truth, "_run_owned", never)
    monkeypatch.setattr(repo_tests, "inside", never)
    monkeypatch.setattr(repo_tests, "_bounded", never)
    if door.startswith("bench"):
        op = "run_tests_in_place" if door == "bench-in-place" else "run_tests"
        got = calls._registry_invoke("workforce", op, {"repo": "project", "tests": [node]}, venture="fixture")
        assert got["ok"] is False
        reason = got["error"]
    elif door == "truth":
        assert truth.run_isolated(node, tmp_path) is False
        assert truth.LAST_RUN["started"] is False
        reason = truth.LAST_RUN["refused"]
    else:
        with pytest.raises(repo_tests.RepoRefused) as caught:
            repo_tests._run(tmp_path, [node], roots=(), timeout_s=1, network=False,
                            collect_only=door == "collection", require_isolation=door == "collection")
        assert caught.value.code == "G6_E_INPUT_VALIDATION"
        reason = str(caught.value)
    assert reason.startswith("G6_E_INPUT_VALIDATION:")
    assert "device-name" in reason


@pytest.mark.parametrize("stage", ["freshness", "review", "post-review"])
def test_refused_submit_leaves_no_patch_grant(submitted_patch, monkeypatch, stage):
    """Recording before any remaining freshness or review refusal leaves reusable authority."""
    core, rig, mid = submitted_patch
    before = _grants(rig.wf)
    state = rig.wf.missions.get(mid), rig.wf.missions.events(mid), rig.wf.ledger.attempts(mid, "patch")
    changed = b"def double(x):\n    return 2 * x\n"
    handler = core.named
    if stage == "freshness":
        real = repo_tests.snapshot
        armed, snapshots = False, 0

        async def approve(*args):
            nonlocal armed
            armed = True
            return await core.named(*args)

        def snapshot_after_edit(*args, **kwargs):
            nonlocal snapshots
            if armed:
                snapshots += 1
                if snapshots == 3:
                    (rig.repo / "calc.py").write_bytes(changed)
            return real(*args, **kwargs)

        # Edit at the last pre-review freshness read, after the original early grant.
        handler = approve
        monkeypatch.setattr(repo_tests, "snapshot", snapshot_after_edit)
    elif stage == "review":
        monkeypatch.setattr(patch_review, "review_patch", lambda *a, **k: blocked_reply(
            "[G6_E_ISOLATION_UNAVAILABLE] fixture review refusal"))
    else:
        real = mission.review_reply.review

        def reviewed_then_edited(*args, **kwargs):
            found = real(*args, **kwargs)
            (rig.repo / "calc.py").write_bytes(changed)
            return found

        monkeypatch.setattr(mission.review_reply, "review", reviewed_then_edited)

    got = _submit_mcp(core, rig, mid, handler)

    assert got["completion_state"] == "blocked-escalated"
    assert rig.submitted == [] and len(rig.asked) == 1
    assert _grants(rig.wf) == before
    assert (rig.wf.missions.get(mid), rig.wf.missions.events(mid), rig.wf.ledger.attempts(mid, "patch")) == state


def test_successful_submit_records_exact_mission_patch_grant(submitted_patch):
    """Moving the record must still retain the exact grant on a successful submission."""
    core, rig, mid = submitted_patch
    before = _grants(rig.wf)

    got = _submit_mcp(core, rig, mid, core.named)

    assert got["mission"]["mission_id"] == mid
    assert rig.submitted == [{"calc.py": core.FIXED}]
    new = [grant["detail"] for grant in _grants(rig.wf) if grant not in before]
    assert len(new) == 1 and new[0]["mission_id"] == mid
    standard = coding.frozen(rig.wf, mid)
    snapshot = bench._repo(standard["snapshot"], rig.wf.venture_id)
    expected = bench._tree_digest(bench._replay_tree(snapshot, {"calc.py": core.FIXED}).items())
    assert new[0]["digest"] == expected
