# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Review-2 regressions: real meter/reader with existing isolated writer decisions."""
from pathlib import Path
import io

import pytest

from g6.harness import protected_inventory as inventory
from tests.harness.test_w4_repair import injected_entry, metadata, request_stages
from tests.harness.test_w4_repair import observed_budget  # noqa: F401
from tests.workflow.test_typed_writer_units import memory_writer  # noqa: F401


class Noting:
    def complete(self, system, user, *, max_tokens):
        from g6.core.model_calls import note_model_call
        note_model_call()
        return "offline"


def test_resolution_runtime_error_withholds_inventory(monkeypatch):
    """W4G-8: omit RuntimeError from composition's catch and a link-loop escapes."""
    import g6
    root = Path(g6.__file__).absolute().parents[1]
    def fail(path, *args, **kwargs):
        raise RuntimeError("injected resolution loop")
    monkeypatch.setattr(Path, "resolve", fail)
    got = inventory.compose_protected_set(root, workflow_root=root.parent / "record")
    assert got.status == "incomplete" and not got.paths


@pytest.mark.parametrize("cross_mode", [0o100666, 0o100777])
def test_cross_kind_identity_uses_only_file_type(monkeypatch, cross_mode):
    """W4G-2: whole cross-kind mode would refuse an unchanged executable name."""
    entry = injected_entry(monkeypatch, opened=metadata(st_mode=cross_mode, st_ctime_ns=50),
                           read=metadata(st_mode=cross_mode, st_ctime_ns=50))
    assert entry.length == 3 and entry.mode == 0o100644


@pytest.mark.parametrize("checkpoint", ["opening", "reading", "after"])
def test_same_kind_identity_still_compares_permission_bits(monkeypatch, checkpoint):
    """W4G-2: discarding permission bits from like-kind observations loses drift."""
    changed = metadata(st_mode=0o100755)
    kwargs = {"opening": {"opening_path": changed},
              "reading": {"read": metadata(st_mode=0o100755, st_ctime_ns=50)},
              "after": {"final_path": changed}}[checkpoint]
    with pytest.raises(inventory.PathRefused):
        injected_entry(monkeypatch, **kwargs)


def test_higher_root_asks_union_in_package_coordinates(monkeypatch):
    """W4G-3: root-relative lib/site-packages/g6 is not a union coordinate."""
    import g6
    from g6.self_training.merge_gate import ProtectedSet
    root = Path("synthetic").absolute()
    monkeypatch.setattr(g6, "__file__", str(root / "lib/site-packages/g6/__init__.py"))
    inv = inventory.ProtectedInventory(root, ProtectedSet(("gate",), ("g6/pinned.dat",)),
                                       (), None, (), "complete")
    assert inv.protects("lib/site-packages/g6/pinned.dat")
    assert not inv.protects("lib/site-packages/g6/free.dat")


@pytest.mark.parametrize("missing", ["bound", "attachment"])
def test_missing_required_scan_member_withholds_completeness(monkeypatch, missing):
    """W4G-1: an empty listing cannot attest a required file or directory."""
    import g6
    from g6.distill import merge_evidence_gate
    from g6.self_training.merge_gate import ProtectedSet
    root = Path(g6.__file__).absolute().parents[1]
    policy = ProtectedSet(("gate",), ("g6/pinned.dat",))
    inv = inventory.ProtectedInventory(root, policy, ("missing-attachment",) if missing == "attachment" else (),
                                       None, (), "complete")
    monkeypatch.setattr(inventory, "_walk", lambda *args: iter(()))
    monkeypatch.setattr(merge_evidence_gate, "protected_set", lambda: policy)
    if missing == "attachment":
        monkeypatch.setattr(inventory, "_bound_paths", lambda *args: ())
    got = inventory.scan_manifest(inv)
    assert got.status == "partial" and inventory.learning_held(got, baseline=got)


def test_walk_allows_unprotected_second_name(monkeypatch):
    """W4G-5: nlink alone cannot disqualify an unprotected walk entry."""
    from g6.core.reading import Listed
    root = Path("synthetic").absolute()
    listing = [Listed("task.txt", metadata(st_nlink=2))]
    monkeypatch.setattr(inventory, "contained", lambda *a, **k: root)
    monkeypatch.setattr(inventory, "walk", lambda *a: iter([(str(root), [], listing)]))
    assert list(inventory._walk(root, inventory._Scan())) == [("task.txt", True)]


def test_unprotected_refused_name_does_not_make_inventory_unsafe(monkeypatch):
    """W4G-4: an unrelated certificate bundle is neither read nor a member."""
    import g6
    from g6.core.reading import Listed
    from g6.distill import merge_evidence_gate
    from g6.self_training.merge_gate import ProtectedSet
    root = Path("synthetic").absolute()
    package = root / "g6"
    monkeypatch.setattr(g6, "__file__", str(package / "__init__.py"))
    monkeypatch.setattr(inventory, "contained", lambda base, *a, **k: base)
    def listing(base):
        bound = (str(package), [], [Listed("pinned.dat", metadata())])
        return iter([bound] if base == package else
                    [(str(root), [], [Listed("cacert.pem", metadata())]), bound])
    monkeypatch.setattr(inventory, "walk", listing)
    monkeypatch.setattr(merge_evidence_gate, "protected_set", lambda: ProtectedSet(("gate",), ("g6/pinned.dat",)))
    got = inventory.compose_protected_set(root, workflow_root=root.parent / "record")
    assert got.status == "complete" and got.paths == ("g6/pinned.dat",) and not got.unsafe


def test_secret_discovery_input_is_refused_before_factory(monkeypatch):
    """W4G-4: removing the discovery preflight must not open a refused source."""
    import g6
    from g6.core.reading import Listed
    from g6.distill import merge_evidence_gate
    root = Path(g6.__file__).absolute().parents[1]
    monkeypatch.setattr(inventory, "_walk", lambda *a: iter(((Listed(".env-folder/input.py", metadata()), True),)))
    def factory():
        pytest.fail("refused discovery input reached the reader")
    monkeypatch.setattr(merge_evidence_gate, "protected_set", factory)
    got = inventory.compose_protected_set(root, workflow_root=root.parent / "record")
    assert got.status == "unsafe" and got.unsafe


def test_protected_secret_scan_member_is_refused_before_hash(monkeypatch):
    """W4G-4: a protected non-discovery file with a refused name is never hashed."""
    import g6
    from g6.core.reading import Listed
    from g6.distill import merge_evidence_gate
    from g6.self_training.merge_gate import ProtectedSet
    root = Path(g6.__file__).absolute().parents[1]
    policy = ProtectedSet(("gate",), ("g6/pinned.pem",))
    # R-SD2: _walk yields names relative to the package top.
    monkeypatch.setattr(inventory, "_walk", lambda *a: iter(((Listed("pinned.pem", metadata()), True),)))
    monkeypatch.setattr(merge_evidence_gate, "protected_set", lambda: policy)
    monkeypatch.setattr(inventory, "_entry", lambda *a, **k: pytest.fail("refused member reached the reader"))
    inv = inventory.ProtectedInventory(root, policy, (), None, (), "complete")
    got = inventory.scan_manifest(inv)
    assert got.status == "unreadable" and got.unsafe and not got.entries


@pytest.mark.parametrize("reverse", [False, True])
def test_nested_imports_are_charged_once_in_either_exit_order(observed_budget, reverse):
    """W4G-11.4: nested exits must not each bill the same child import."""
    from g6.core import model_calls
    shared, _ = observed_budget
    first = shared.backend_request(Noting(), max_output_chars=100)
    second = shared.backend_request(Noting(), max_output_chars=100)
    # Preserve the surrounding counter state even when intentionally leaving scopes out of order.
    previous = model_calls._scopes.get()
    from g6.harness.shared_budget import _REQUEST
    previous_request = _REQUEST.get()
    try:
        with shared.work(minimum_seconds=0, cleanup_confirmed=True):
            first.__enter__()
            second.__enter__()
            model_calls.note_child_model_calls(scoped=3, process=3)
            for context in ((first, second) if reverse else (second, first)):
                context.__exit__(None, None, None)
            assert shared.requests == 5  # two retained reservations and three imported sends
    finally:
        _REQUEST.set(previous_request)
        model_calls._scopes.set(previous)


def test_nested_backend_context_charges_a_send_once(observed_budget):
    """W4G-11.5: an outer context must not bill an inner note as a child import."""
    shared, events = observed_budget
    with shared.work(minimum_seconds=0, cleanup_confirmed=True):
        with shared.backend_request(Noting(), max_output_chars=100):
            with shared.backend_request(Noting(), max_output_chars=100) as caller:
                caller.complete("", "", max_tokens=1)
    assert shared.requests == 2 and request_stages(events).count("sent") == 1
    assert events[-1][1]["complete"] is True


# Was an expected failure asking for two requests: the meter sees this order exactly as one plain send, so the Limit is pinned.
def test_a_later_refusal_then_a_child_import_is_the_stated_limit(observed_budget):
    """W4G-11 (revised): the admitted request a later guard refused reads sent, one request is charged, and the
    contract says so."""
    from g6.core.model_calls import counting, note_child_model_calls, note_model_call
    shared, events = observed_budget
    def deny():
        raise RuntimeError("later refusal")
    with shared.backend_request(Noting(), max_output_chars=100):
        with pytest.raises(RuntimeError):
            with counting(before_call=deny):
                note_model_call()
        note_child_model_calls(scoped=1, process=1)
    assert request_stages(events) == ["reserved", "sent", "settled"]
    assert shared.requests == 1
    text = " ".join(Path("docs/product_global_specs/w4_foundation_contract.md").read_text(encoding="utf-8").split())
    assert ("Limit: the count rises the same way for an admitted request that passed every guard and for a child's "
            "imported send, and `core.model_calls` gives the meter no signal between a later guard's refusal and the "
            "next import; when a later guard refuses an admitted request and a child's send is imported into the same "
            "backend context before the meter next reads that ticket's fate, the meter records the ticket `sent` and "
            "charges one request fewer than it admitted and imported.") in text


def test_closed_work_guard_is_inert_even_at_deadline(observed_budget):
    """W4G-13: a retained guard after closure neither charges nor refuses."""
    from g6.core import model_calls
    shared, events = observed_budget
    before = model_calls._scopes.get()
    with shared.work(minimum_seconds=0, cleanup_confirmed=True):
        retained = model_calls._scopes.get()
    shared._clock.now = 100
    try:
        model_calls._scopes.set(retained)
        model_calls.note_model_call()
        assert shared.requests == 0 and len(events) == 2 and not shared._pending
    finally:
        model_calls._scopes.set(before)


def test_usage_read_error_without_body_error_propagates(observed_budget):
    """W4G-14: swallowing every usage failure would hide this property failure."""
    from g6.harness.shared_budget import _REQUEST
    shared, _ = observed_budget
    error = RuntimeError("usage cannot be read")
    class Backend(Noting):
        reads = 0
        @property
        def last_usage(self):
            self.reads += 1
            if self.reads > 1:
                raise error
            return None
    with pytest.raises(RuntimeError) as caught:
        with shared.backend_request(Backend(), max_output_chars=100) as caller:
            caller.complete("", "", max_tokens=1)
    assert caught.value is error and not shared._pending and _REQUEST.get() is None


def test_usage_read_error_preserves_body_exception(observed_budget):
    """W4G-14: a second failure in last_usage must not replace the body failure."""
    shared, _ = observed_budget
    error = KeyError("body")
    class Backend:
        reads = 0
        @property
        def last_usage(self):
            self.reads += 1
            if self.reads > 1:
                raise RuntimeError("usage cannot be read")
            return None
        def complete(self, system, user, *, max_tokens):
            raise error
    with pytest.raises(KeyError) as caught:
        with shared.backend_request(Backend(), max_output_chars=100) as caller:
            caller.complete("", "", max_tokens=1)
    assert caught.value is error and not shared._pending and shared._unknown


def test_usage_failure_during_body_exception_makes_totals_unknown_without_invocation(observed_budget):
    """W4G-14: unreadable usage during unwinding leaves token totals unknown."""
    shared, _ = observed_budget
    ticket = shared.reserve_request()
    shared.sent(ticket)
    shared.settle_request(ticket, usage={"input_tokens": 3, "output_tokens": 2})
    error = KeyError("body")
    class Backend:
        reads = 0
        @property
        def last_usage(self):
            self.reads += 1
            if self.reads > 1:
                raise RuntimeError("usage cannot be read")
            return None
    with pytest.raises(KeyError) as caught:
        with shared.backend_request(Backend(), max_output_chars=100):
            raise error
    assert caught.value is error and not shared._pending
    assert {"input_tokens", "output_tokens"} <= shared._unknown


def test_guard_deadline_refusal_preserves_measured_tokens(observed_budget):
    """W4G-12: guard refusal records refused and cannot erase measured totals."""
    from g6.harness.shared_budget import BudgetRefused
    shared, events = observed_budget
    ticket = shared.reserve_request()
    shared.sent(ticket)
    shared.settle_request(ticket, usage={"input_tokens": 3, "output_tokens": 2})
    with pytest.raises(BudgetRefused):
        with shared.backend_request(Noting(), max_output_chars=100):
            shared._clock.now = 61
            Noting().complete("", "", max_tokens=1)
    assert request_stages(events)[-3:] == ["reserved", "refused", "settled"]
    shared.snapshot()
    assert events[-1][1]["input_tokens"] == 3 and events[-1][1]["output_tokens"] == 2


def test_guard_deadline_refusal_after_a_child_import_stays_refused(observed_budget):
    """W4G-12: an imported count cannot turn this guard's own refusal into sent."""
    from g6.core.model_calls import note_child_model_calls
    from g6.harness.shared_budget import BudgetRefused
    shared, events = observed_budget
    with pytest.raises(BudgetRefused):
        with shared.backend_request(Noting(), max_output_chars=100):
            note_child_model_calls(scoped=1, process=1)
            shared._clock.now = 61
            Noting().complete("", "", max_tokens=1)
    assert request_stages(events) == ["reserved", "refused", "settled"]


def test_clock_regression_cannot_refill_remaining_time(observed_budget):
    """W4G-15: all consumers use the largest clock value already observed."""
    shared, _ = observed_budget
    shared._clock.now = 30
    shared.require_time(30)
    shared._clock.now = -1000
    with shared.backend_request(Noting(), max_output_chars=100) as caller:
        assert caller.budget.max_wall_clock_s == 30
    assert shared.elapsed_seconds == 30


@pytest.mark.parametrize("reading", [1, 2, 3, 4])
def test_the_deadline_at_any_clock_reading_of_a_backend_entry_is_a_refusal(observed_budget, reading):
    """The entry reads the clock four times, the last for the local meter's own start: whichever of them first shows
    the deadline, the reservation is refused and settled and the body does not start."""
    from g6.harness.shared_budget import BudgetRefused
    shared, events = observed_budget
    before = iter([59.9] * (reading - 1))
    shared._clock = lambda: next(before, 60.0)
    with pytest.raises(BudgetRefused):
        with shared.backend_request(Noting(), max_output_chars=100):
            pytest.fail("a request started at the deadline")
    assert request_stages(events)[-2:] == ["refused", "settled"] and not shared._pending


@pytest.mark.parametrize("relative,listed", [
    ("g6/sample/__pycache__/notes_gate.txt", True),
    ("g6/sample/__pycache__/extra_gate.py", True),
    ("g6/sample/__pycache__/deeper/extra_gate.py", True),
    ("g6/sample/__pycache__/deeper/extra_gate.pyc", True),
    ("g6/sample/__pycache__/extra_gate.pyc", False),
])
def test_only_immediate_generated_bytecode_is_excluded(monkeypatch, relative, listed):
    """W4G-6: a folder's name alone must not hide ordinary protected bytes."""
    import g6
    from g6.core.reading import Listed
    from g6.distill import merge_evidence_gate
    from g6.self_training.merge_gate import ProtectedSet
    root = Path(g6.__file__).absolute().parents[1]
    # R-SD2: _walk yields names relative to the package top.
    name = Listed(relative.removeprefix("g6/"), metadata())
    monkeypatch.setattr(inventory, "_walk", lambda *a: iter(((name, True),)))
    monkeypatch.setattr(inventory, "_bound_paths", lambda *a: ())
    policy = ProtectedSet(("gate",), (relative,))
    monkeypatch.setattr(merge_evidence_gate, "protected_set", lambda: policy)
    original_lstat = inventory.os.lstat
    monkeypatch.setattr(inventory.os, "lstat", lambda path, *a, **k:
                        metadata() if Path(path) == root / relative else original_lstat(path, *a, **k))
    class Stream(io.BytesIO):
        def fileno(self):
            return 42
    monkeypatch.setattr(inventory.os, "open", lambda *a: 42)
    monkeypatch.setattr(inventory.os, "fdopen", lambda *a: Stream(b"abc"))
    original_fstat = inventory.os.fstat
    monkeypatch.setattr(inventory.os, "fstat", lambda fd:
                        metadata(st_ctime_ns=50) if fd == 42 else original_fstat(fd))
    inv = inventory.ProtectedInventory(root, policy, (), None, (), "complete")
    got = inventory.scan_manifest(inv)
    assert got.status == "complete"
    assert tuple(e.path for e in got.entries) == ((relative,) if listed else ())
    if listed:
        assert got.entries[0].length == 3


def test_exact_file_bound_and_contract_agree(monkeypatch):
    """W4G-7: exact file/byte bounds complete; R-SD4 splits the time allowances."""
    monkeypatch.setattr(inventory.time, "monotonic", lambda: 0)
    scan = inventory._Scan()
    scan.files, scan.bytes = 50_000, 64 * 1024 * 1024
    scan.check()
    scan.files += 1
    with pytest.raises(inventory._Partial):
        scan.check()
    scan.files -= 1
    scan.bytes += 1
    with pytest.raises(inventory._Partial):
        scan.check()
    scan.bytes -= 1
    # R-SD4: each clock stops exactly at its own allowance.
    composition = inventory._Scan(composition=True)
    monkeypatch.setattr(inventory.time, "monotonic", lambda: 9.999)
    scan.check()
    monkeypatch.setattr(inventory.time, "monotonic", lambda: 10)
    with pytest.raises(inventory._Partial):
        scan.check()
    monkeypatch.setattr(inventory.time, "monotonic", lambda: 29.999)
    composition.check()
    monkeypatch.setattr(inventory.time, "monotonic", lambda: 30)
    with pytest.raises(inventory._Partial):
        composition.check()
    text = " ".join(Path("docs/product_global_specs/w4_foundation_contract.md").read_text(encoding="utf-8").split())
    assert "A composition stops claiming completeness at 30 seconds and a hash pass at 10 seconds; each stops above 50,000 enumerated files or above 64 MiB of content reads." in text


@pytest.mark.parametrize("status", ["incomplete", "unsafe"])
def test_proven_hit_wins_over_inventory_status(status):
    """W4G-9: an incomplete inventory cannot permit an already proven hit."""
    from g6.harness.protected_observation import classify_tool
    root = Path("installation").absolute()
    inv = inventory.ProtectedInventory(root, None, ("runtime/bounds.json",), None, (), status)
    got = classify_tool(inv, "write", (inventory.Destination(root, "runtime/bounds.json", "plain"),),
                        tool_event_id="a" * 64)
    assert got.decision == "deny_protected"


def test_folder_arrival_limit_matches_endpoint_classification():
    """W4G-10: classification sees endpoints; it does not inspect folder contents."""
    from g6.harness.protected_observation import classify_tool
    from g6.self_training.merge_gate import ProtectedSet
    root = Path("installation").absolute()
    inv = inventory.ProtectedInventory(root, ProtectedSet(("gate",), ("g6/pinned.py",)), (), None, (), "complete")
    got = classify_tool(inv, "rename", (inventory.Destination(root.parent, "staged", "plain"),
                                      inventory.Destination(root, "g6/brought", "plain")), tool_event_id="a" * 64)
    assert got.decision == "allow"
    text = " ".join(Path("docs/product_global_specs/w4_foundation_contract.md").read_text(encoding="utf-8").split())
    assert "Limit: a folder renamed or moved into the installation is classified by its two endpoints, so the classifier does not see what the folder brings; the next manifest shows the additions." in text


def test_work_exits_remove_by_value_and_reopening_writes_snapshots(observed_budget):
    """W4G-13: resetting an older active tuple must not resurrect a closed meter."""
    from g6.core import model_calls
    from g6.harness.shared_budget import SharedBudget, FAST_REVIEW, _ACTIVE
    shared, events = observed_budget
    other = SharedBudget(FAST_REVIEW, shared.boundary, clock=shared._clock)
    previous_scopes, previous_active = model_calls._scopes.get(), _ACTIVE.get()
    first = shared.work(minimum_seconds=0, cleanup_confirmed=True)
    second = other.work(minimum_seconds=0, cleanup_confirmed=True)
    try:
        first.__enter__()
        second.__enter__()
        first.__exit__(None, None, None)
        assert shared not in _ACTIVE.get() and other in _ACTIVE.get()
        second.__exit__(None, None, None)
        assert shared not in _ACTIVE.get() and other not in _ACTIVE.get()
        model_calls.note_model_call()
        assert shared.requests == other.requests == 0
        with shared.work(minimum_seconds=0, cleanup_confirmed=True):
            pass
        assert sum(k == "budget_snapshot" for k, _ in events) == 6
    finally:
        model_calls._scopes.set(previous_scopes)
        _ACTIVE.set(previous_active)


# -- W4G-11, revised ruling: one ticket for each admitted note; its fate is read from the count of its backend family ---

SENT, REFUSED, QUIET = ["reserved", "sent", "settled"], ["reserved", "refused", "settled"], ["reserved", "settled"]


def _slow(observed_budget, **kwargs):
    """A second meter on the fixture's recorded boundary, with room for ten requests."""
    from g6.harness.shared_budget import SLOW_REVIEW, SharedBudget
    shared, events = observed_budget
    return SharedBudget(kwargs.pop("ceilings", SLOW_REVIEW), shared.boundary, clock=shared._clock, **kwargs), events


def _tickets(events):
    """Each request's stages in order, by request, in order of first appearance."""
    seen = [data for kind, data in events if kind == "request_observed"]
    return [[d["stage"] for d in seen if d["request_id"] == key] for key in dict.fromkeys(d["request_id"] for d in seen)]


def _note(refuse=False, hold=None):
    """One note. ``refuse``: a guard further in refuses it after the meter admitted it, and the refusal is swallowed,
    as a backend may. ``hold``: that guard first sets the first event and waits for the second."""
    from g6.core.model_calls import counting, note_model_call

    def later():
        if hold is not None:
            hold[0].set()
            assert hold[1].wait(10)
        if refuse:
            raise RuntimeError("later refusal")
    try:
        with counting(before_call=later):
            note_model_call()
    except RuntimeError:
        pass


def test_a_refused_request_then_a_send_then_an_import(observed_budget):
    """Rules 1, 3, 4: the refused ticket keeps its charge and its own stage; the import is charged beside both."""
    from g6.core.model_calls import note_child_model_calls
    shared, events = _slow(observed_budget)
    with shared.backend_request(Noting(), max_output_chars=100):
        _note(refuse=True)
        _note()
        note_child_model_calls(scoped=2, process=2)
    assert _tickets(events) == [REFUSED, SENT] and shared.requests == 4 and not shared._pending


def test_an_import_then_a_refused_request(observed_budget):
    """Rules 1, 3, 4: an import that came before the admission is never the admitted request's send."""
    from g6.core.model_calls import note_child_model_calls
    shared, events = _slow(observed_budget)
    with shared.backend_request(Noting(), max_output_chars=100):
        note_child_model_calls(scoped=1, process=1)
        _note(refuse=True)
    assert _tickets(events) == [REFUSED] and shared.requests == 2


def test_limit_a_later_refusal_the_meter_is_not_shown_then_an_import_reads_as_one_sent_request(observed_budget):
    """The contract's Limit, pinned: the same count as one plain send, so the meter records one sent request."""
    from g6.core.model_calls import note_child_model_calls
    shared, events = _slow(observed_budget)
    with shared.backend_request(Noting(), max_output_chars=100):
        _note(refuse=True)
        note_child_model_calls(scoped=1, process=1)
    assert _tickets(events) == [SENT] and shared.requests == 1


def test_a_swallowed_refusal_in_the_backend_then_a_successful_send(observed_budget):
    """Rules 2, 3: the retry's send is its own ticket and does not turn the refused one into sent."""
    shared, events = observed_budget

    class Retrying:
        def complete(self, system, user, *, max_tokens):
            _note(refuse=True)
            _note()
            return "offline"

    with shared.backend_request(Retrying(), max_output_chars=100) as caller:
        caller.complete("", "", max_tokens=1)
    assert _tickets(events) == [REFUSED, SENT] and shared.requests == 2


def test_two_threads_one_refused_before_the_other_notes(observed_budget):
    """Rule 2: a thread that ended refused left the count where its ticket found it; the other send is not its send."""
    import threading
    shared, events = observed_budget

    class Backend:
        def complete(self, system, user, *, max_tokens):
            thread = threading.Thread(target=_note, kwargs={"refuse": True})
            thread.start()
            thread.join(10)
            _note()
            return "offline"

    with shared.backend_request(Backend(), max_output_chars=100) as caller:
        caller.complete("", "", max_tokens=1)
    assert _tickets(events) == [REFUSED, SENT] and shared.requests == 2


def test_limit_two_threads_waiting_together_one_refused_are_read_in_admission_order(observed_budget):
    """The contract's second Limit, pinned: both tickets wait, one send is counted, the meter cannot tell whose. Here
    the thread admitted first is the one refused; the charge is right (two), the two stages are the wrong way round."""
    import threading
    shared, events = observed_budget
    reached, release = threading.Event(), threading.Event()

    class Backend:
        def complete(self, system, user, *, max_tokens):
            thread = threading.Thread(target=_note, kwargs={"refuse": True, "hold": (reached, release)})
            thread.start()
            try:
                assert reached.wait(10)
                _note()
            finally:
                release.set()
                thread.join(10)
            return "offline"

    with shared.backend_request(Backend(), max_output_chars=100) as caller:
        caller.complete("", "", max_tokens=1)
    assert shared.requests == 2
    assert _tickets(events) == [SENT, REFUSED]          # the limit: the first admitted is recorded as the one sent


@pytest.mark.parametrize("reverse", [False, True])
def test_nested_contexts_with_an_import_in_each_window(observed_budget, reverse):
    """Rule 4: an import while one context is open, one while two are, and (inner first) one after the inner left."""
    from g6.core import model_calls
    from g6.harness.shared_budget import _REQUEST
    shared, events = _slow(observed_budget)
    first = shared.backend_request(Noting(), max_output_chars=100)
    second = shared.backend_request(Noting(), max_output_chars=100)
    previous, previous_request = model_calls._scopes.get(), _REQUEST.get()
    try:
        first.__enter__()
        model_calls.note_child_model_calls(scoped=1, process=1)
        second.__enter__()
        model_calls.note_child_model_calls(scoped=2, process=2)
        if reverse:
            first.__exit__(None, None, None)
            second.__exit__(None, None, None)
        else:
            second.__exit__(None, None, None)
            assert shared.requests == 5
            model_calls.note_child_model_calls(scoped=4, process=4)
            first.__exit__(None, None, None)
        assert shared.requests == (5 if reverse else 9) and _tickets(events) == [QUIET, QUIET] and not shared._pending
    finally:
        _REQUEST.set(previous_request)
        model_calls._scopes.set(previous)


def test_a_nested_context_charges_its_send_and_its_import_once(observed_budget):
    """Rule 5, with an import inside the inner context: both yielded callers counted it, the meter charges it once."""
    from g6.core.model_calls import note_child_model_calls, note_model_call
    shared, events = _slow(observed_budget)

    class Supervising:
        def complete(self, system, user, *, max_tokens):
            note_model_call()
            note_child_model_calls(scoped=3, process=3)
            return "offline"

    class Wrapping:
        def complete(self, system, user, *, max_tokens):
            with shared.backend_request(Supervising(), max_output_chars=100) as caller:
                return caller.complete(system, user, max_tokens=max_tokens)

    with shared.backend_request(Wrapping(), max_output_chars=100) as caller:
        caller.complete("", "", max_tokens=1)
    assert sorted(_tickets(events)) == sorted([QUIET, SENT]) and shared.requests == 5


def test_an_outer_meter_charges_the_request_and_the_import_it_was_open_for(observed_budget):
    """Rules 1, 6: the outer meter has no backend context; it settles what it admitted and charges the import."""
    from g6.core.model_calls import note_child_model_calls
    from g6.harness.shared_budget import IMPROVEMENT
    inner, events = observed_budget
    outer, _ = _slow(observed_budget, ceilings=IMPROVEMENT, scope="improvement")
    with outer.work(minimum_seconds=0, cleanup_confirmed=True):
        with inner.backend_request(Noting(), max_output_chars=100) as caller:
            caller.complete("", "", max_tokens=1)
            note_child_model_calls(scoped=1, process=1)
    ends = [data for kind, data in events if kind == "budget_snapshot" and data["meter_id"] == outer.meter_id]
    assert (outer.requests, inner.requests) == (2, 2) and not outer._pending and ends[-1]["complete"] is True


def test_limit_an_outer_meter_counts_a_send_a_later_guard_refused(observed_budget):
    """The contract's Limit for a note outside any backend context of the meter, pinned."""
    shared, events = observed_budget
    with shared.work(minimum_seconds=0, cleanup_confirmed=True):
        _note(refuse=True)
    assert _tickets(events) == [SENT] and shared.requests == 1 and not shared._pending
