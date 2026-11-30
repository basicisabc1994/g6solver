# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Review w4f1 controls that PASS on af1303b9 and pin behaviour the change's own tests leave free.

Each test names the one-line mutation of the new code that every test of the change survives (run with the five test
files against that mutation: all 101 pass) and that this test fails on. They are offered as tests to adopt.
"""
import pytest

from tests.harness.w4_kit import Clock, boundary, installation, typed_events  # noqa: F401


def _budget(boundary, clock):
    from g6.harness.shared_budget import FAST_REVIEW, SharedBudget
    return SharedBudget(FAST_REVIEW, boundary, clock=clock)


class Noting:
    def __init__(self):
        self.sends = 0

    def complete(self, system, user, *, max_tokens):
        from g6.core.model_calls import note_model_call
        note_model_call()
        self.sends += 1
        return "offline"


# -- the wall deadline ------------------------------------------------------------------------------------------------

def test_pin_a_child_stage_is_refused_at_the_deadline(boundary):
    """Mutation survived: stage() without require_time."""
    from g6.harness.shared_budget import BudgetRefused
    clock = Clock()
    shared = _budget(boundary, clock)
    with shared.work(minimum_seconds=1, cleanup_confirmed=True):
        clock.now = 60
        with pytest.raises(BudgetRefused):
            with shared.stage(minimum_seconds=0):
                pytest.fail("a stage started at the deadline")


def test_pin_a_runner_attempt_is_refused_at_the_deadline(boundary):
    """Mutation survived: reserve_run() without require_time."""
    from g6.harness.shared_budget import BudgetRefused
    clock = Clock()
    shared = _budget(boundary, clock)
    clock.now = 60
    with pytest.raises(BudgetRefused):
        shared.reserve_run(minimum_seconds=0)
    assert shared.runs == 0


def test_pin_a_reserved_request_cannot_be_marked_sent_after_the_deadline(boundary):
    """Mutation survived: sent() without require_time(0)."""
    from g6.harness.shared_budget import BudgetRefused
    clock = Clock()
    shared = _budget(boundary, clock)
    ticket = shared.reserve_request()
    clock.now = 61
    with pytest.raises(BudgetRefused):
        shared.sent(ticket)
    assert not ticket.sent


def test_pin_the_guard_refuses_a_reserved_request_noted_after_the_deadline(boundary):
    """Mutation survived: _before_send without require_time(0). The request was reserved in time; its send is
    noted late, by a route that does not pass the local meter."""
    from g6.harness.shared_budget import BudgetRefused
    clock = Clock()
    shared, backend = _budget(boundary, clock), Noting()
    with pytest.raises(BudgetRefused):
        with shared.backend_request(backend, max_output_chars=100):
            clock.now = 61
            backend.complete("", "", max_tokens=1)
    assert backend.sends == 0


def test_pin_the_local_meter_gets_only_the_remaining_time(boundary):
    """Mutation survived: max_wall_clock_s=self.ceilings.seconds (a fresh full window for each context)."""
    clock = Clock()
    shared = _budget(boundary, clock)
    clock.now = 50
    with shared.backend_request(Noting(), max_output_chars=100) as caller:
        assert caller.budget.max_wall_clock_s == 10


def test_pin_an_overrun_first_seen_at_the_end_is_recorded_as_a_breach(boundary):
    """Mutation survived: work() without observe_overruns() before its end snapshot."""
    clock = Clock()
    shared = _budget(boundary, clock)
    with shared.work(minimum_seconds=1, cleanup_confirmed=True):
        clock.now = 61
    events = typed_events(boundary)
    assert [(e.data["category"], e.data["action"]) for e in events if e.kind == "limit_reached"] == [("time", "breach")]
    assert events[-1].kind == "budget_snapshot" and events[-1].data["complete"] is False


def test_pin_a_later_snapshot_past_the_deadline_is_not_complete(boundary):
    """Mutation survived: snapshot() without the deadline condition."""
    clock = Clock()
    shared = _budget(boundary, clock)
    with shared.work(minimum_seconds=1, cleanup_confirmed=True):
        pass
    assert typed_events(boundary)[-1].data["complete"] is True
    clock.now = 61
    shared.snapshot(complete=True)
    assert typed_events(boundary)[-1].data["complete"] is False


# -- ceilings, runs, usage ----------------------------------------------------------------------------------------------

@pytest.mark.parametrize("values", [(301, 10, 30), (300, 11, 30), (300, 10, 31)])
def test_pin_ceilings_cannot_exceed_the_fixed_maximum(boundary, values):
    """Mutation survived: the fixed-maximum check removed from SharedBudget.__init__."""
    from g6.harness.shared_budget import Ceilings, SharedBudget
    with pytest.raises(ValueError):
        SharedBudget(Ceilings(*values), boundary)


@pytest.mark.parametrize("values", [(0, 1, 1), (-1, 1, 1), (float("nan"), 1, 1), (60, -1, 1), (60, 1.5, 1),
                                    (60, True, 1), (60, 1, -1)])
def test_pin_ceilings_are_validated(values):
    """Mutation survived: Ceilings.__post_init__ replaced by pass."""
    from g6.harness.shared_budget import Ceilings
    with pytest.raises(ValueError):
        Ceilings(*values)


def test_pin_settled_runs_leave_a_complete_end_and_an_unsettled_one_does_not(boundary):
    """Mutation survived: settle_run() body replaced by pass."""
    shared = _budget(boundary, Clock())
    with shared.work(minimum_seconds=1, cleanup_confirmed=True):
        shared.settle_run(shared.reserve_run(minimum_seconds=1), cleanup_confirmed=True)
    assert typed_events(boundary)[-1].data["complete"] is True
    other = _budget(boundary, Clock())
    with other.work(minimum_seconds=1, cleanup_confirmed=True):
        other.reserve_run(minimum_seconds=1)
    assert typed_events(boundary)[-1].data["complete"] is False


def test_pin_provider_usage_needs_an_observed_send(boundary):
    """Mutation survived: settle_request accepting usage for a request never sent."""
    shared = _budget(boundary, Clock())
    ticket = shared.reserve_request()
    with pytest.raises(ValueError):
        shared.settle_request(ticket, usage={"input_tokens": 1})
    shared.settle_request(ticket)


def test_pin_a_previous_usage_receipt_is_not_attributed_to_a_failed_send(boundary):
    """Mutation survived: 'usage is not old_usage' dropped, so the last call's receipt is charged again."""
    class Failing(Noting):
        last_usage = {"input_tokens": 7, "output_tokens": 5}

        def complete(self, system, user, *, max_tokens):
            super().complete(system, user, max_tokens=max_tokens)
            raise RuntimeError("the provider did not answer")

    shared = _budget(boundary, Clock())
    with pytest.raises(RuntimeError):
        with shared.backend_request(Failing(), max_output_chars=100) as caller:
            caller.complete("", "", max_tokens=1)
    settled = [e.data for e in typed_events(boundary) if e.kind == "request_observed"
               and e.data["stage"] == "settled"]
    assert len(settled) == 1 and settled[0]["accounting"] == "unavailable" and "input_tokens" not in settled[0]


# -- the inventory ----------------------------------------------------------------------------------------------------

def test_pin_a_removed_import_does_not_shrink_the_scanned_scope(installation, monkeypatch):
    """Mutation survived: scan_manifest using the fresh union alone instead of frozen | fresh."""
    from g6.distill import protection_gate
    from g6.harness.protected_inventory import compare_manifests, compose_protected_set, scan_manifest
    inv = compose_protected_set(installation, attachments=("runtime/bounds.json",))
    before = scan_manifest(inv)
    assert "g6/sample/consumer.py" in {e.path for e in before.entries}
    sources = dict(protection_gate.package_sources())
    sources["src/g6/sample/consumer.py"] = "x = 1\n"                       # the import that made it a consumer is gone
    (installation / "g6/sample/consumer.py").write_text("x = 1\n", encoding="utf-8", newline="\n")
    monkeypatch.setattr(protection_gate, "package_sources", lambda: sources)
    after = scan_manifest(inv)
    assert "g6/sample/consumer.py" in {e.path for e in after.entries}
    assert compare_manifests(before, after).kinds == ("bytes",)


def test_pin_a_missing_attachment_withholds_completeness(installation):
    """Mutation survived: the 'attachment does not exist -> incomplete' branch removed."""
    from g6.harness.protected_inventory import compose_protected_set, learning_held, scan_manifest
    inv = compose_protected_set(installation, attachments=("runtime/bounds.json", "runtime/STOP"))
    assert inv.status == "incomplete" and "runtime/STOP" in inv.attachments
    assert learning_held(scan_manifest(inv), baseline=scan_manifest(inv))


def test_pin_discovery_reads_draw_on_the_byte_allowance(installation, monkeypatch):
    """Mutation survived: the source-discovery sizes no longer added to the side's byte count."""
    from g6.harness import protected_inventory as module
    inv = module.compose_protected_set(installation, attachments=("runtime/bounds.json",))
    hashed = module.scan_manifest(inv).bytes
    discovery = sum(p.stat().st_size for p in (installation / "g6").rglob("*.py"))
    assert hashed > 0 and discovery > 0
    monkeypatch.setattr(module, "MAX_BYTES", hashed + discovery - 1)
    assert module.scan_manifest(inv).status == "partial"
    monkeypatch.setattr(module, "MAX_BYTES", hashed + discovery)
    assert module.scan_manifest(inv).status == "complete"


def test_pin_bytecode_caches_are_not_manifest_entries(installation):
    """Mutation survived: the in_cache exclusion removed from scan_manifest."""
    from g6.harness.protected_inventory import compose_protected_set, scan_manifest
    cache = installation / "g6" / "sample" / "__pycache__"
    cache.mkdir()
    (cache / "rule_gate.cpython-312.pyc").write_bytes(b"generated")
    manifest = scan_manifest(compose_protected_set(installation, attachments=("runtime/bounds.json",)))
    assert manifest.status == "complete" and all("__pycache__" not in e.path for e in manifest.entries)


def test_pin_an_unknown_stage_is_refused_by_the_classifier(installation):
    """Mutation survived: the stage literal check removed from classify_tool."""
    from g6.harness.protected_inventory import compose_protected_set
    from g6.harness.protected_observation import classify_tool
    inv = compose_protected_set(installation, attachments=("runtime/bounds.json",))
    with pytest.raises(ValueError):
        classify_tool(inv, "write", (), tool_event_id="a" * 64, stage="during")
