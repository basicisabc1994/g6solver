# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Learning consolidation (1.0 wave 3, part W3b): reproductions a home already ran become replay-selection versions.

A selection is a proposal: ``proposed`` at A0, with its parents, never a verifier. Nothing is overwritten; a replay
that does not authenticate leaves the old head where it was. Same stand-ins as ``test_learning_intake``; no model is
called and consolidation runs no check."""
from __future__ import annotations

import hashlib

from g6.core.ledger import digest
from g6.distill import acceptance_gate as gate
from g6.distill.ledger import Stores
from g6.distill.library import Library
from g6.distill.records import LibraryEntry, ReplayMethodManifest, VerifierCandidate
from g6.harness import review_memory as rm
from g6.harness import session_frame as sf
from tests.harness.test_learning_intake import SCALE, check, rig  # noqa: F401

CHECK = ("c-scale", "test_scale_kept.py", SCALE)


def entries():
    return [e for e in Stores().for_model(LibraryEntry).list() if e.purpose == "replay_selection"]


def manifest_of(entry):
    candidate = Stores().for_model(VerifierCandidate).get(entry.candidate_id)
    return candidate, Stores().for_model(ReplayMethodManifest).get(candidate.body)


def test_consolidation_runs_once_per_five_invocations_and_publishes_a_proposal(rig, monkeypatch):
    rig.review([check(*CHECK, test="test_scale")])
    for _ in range(3):
        rig.review()
    assert rig.of("consolidation_finished") == [] and entries() == []

    runs = len(rig.runs)
    rig.review()   # the fifth invocation
    [finished] = rig.of("consolidation_finished")
    assert finished["status"] == "complete" and finished["examined"] == 5 and finished["grouped"] == 4
    assert finished["before_manifest_sha256"] != finished["after_manifest_sha256"]
    assert [m["moment"] for m in rig.of("memory_manifest")] == ["before", "after"]
    assert len(rig.runs) == runs + 2   # the review's own rerun; consolidation ran nothing

    [entry] = entries()
    assert (entry.status, entry.authority, entry.purpose, entry.version, entry.parents) == (
        "proposed", "A0", "replay_selection", 1, [])
    candidate, manifest = manifest_of(entry)
    assert candidate.form == "replay_only" and candidate.model_calls == 0 and candidate.synthesised_by.kind == "template"
    assert manifest.scope_id == rm.scope_id() and manifest.check_sha256 == rig.rows()[0]["check"]["sha256"]
    assert manifest.outcome_row_digests == [digest(row) for row in rig.rows()]
    assert set(manifest.consistency_receipt_digests) <= {r[k] for r in rig.rows() for k in ("receipt", "base_receipt")}
    assert manifest.symbol_key_digests == [rig.rows()[0]["custody"]["symbols"][0]["key"]]
    [version] = rig.of("knowledge_version")
    assert (version["entry_sha256"], version["status"], version["form"], version["reason"], version["version"]) == (
        entry.entry_id, "proposed", "replay_only", "new", 1)
    assert "previous_sha256" not in version

    # W3 test 14: a selection chooses reruns; it is never an active verifier and the general gate refuses it.
    assert gate._active([entry]) == [] and Library().by_status("admitted") == []
    monkeypatch.setattr(gate, "_registration", lambda *a, **k: None)   # past the registration, to the entry itself
    for operation in (gate.recheck, gate.promote, gate.restore):
        result = operation(entry.entry_id, Library(), "")
        assert result.verdict in {"block", "refuse"} and "replay" in " ".join(result.reasons)
    assert entries() == [entry]


def test_a_later_replay_adds_a_version_with_its_parent_and_overwrites_nothing(rig):
    """W3 test 6. The old entry and manifest stay stored as they were; the new head names them as parents."""
    rig.review([check(*CHECK, test="test_scale")])
    with sf.use(rig.frame):
        rm.consolidate(rig.frame, rig.repo)
        [first] = entries()
        assert rm.consolidate(rig.frame, rig.repo)["superseded"] == 0 and entries() == [first]   # nothing new: no write
        rig.review()
        rm.consolidate(rig.frame, rig.repo)
    old, new = entries()
    assert old == first and (new.version, new.parents, new.status, new.authority) == (2, [old.entry_id], "proposed",
                                                                                      "A0")
    assert manifest_of(new)[1].parent_manifest_digests == [manifest_of(old)[1].content_id]
    assert manifest_of(new)[0].lineage == [old.entry_id]
    reasons = [(v["reason"], v.get("previous_sha256")) for v in rig.of("knowledge_version")]
    assert reasons == [("new", None), ("replay_pass", old.entry_id)]
    assert [f["superseded"] for f in rig.of("consolidation_finished")] == [0, 0, 1]


def test_a_replay_that_does_not_authenticate_leaves_the_old_head(rig):
    """W3 test 6. One row that its receipts do not admit holds the whole publication; nothing is written."""
    rig.review([check(*CHECK, test="test_scale")])
    with sf.use(rig.frame):
        rm.consolidate(rig.frame, rig.repo)
    [head] = entries()
    rig.review()
    good = list(rig.rows())
    failures = [f.record_id for f in rig.failures()]
    arguments = dict(scope_id=rm.scope_id(), judge_descriptor_digest=rm._judge(good[0]), failures=failures,
                     derivation_digest="d" * 64, created_at="2026-12-06T00:00:00Z")

    forged = {**good[1], "receipt": "f" * 64}
    for rows, allowed, why in (([good[0], forged], lambda: True, "does not authenticate"),
                               (good, lambda: False, "learning is held"),
                               (good, lambda: 1, "learning is held"),
                               ([{**good[0], "custody": {**good[0]["custody"], "scope_id": "e" * 64}}], lambda: True,
                                "outside this scope"),
                               (good, lambda: True, "no stored intake record")):
        answer = gate.publish_replay_selection(rows=rows, learning_allowed=allowed, **{
            **arguments, **({"failures": ["0" * 64]} if "intake" in why else {})})
        assert answer.status == "held" and why in answer.reason, answer
        assert entries() == [head]

    published = gate.publish_replay_selection(rows=good, learning_allowed=lambda: True, **arguments)
    assert published.status == "published" and published.previous == head and entries() == [head, published.entry]
    again = gate.publish_replay_selection(rows=good, learning_allowed=lambda: True, **arguments)
    assert again.status == "duplicate" and len(entries()) == 2


def test_two_expectations_for_one_test_stay_separate_proposals(rig):
    """W3 test 6. A changed expectation for the same test is a contradiction to show, never a replacement."""
    other = SCALE.replace("== 4", "== 5")
    rig.outcomes[(other, False)] = "failed"
    rig.review([check(*CHECK, test="test_scale")])
    rig.review([check("c-scale-2", "test_scale_kept.py", other, test="test_scale")])
    with sf.use(rig.frame):
        rm.consolidate(rig.frame, rig.repo)
    first, second = sorted(entries(), key=lambda e: manifest_of(e)[1].check_sha256 != digest_of(SCALE))
    assert first.parents == [] and second.parents == [] and {first.status, second.status} == {"proposed"}
    assert {manifest_of(e)[1].check_sha256 for e in (first, second)} == {digest_of(SCALE), digest_of(other)}
    assert sorted(v["reason"] for v in rig.of("knowledge_version")) == ["contradiction", "contradiction"]


def digest_of(text):
    return hashlib.sha256(text.encode()).hexdigest()


def test_consolidation_is_bounded_and_says_when_it_is_partial(rig, monkeypatch):
    other = "from calc import scale\n\n\ndef test_scale_three():\n    assert scale(3) == 6\n"
    rig.review([check(*CHECK, test="test_scale"),
                check("c-three", "test_scale_three.py", other, test="test_scale_three")])
    monkeypatch.setattr(rm, "CONSOLIDATE_RECEIPTS", 2)   # room for one method's replay receipts
    with sf.use(rig.frame):
        found = rm.consolidate(rig.frame, rig.repo)
    assert found["status"] == "partial" and len(entries()) == 1

    ticks = iter(range(0, 10_000, 40))
    with sf.use(rig.frame):
        late = rm.consolidate(rig.frame, rig.repo, clock=lambda: float(next(ticks)))   # past its thirty seconds
    assert late["status"] == "partial" and len(entries()) == 1


def test_round_summary_gives_digests_and_counts_only(rig):
    rig.review([check(*CHECK, test="test_scale")])
    [summary] = rm.round_summary("a" * 64)
    assert summary["count"] == 1 and summary["round_id"] == "a" * 64 and summary["kind"] == "missed_defect"
    assert summary["failures"] == (rig.failures()[0].record_id,)
    text = repr(dict(summary))
    assert "scale" not in text and "calc" not in text and "assert" not in text and str(rig.repo) not in text
