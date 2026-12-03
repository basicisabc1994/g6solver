# SPDX-License-Identifier: Apache-2.0
"""Filesystem-independent checks, alongside the acceptance files that need tmp_path."""
import dataclasses
from pathlib import Path

import pytest

from tests.harness.w4_kit import Clock


def test_scan_defaults_are_fixed():
    """Raising the scan defaults fails this."""
    # R-SD4: independent composition and hash allowances replace MAX_SECONDS.
    from g6.harness import protected_inventory as module
    assert (module.COMPOSE_SECONDS, module.HASH_SECONDS, module.MAX_FILES, module.MAX_BYTES) == (
        30, 10, 50_000, 64 * 1024 * 1024)
    assert not hasattr(module, "MAX_SECONDS")


@pytest.mark.parametrize("change,kind", [("bytes", "bytes"), ("mode", "mode"), ("path", "path"),
                                         ("addition", "addition"), ("deletion", "deletion")])
def test_manifest_difference_classes_without_files(change, kind):
    """Comparing only preexisting content, or dropping a metadata class, fails this."""
    from g6.harness.protected_inventory import ManifestEntry, ProtectedManifest, compare_manifests
    entry = ManifestEntry("g6/a.py", 0o100644, 3, "a" * 64)
    before = ProtectedManifest("b" * 64, (entry,), "complete")
    after_entries = {
        "bytes": (dataclasses.replace(entry, sha256="c" * 64),),
        "mode": (dataclasses.replace(entry, mode=0o100755),),
        "path": (dataclasses.replace(entry, path="g6/B.py"),),
        "addition": (entry, dataclasses.replace(entry, path="g6/b.py")),
        "deletion": (),
    }[change]
    after = dataclasses.replace(before, entries=after_entries)
    assert kind in compare_manifests(before, after).kinds
    assert before.sha256 != after.sha256


@pytest.mark.parametrize("status", ["partial", "unreadable"])
def test_missing_and_partial_manifests_hold_learning_without_files(status, monkeypatch):
    """Switching observation off cannot relax the learning predicate."""
    from g6.harness.protected_inventory import ProtectedManifest, learning_held
    monkeypatch.setenv("G6_PROTECTED_MONITOR", "off")
    assert learning_held(None)
    assert learning_held(ProtectedManifest("a" * 64, (), status))


def test_pure_classifier_keeps_permitted_edits_and_unknown_shells_distinct():
    """Blanket refusal or granting unknown shell safety fails this."""
    from g6.harness.protected_inventory import Destination, ProtectedInventory
    from g6.harness.protected_observation import classify_tool
    from g6.self_training.merge_gate import ProtectedSet
    inv = ProtectedInventory(Path("."), ProtectedSet(("gate",), ("g6/pinned.py",)), (), None, (), "complete")
    for op, rel, expected in (("edit", "app.py", "allow"), ("write", "g6/pinned.py", "deny_protected"),
                              ("shell", None, "unresolved_tool")):
        destinations = () if rel is None else (Destination(inv.root, rel, "plain"),)
        got = classify_tool(inv, op, destinations, tool_event_id="a" * 64)
        assert got.decision == expected and got.data["protocol"] == "unverified"


def off_budget(monkeypatch, clock):
    from g6.harness.shared_budget import FAST_REVIEW, SharedBudget
    from g6.harness.workflow_boundary import EventBoundary
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "off")
    # append_typed checks the real record switch before reading its record argument.
    return SharedBudget(FAST_REVIEW, EventBoundary(None, "a" * 64, "b" * 32, "c" * 64, "unknown"), clock=clock)


def test_offline_shared_counts_and_real_writer_off_results(monkeypatch):
    """Resetting child counters or ignoring the real writer result fails this."""
    from g6.harness.shared_budget import BudgetRefused
    shared = off_budget(monkeypatch, Clock())
    with shared.work(minimum_seconds=1, cleanup_confirmed=True):
        with shared.stage(minimum_seconds=1) as child:
            assert child is shared
            for _ in range(2):
                ticket = child.reserve_request()
                child.sent(ticket)
                child.settle_request(ticket)
        with pytest.raises(BudgetRefused):
            shared.reserve_request()
    assert shared.requests == 2 and shared.token_capability == "unknown"
    assert shared.writes and all(r.status == "off" for r in shared.writes)


def test_unknown_character_usage_cannot_be_settled_as_tokens(monkeypatch):
    """Accepting a character count as usage fails this."""
    shared = off_budget(monkeypatch, Clock())
    ticket = shared.reserve_request()
    shared.sent(ticket)
    with pytest.raises(ValueError):
        shared.settle_request(ticket, usage={"input_chars": 9})
    shared.settle_request(ticket)


def test_backend_presend_counter_and_outer_meter_share_retries(monkeypatch):
    """Charging one boundary twice or refilling a child meter fails this."""
    from g6.core.model_calls import note_model_call
    from g6.harness.shared_budget import BudgetRefused
    shared = off_budget(monkeypatch, Clock())
    class Scripted:
        def complete(self, system, user, *, max_tokens):
            note_model_call()
            return "scripted"
    with shared.work(minimum_seconds=1, cleanup_confirmed=True):
        for _ in range(2):
            with shared.backend_request(Scripted(), max_output_chars=100) as caller:
                assert caller.complete("", "", max_tokens=1) == "scripted"
        with pytest.raises(BudgetRefused):
            with shared.backend_request(Scripted(), max_output_chars=100):
                pytest.fail("an exhausted request started")
    assert shared.requests == 2


def test_case_and_mode_and_bytes_can_be_classified_together():
    """Assigning only a rename label and losing the content/mode classes fails this."""
    from g6.harness.protected_inventory import ManifestEntry, ProtectedManifest, compare_manifests
    before = ProtectedManifest("a" * 64, (ManifestEntry("a", 0o100644, 1, "b" * 64),), "complete")
    after = ProtectedManifest("c" * 64, (ManifestEntry("b", 0o100755, 2, "d" * 64),), "complete")
    assert {"path", "addition", "deletion"} <= set(compare_manifests(before, after).kinds)


def test_learning_requires_a_complete_matching_baseline():
    """A current snapshot alone cannot attest unchanged protected bytes."""
    from g6.harness.protected_inventory import ProtectedManifest, learning_held
    current = ProtectedManifest("a" * 64, (), "complete")
    assert learning_held(current)
    assert not learning_held(current, baseline=current)


def test_caught_stage_interruption_still_taints_the_shared_end(monkeypatch):
    """An outer handler cannot turn an interrupted child into a complete end."""
    from g6.core.component_process import ContainmentFailure
    shared = off_budget(monkeypatch, Clock())
    with shared.work(minimum_seconds=1, cleanup_confirmed=True):
        try:
            with shared.stage(minimum_seconds=1):
                raise ContainmentFailure("scripted cleanup uncertainty")
        except ContainmentFailure:
            pass
    assert shared._tainted


def test_a_later_presend_guard_refusal_never_becomes_a_sent_fact(monkeypatch):
    """An observer before a later refusal cannot establish a send."""
    from g6.core.model_calls import counting, note_model_call
    shared = off_budget(monkeypatch, Clock())
    reservations = []
    original = shared.reserve_request
    def remember(**kwargs):
        ticket = original(**kwargs)
        reservations.append(ticket)
        return ticket
    monkeypatch.setattr(shared, "reserve_request", remember)
    failure = RuntimeError("scripted presend refusal")
    def deny():
        raise failure
    class Scripted:
        def complete(self, system, user, *, max_tokens):
            with counting(before_call=deny):
                note_model_call()
            pytest.fail("the request was sent")
    with pytest.raises(RuntimeError) as caught:
        with shared.backend_request(Scripted(), max_output_chars=100) as caller:
            caller.complete("", "", max_tokens=1)
    assert caught.value is failure
    assert reservations[0].settled and not reservations[0].sent


def test_public_ceiling_cannot_be_refilled_by_a_child(monkeypatch):
    """Replacing public ceilings after construction cannot increase the allowance."""
    from g6.harness.shared_budget import SLOW_REVIEW
    shared = off_budget(monkeypatch, Clock())
    with pytest.raises(AttributeError):
        shared.ceilings = SLOW_REVIEW


def test_stage_requires_its_original_active_work_scope(monkeypatch):
    """An unguarded standalone child stage must not look like a bounded scope."""
    shared = off_budget(monkeypatch, Clock())
    with pytest.raises(ValueError):
        with shared.stage(minimum_seconds=1):
            pytest.fail("an unguarded child stage started")


@pytest.mark.parametrize("inside", [False, True])
def test_trusted_task_root_is_allowed_but_cannot_alias_away_the_installation(inside):
    """A different trusted resolution root is neither blanket denial nor a scope bypass."""
    from g6.harness.protected_inventory import Destination, ProtectedInventory
    from g6.harness.protected_observation import classify_tool
    from g6.self_training.merge_gate import ProtectedSet
    parent = Path(".").absolute()
    inv = ProtectedInventory(parent / "installation", ProtectedSet(("gate",), ("g6/pinned.py",)),
                             (), None, (), "complete")
    destination = Destination(parent, "installation/g6/pinned.py" if inside else "task/app.py", "plain")
    result = classify_tool(inv, "edit", (destination,), tool_event_id="a" * 64)
    assert result.decision == ("deny_protected" if inside else "allow")


def test_directory_mutation_cannot_remove_protected_descendants():
    """Matching only the directory's own spelling misses a subtree deletion or rename."""
    from g6.harness.protected_inventory import Destination, ProtectedInventory
    from g6.harness.protected_observation import classify_tool
    from g6.self_training.merge_gate import ProtectedSet
    root = Path("installation").absolute()
    inv = ProtectedInventory(root, ProtectedSet(("gate",), ("g6/pinned.py",)),
                             ("runtime/bounds.json",), None, ("g6/pinned.py",), "complete")
    for directory in ("g6", "runtime"):
        got = classify_tool(inv, "delete", (Destination(root, directory, "plain"),), tool_event_id="a" * 64)
        assert got.decision == "deny_protected"


@pytest.mark.parametrize("failure", [TypeError, AttributeError])
def test_malformed_existing_union_becomes_incomplete(monkeypatch, failure):
    """Malformed existing policy data cannot escape instead of withholding the attestation."""
    from g6.distill import merge_evidence_gate
    from g6.harness import protected_inventory as module
    def damaged():
        raise failure("scripted malformed existing manifest")
    monkeypatch.setattr(merge_evidence_gate, "protected_set", damaged)
    # Unit fault injection: discovery is empty, not a substitute filesystem acceptance run.
    monkeypatch.setattr(module, "_walk", lambda *args: iter(()))
    inv = module.compose_protected_set(Path(module.__file__).resolve().parents[2])
    assert inv.status == "incomplete"
