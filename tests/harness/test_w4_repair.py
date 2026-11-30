# SPDX-License-Identifier: Apache-2.0
"""Injected OS metadata and offline boundary regressions; no temporary folders needed."""
# ruff: noqa: F811
import dataclasses
import hashlib
import io
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.harness import protected_inventory as inventory
from tests.harness.w4_kit import Clock
from tests.workflow.test_typed_writer_units import memory_writer  # noqa: F401


def metadata(**changes):
    return SimpleNamespace(**(dict(st_dev=1, st_ino=2, st_mode=0o100644, st_size=3,
                                  st_mtime_ns=4, st_ctime_ns=5, st_nlink=1) | changes))


def injected_entry(monkeypatch, *, opened=None, read=None, opening_path=None, final_path=None):
    """Exercise the real chunk reader with injected path/handle observations."""
    class Stream(io.BytesIO):
        def fileno(self):
            return 42
    paths = iter((metadata(), opening_path or metadata(), final_path or metadata()))
    handles = iter((opened or metadata(st_ctime_ns=50), read or metadata(st_ctime_ns=50)))
    monkeypatch.setattr(inventory, "resolve_destination", lambda *a: SimpleNamespace(status="plain"))
    monkeypatch.setattr(inventory, "plain_file", lambda *a: next(paths))
    monkeypatch.setattr(inventory.os, "open", lambda *a: 42)
    monkeypatch.setattr(inventory.os, "fdopen", lambda *a: Stream(b"abc"))
    original_fstat = inventory.os.fstat
    monkeypatch.setattr(inventory.os, "fstat", lambda fd: next(handles) if fd == 42 else original_fstat(fd))
    return inventory._entry(Path("installation"), "gate.py", inventory._Scan())


def test_path_and_descriptor_ctime_difference_is_accepted(monkeypatch):
    """Mutation: compare path ctime to handle ctime again; an unchanged file is refused."""
    entry = injected_entry(monkeypatch)
    assert (entry.length, entry.sha256) == (3, hashlib.sha256(b"abc").hexdigest())


@pytest.mark.parametrize("field", ["st_ino", "st_size", "st_mtime_ns", "st_dev"])
@pytest.mark.parametrize("checkpoint", ["opening", "reading", "after"])
def test_identity_drift_is_refused_at_each_checkpoint(monkeypatch, field, checkpoint):
    """Mutation: remove the chosen shared field or its checkpoint comparison."""
    changed = {field: 99}
    kwargs = {
        "opening": dict(opened=metadata(st_ctime_ns=50, **changed)),
        "reading": dict(read=metadata(st_ctime_ns=50, **changed)),
        "after": dict(final_path=metadata(**changed)),
    }[checkpoint]
    with pytest.raises(inventory.PathRefused, match={
        "opening": "while opening", "reading": "while reading", "after": "after reading"}[checkpoint]):
        injected_entry(monkeypatch, **kwargs)


@pytest.mark.parametrize("checkpoint", ["opening", "reading", "after"])
def test_like_calls_still_compare_ctime(monkeypatch, checkpoint):
    """Mutation: discard ctime from like-to-like comparisons; rewritten bytes can escape."""
    kwargs = {"opening": dict(opening_path=metadata(st_ctime_ns=99)),
              "reading": dict(read=metadata(st_ctime_ns=99)),
              "after": dict(final_path=metadata(st_ctime_ns=99))}[checkpoint]
    with pytest.raises(inventory.PathRefused, match={
        "opening": "while opening", "reading": "while reading", "after": "after reading"}[checkpoint]):
        injected_entry(monkeypatch, **kwargs)


def test_consent_discovery_contains_no_new_harness_caller():
    """Mutation: restore SharedCaller (or subclass MeteredCaller); discovery must report it."""
    from tests.core.test_consent_inventory import caller_classes
    from g6.core.consent_callers import CALLER_KINDS
    # The release already has three classified harness callers. W4 may introduce none.
    assert not {name for name in caller_classes() - CALLER_KINDS.keys() if name.startswith("g6.harness.")}


@pytest.fixture
def observed_budget(monkeypatch, memory_writer):
    from g6.harness.shared_budget import FAST_REVIEW, SharedBudget
    from g6.harness.workflow_boundary import EventBoundary
    from g6.harness.workflow.typed_schema import validate
    from tests.workflow.test_typed_writer_units import TASK, RUN, SESSION
    record, *_ = memory_writer
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    shared = SharedBudget(FAST_REVIEW, EventBoundary(record, TASK, RUN, SESSION, "unknown"), clock=Clock())
    events = []
    original = type(shared.boundary).write
    def capture(boundary, kind, data):
        # Reuse the writer's existing injected-storage unit fixture; no temp-folder workaround.
        assert validate(kind, dict(data, w_version=1, session_id=boundary.session_id,
                                   seq=0, phase=boundary.phase)) == ()
        result = original(boundary, kind, data)
        assert result.status == "written"
        events.append((kind, data))
        return result
    monkeypatch.setattr(type(shared.boundary), "write", capture)
    return shared, events


def request_stages(events):
    return [data["stage"] for kind, data in events if kind == "request_observed"]


def test_backend_scope_reserves_before_send_and_settles_retries_once(observed_budget):
    """Mutations: reserve after yield, skip the observer, or duplicate sent/settled events."""
    from g6.core.model_calls import note_model_call
    from g6.harness.shared_budget import BudgetRefused
    from g6.reasoning.budget import MeteredCaller
    shared, events = observed_budget
    class Backend:
        def complete(self, system, user, *, max_tokens):
            assert shared.requests in (1, 2) and request_stages(events)[-1] == "reserved"
            note_model_call()
            return "offline"
    with shared.work(minimum_seconds=1, cleanup_confirmed=True):
        for _ in range(2):
            with shared.stage(minimum_seconds=1):
                with shared.backend_request(Backend(), max_output_chars=100) as caller:
                    assert type(caller) is MeteredCaller
                    assert caller.complete("", "", max_tokens=1) == "offline"
        with pytest.raises(BudgetRefused):
            with shared.backend_request(Backend(), max_output_chars=100):
                pytest.fail("a refused backend scope started")
    assert shared.requests == 2 and not shared._pending
    assert request_stages(events) == ["reserved", "sent", "settled"] * 2 + ["refused", "settled"]
    snapshots = [d for k, d in events if k == "budget_snapshot"]
    assert [d["complete"] for d in snapshots] == [False, True]


@pytest.mark.parametrize("refused", [False, True])
def test_backend_scope_settles_failure_or_later_guard_refusal(observed_budget, refused):
    """Mutations: omit finally settlement, swallow failure, or count a refused note as sent."""
    from g6.core.model_calls import counting, note_model_call
    shared, events = observed_budget
    error = RuntimeError("offline failure")
    def deny():
        raise error
    class Backend:
        def complete(self, system, user, *, max_tokens):
            if refused:
                with counting(before_call=deny):
                    note_model_call()
            else:
                note_model_call()
            raise error
    with pytest.raises(RuntimeError) as caught:
        with shared.backend_request(Backend(), max_output_chars=100) as caller:
            caller.complete("", "", max_tokens=1)
    assert caught.value is error and shared.requests == 1 and not shared._pending
    assert request_stages(events) == ["reserved", "refused" if refused else "sent", "settled"]


def test_late_thread_keeps_charging_after_backend_scope_exits(observed_budget):
    """Mutation: drop the observer scope and late work bypasses the shared counter."""
    import threading
    from g6.core.model_calls import note_model_call
    shared, events = observed_budget
    proceed, done = threading.Event(), threading.Event()
    errors = []
    def late():
        try:
            assert proceed.wait(5)
            note_model_call()
        except BaseException as error:
            errors.append(error)
        finally:
            done.set()
    class Backend:
        def complete(self, system, user, *, max_tokens):
            thread.start()
            return "pending"
    thread = threading.Thread(target=late)
    try:
        with shared.work(minimum_seconds=1, cleanup_confirmed=False):
            with shared.backend_request(Backend(), max_output_chars=100) as caller:
                caller.complete("", "", max_tokens=1)
        proceed.set()
        assert done.wait(5) and not errors
        assert shared.requests == 2 and len(shared._pending) == 1
        assert request_stages(events) == ["reserved", "settled", "reserved"]
    finally:
        proceed.set()
        if thread.ident is not None:
            thread.join(5)


def test_complete_bytes_breach_stops_improvement_without_outcome(monkeypatch, memory_writer):
    """Mutation: map a bytes breach to hold_learning, or write an outcome event."""
    from g6.harness.protected_observation import record_snapshot
    from g6.harness.workflow_boundary import EventBoundary
    from g6.harness.workflow.typed_schema import validate
    from tests.workflow.test_typed_writer_units import TASK, RUN, SESSION
    record, events, *_ = memory_writer
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    boundary = EventBoundary(record, TASK, RUN, SESSION, "unknown")
    entry = inventory.ManifestEntry("gate.py", 0o100644, 3, "b" * 64)
    before = inventory.ProtectedManifest("a" * 64, (entry,), "complete")
    after = dataclasses.replace(before, entries=(dataclasses.replace(entry, sha256="c" * 64),))
    first = record_snapshot(boundary, before, moment="before")
    last = record_snapshot(boundary, after, moment="after", previous=(before, first.snapshot))
    assert first.snapshot.status == last.snapshot.status == last.breach.status == "written"
    assert [event.kind for event in events] == ["protected_snapshot", "protected_snapshot", "protected_breach"]
    assert events[-1].data["kind"] == "bytes" and events[-1].data["action"] == "stop_improvement"
    assert all(validate(event.kind, event.data) == () for event in events)


def test_hidden_retry_notes_still_draw_from_original_budget(observed_budget):
    """Mutation: stop reserving subsequent notes; a third physical send escapes the cap."""
    from g6.core.model_calls import note_model_call
    from g6.harness.shared_budget import BudgetRefused
    shared, events = observed_budget
    sent = []
    class Backend:
        def complete(self, system, user, *, max_tokens):
            for _ in range(3):
                note_model_call()
                sent.append("offline")
    with pytest.raises(BudgetRefused):
        with shared.backend_request(Backend(), max_output_chars=100) as caller:
            caller.complete("", "", max_tokens=1)
    assert sent == ["offline"] * 2 and shared.requests == 2 and not shared._pending
    stages = request_stages(events)
    assert stages.count("reserved") == stages.count("sent") == 2
    assert stages.count("refused") == 1 and stages.count("settled") == 3


@pytest.mark.parametrize("noted", [False, True])
def test_only_new_provider_usage_on_admitted_send_is_recorded(observed_budget, noted):
    """Mutation: attach usage without an admitted send, or omit new measured usage."""
    from g6.core.model_calls import note_model_call
    shared, events = observed_budget
    class Backend:
        last_usage = None
        def complete(self, system, user, *, max_tokens):
            if noted:
                note_model_call()
            self.last_usage = {"input_tokens": 3, "output_tokens": 2, "input_chars": 100}
            return "offline"
    with shared.backend_request(Backend(), max_output_chars=100) as caller:
        caller.complete("", "", max_tokens=1)
    settled = next(d for k, d in events if k == "request_observed" and d["stage"] == "settled")
    assert settled["accounting"] == ("provider" if noted else "unavailable")
    assert (settled.get("input_tokens"), settled.get("output_tokens")) == ((3, 2) if noted else (None, None))


@pytest.mark.parametrize("separator,raw,accepted", [("/", "a\\b", False), ("\\", "a\\b", True),
                                                   ("/", "a/b", True)])
def test_destination_separator_policy(separator, raw, accepted):
    """W4F-1 mutation: accept backslash names on a platform where they are literal."""
    if accepted:
        assert inventory._destination_text(raw, separator) == "a/b"
    else:
        with pytest.raises(ValueError):
            inventory._destination_text(raw, separator)


@pytest.mark.parametrize("operation", ["write", "edit", "delete", "rename"])
@pytest.mark.parametrize("root_kind", ["child", "parent", "installation"])
def test_destination_coordinates_and_enclosing_folders(operation, root_kind):
    """W4F-2 mutation: compare roots by words or omit enclosing folders."""
    from g6.harness.protected_observation import classify_tool
    from g6.self_training.merge_gate import ProtectedSet
    base = Path("installation").absolute()
    inv = inventory.ProtectedInventory(base, ProtectedSet(("gate",), ("g6/pinned.py",)),
                                       (), None, ("g6/pinned.py",), "complete")
    root, relative = {"child": (base / "g6", "pinned.py"), "parent": (base.parent, "."),
                      "installation": (base, ".")}[root_kind]
    destinations = (inventory.Destination(root, relative, "plain"),)
    if operation == "rename":
        destinations = (inventory.Destination(base.parent, "elsewhere", "plain"), *destinations)
    assert classify_tool(inv, operation, destinations, tool_event_id="a" * 64).decision == "deny_protected"


def test_linked_resolution_root_names_the_same_protected_files(tmp_path):
    """W4F-2 mutation: omit OS resolution of roots. Fixture may need link privilege."""
    from g6.harness.protected_observation import classify_tool
    from g6.self_training.merge_gate import ProtectedSet
    base, alias = tmp_path / "installation", tmp_path / "alias"
    (base / "g6").mkdir(parents=True)
    (base / "g6/pinned.py").write_bytes(b"stand-in")
    try:
        try:
            alias.symlink_to(base, target_is_directory=True)
        except OSError as error:
            pytest.skip(f"sandbox-limited link fixture: {error}")
        inv = inventory.ProtectedInventory(base, ProtectedSet(("gate",), ("g6/pinned.py",)),
                                           (), None, ("g6/pinned.py",), "complete")
        got = classify_tool(inv, "edit", (inventory.Destination(alias / "g6", "pinned.py", "plain"),),
                            tool_event_id="a" * 64)
        assert got.decision == "deny_protected"
    finally:
        if alias.is_symlink():
            alias.unlink()


@pytest.mark.parametrize("names", [
    (".credentials.json", "secrets.json", "secrets.yaml", "secrets.yml", "secrets.toml"),
    ("id_ecdsa", "id_dsa", "id_ecdsa_sk", "id_ed25519_sk"),
    (".netrc", "_netrc", ".pypirc", ".npmrc", ".git-credentials"),
    (".aws", ".gnupg"),
])
def test_added_secret_name_groups_are_closed_and_casefolded(names):
    """W4F-5 mutation: remove a group, or broaden to an id_ prefix rule."""
    assert all(inventory._secret("runtime/" + name.upper()) for name in names)
    assert not inventory._secret("runtime/id_parser.py")


@pytest.mark.parametrize("different", [False, True])
def test_unsafe_sets_only_report_path_drift_when_different(different):
    """W4F-6 mutation: any unsafe name always reports path drift."""
    before = inventory.ProtectedManifest("a" * 64, (), "partial", ("b" * 64,))
    after = dataclasses.replace(before, unsafe=("c" * 64,)) if different else before
    assert inventory.compare_manifests(before, after).kinds == (
        ("path", "missing_manifest") if different else ("missing_manifest",))
    assert inventory.learning_held(after, baseline=before)


@pytest.mark.parametrize("monitor_off", [False, True])
@pytest.mark.parametrize("previous_status", ["off", "missing", "written"])
def test_snapshot_returns_difference_independent_of_writes(monkeypatch, monitor_off, previous_status):
    """W4F-7 mutation: compute only after checking observation or stored snapshots."""
    from g6.harness.protected_observation import record_snapshot
    from g6.harness.workflow.typed_writer import WriteResult
    before = inventory.ProtectedManifest("a" * 64, (), "complete")
    after = dataclasses.replace(before, set_sha256="b" * 64)
    monkeypatch.setenv("G6_PROTECTED_MONITOR", "off" if monitor_off else "on")
    boundary = SimpleNamespace(write=lambda *a: WriteResult("missing"))
    got = record_snapshot(boundary, after, moment="after", previous=(before, WriteResult(previous_status)))
    assert got.breach is None and got.difference.kinds == ("path",)
    clean = record_snapshot(boundary, before, moment="after", previous=(before, WriteResult(previous_status)))
    assert clean.difference.kinds == ()


def test_missing_attestation_alone_does_not_mark_snapshot_changed():
    """W4F-8 mutation: any comparison kind makes the current snapshot changed."""
    from g6.harness.protected_observation import record_snapshot
    from g6.harness.workflow.typed_writer import WriteResult
    current = inventory.ProtectedManifest("a" * 64, (), "complete")
    data = []
    boundary = SimpleNamespace(write=lambda kind, fields: data.append(fields) or WriteResult("off"))
    record_snapshot(boundary, current, moment="after",
                    previous=(dataclasses.replace(current, status="partial"), WriteResult("off")))
    assert data[0]["status"] == "complete"


@pytest.mark.parametrize("scope,values", [("prompt", (60, 1, 0)), ("review", (300, 10, 30)),
                                         ("improvement", (600, 2, 200))])
def test_each_scope_has_its_own_fixed_maximum(scope, values):
    """W4F-9 mutation: share the review maximum with another scope."""
    from g6.harness.shared_budget import Ceilings, SharedBudget
    shared = SharedBudget(Ceilings(*values), None, scope=scope, clock=Clock())
    assert shared.ceilings == Ceilings(*values)
    for index in range(3):
        enlarged = list(values)
        enlarged[index] += 1
        with pytest.raises(ValueError):
            SharedBudget(Ceilings(*enlarged), None, scope=scope)
    if scope == "improvement":
        from g6.harness.shared_budget import IMPROVEMENT
        assert IMPROVEMENT == shared.ceilings


def test_session_budget_has_no_specified_maximum():
    from g6.harness.shared_budget import PROMPT, SharedBudget
    with pytest.raises(ValueError):
        SharedBudget(PROMPT, None, scope="session")


@pytest.mark.parametrize("invoked,noted", [(False, False), (True, True), (True, False)])
def test_only_invoked_or_sent_requests_make_usage_unknown(observed_budget, invoked, noted):
    """W4F-10 B5: never invoked, invoked noted, invoked unnoted; no usage on the latter two."""
    from g6.core.model_calls import note_model_call
    shared, _ = observed_budget
    ticket = shared.reserve_request()
    shared.sent(ticket)
    shared.settle_request(ticket, usage={"input_tokens": 3, "output_tokens": 2})
    class Backend:
        def complete(self, system, user, *, max_tokens):
            if noted:
                note_model_call()
            return "offline"
    with shared.backend_request(Backend(), max_output_chars=100) as caller:
        if invoked:
            caller.complete("", "", max_tokens=1)
    assert ("input_tokens" in shared._unknown) is invoked
    assert shared._tokens["input_tokens"] == 3


@pytest.mark.parametrize("raise_on", [1, 2])
def test_raising_last_usage_leaves_no_reservation_or_request_context(observed_budget, raise_on):
    """W4F-10 mutation: read last_usage outside guarded cleanup."""
    from g6.harness.shared_budget import _REQUEST
    shared, _ = observed_budget
    class Backend:
        reads = 0
        @property
        def last_usage(self):
            self.reads += 1
            if self.reads == raise_on:
                raise RuntimeError("offline usage failure")
            return None
    with pytest.raises(RuntimeError, match="offline usage failure"):
        with shared.backend_request(Backend(), max_output_chars=100):
            assert raise_on == 2
    assert not shared._pending and _REQUEST.get() is None


def test_quiet_backend_local_limit_is_only_what_remains(observed_budget):
    """W4F-10 B1 mutation: each context gets the full request ceiling."""
    from g6.reasoning.budget import BudgetExhausted
    shared, _ = observed_budget
    class Backend:
        def complete(self, system, user, *, max_tokens):
            return "offline"
    with shared.backend_request(Backend(), max_output_chars=100) as caller:
        caller.complete("", "", max_tokens=1)
    with shared.backend_request(Backend(), max_output_chars=100) as caller:
        assert caller.budget.max_model_calls == 1
        caller.complete("", "", max_tokens=1)
        with pytest.raises(BudgetExhausted):
            caller.complete("", "", max_tokens=1)


@pytest.mark.parametrize("width", [4, 40])
def test_walk_metadata_has_a_constant_bound_per_entry(monkeypatch, width):
    """W4F-4 mutation: per-entry resolve_destination repeats ancestor checks/listings.

    Real reading.walk over a synthetic scandir/lstat tree: at most 2E+1 metadata calls,
    D+1 listings, and one contained(root, root) ancestor check per walk, independent of depth.
    """
    import os
    import stat
    from g6.core.reading import Listed
    root = Path("synthetic").absolute()
    tree = {root: ["d" + str(i) for i in range(width)]}
    infos = {root: metadata(st_mode=stat.S_IFDIR | 0o755)}
    for folder in tree[root]:
        here = root / folder
        tree[here] = ["f" + str(i) for i in range(width)]
        infos[here] = metadata(st_mode=stat.S_IFDIR | 0o755)
        infos.update({here / name: metadata(st_ino=i + 10) for i, name in enumerate(tree[here])})
    counts = dict(metadata=0, listings=0, ancestors=0)
    real_lstat = os.lstat
    real_scandir = os.scandir
    def lstat(path, *args, **kwargs):
        if Path(path) not in infos:
            return real_lstat(path, *args, **kwargs)
        counts["metadata"] += 1
        return infos[Path(path)]
    class Listing:
        def __init__(self, names):
            self.names = names
        def __enter__(self):
            return iter(SimpleNamespace(name=name) for name in self.names)
        def __exit__(self, *args):
            pass
    def scandir(path):
        if Path(path) not in tree:
            return real_scandir(path)
        counts["listings"] += 1
        return Listing(tree[Path(path)])
    def contained(root, raw, **kwargs):
        counts["ancestors"] += 1
        return root
    monkeypatch.setattr(os, "lstat", lstat)
    monkeypatch.setattr(os, "scandir", scandir)
    monkeypatch.setattr(inventory, "contained", contained)
    listed = list(inventory._walk(root, inventory._Scan()))
    entries = width + width * width
    assert len(listed) == width * width and all(plain for _, plain in listed)
    assert counts["ancestors"] == 1
    assert counts["metadata"] <= 2 * entries + 1
    assert counts["listings"] == width + 1
    assert all(isinstance(name, Listed) for name, _ in listed)


@pytest.mark.parametrize("position", ["at", "under", "above"])
def test_overlapping_record_root_is_incomplete_without_exclusion(monkeypatch, position):
    """W4F-3 mutation: restore traversal exclusion or allow an overlapping record root."""
    from g6.distill import merge_evidence_gate
    from g6.self_training.merge_gate import ProtectedSet
    import g6
    root = Path(g6.__file__).absolute().parents[1]
    record = {"at": root, "under": root / "record", "above": root.parent}[position]
    seen = []
    def walk(base, scan, *args):
        seen.append(args)
        return iter(())
    monkeypatch.setattr(inventory, "_walk", walk)
    monkeypatch.setattr(inventory, "_bound_paths", lambda *a: ())
    monkeypatch.setattr(merge_evidence_gate, "protected_set", lambda: ProtectedSet(("gate",), ("g6/pinned.py",)))
    got = inventory.compose_protected_set(root, workflow_root=record)
    assert got.status == "incomplete" and got.workflow_root == str(record)
    assert len(seen) == 2 and all(not args for args in seen)


def test_imported_child_sends_charge_shared_meter_and_observe_overrun(observed_budget):
    from g6.core.model_calls import note_child_model_calls, note_model_call
    shared, events = observed_budget
    class Backend:
        def complete(self, system, user, *, max_tokens):
            note_model_call()
            note_child_model_calls(scoped=5, process=5)
            return "offline"
    with shared.work(minimum_seconds=1, cleanup_confirmed=True):
        with shared.backend_request(Backend(), max_output_chars=100) as caller:
            caller.complete("", "", max_tokens=1)
    assert shared.requests == 6
    assert any(k == "limit_reached" and d["category"] == "requests" and d["action"] == "breach"
               for k, d in events)
    assert events[-1][1]["complete"] is False


def test_retry_tickets_keep_their_own_admission_facts(observed_budget):
    from g6.core.model_calls import counting, note_model_call
    shared, events = observed_budget
    def deny():
        raise RuntimeError("offline refusal")
    class Backend:
        last_usage = None
        def complete(self, system, user, *, max_tokens):
            try:
                with counting(before_call=deny):
                    note_model_call()
            except RuntimeError:
                pass
            note_model_call()
            self.last_usage = {"input_tokens": 3}
            return "offline"
    with shared.backend_request(Backend(), max_output_chars=100) as caller:
        caller.complete("", "", max_tokens=1)
    observed = [d for k, d in events if k == "request_observed"]
    first, second = dict.fromkeys(d["request_id"] for d in observed)
    assert [d["stage"] for d in observed if d["request_id"] == first] == ["reserved", "refused", "settled"]
    assert [d["stage"] for d in observed if d["request_id"] == second] == ["reserved", "sent", "settled"]
    assert observed[-1]["input_tokens"] == 3


@pytest.mark.parametrize("name", ["meter_id", "scope", "boundary"])
def test_meter_identity_properties_are_read_only(observed_budget, name):
    shared, _ = observed_budget
    with pytest.raises(AttributeError):
        setattr(shared, name, None)


def test_failed_request_event_prevents_complete_end(observed_budget, monkeypatch):
    from g6.harness.workflow.typed_writer import WriteResult
    shared, events = observed_budget
    original = type(shared.boundary).write
    def flaky(boundary, kind, data):
        return WriteResult("missing") if kind == "request_observed" else original(boundary, kind, data)
    monkeypatch.setattr(type(shared.boundary), "write", flaky)
    with shared.work(minimum_seconds=1, cleanup_confirmed=True):
        shared.settle_request(shared.reserve_request())
    assert events[-1][1]["complete"] is False


def test_overlapping_record_keeps_unsafe_names_and_is_incomplete(monkeypatch):
    """W4F-3: the explicit incomplete status also applies when traversal finds unsafe names."""
    import g6
    root = Path(g6.__file__).absolute().parents[1]
    monkeypatch.setattr(inventory, "_walk", lambda *a: iter((("keys.json", False),)))
    got = inventory.compose_protected_set(root, workflow_root=root / "record")
    assert got.status == "incomplete" and got.unsafe


def test_failed_breach_write_returns_difference_without_stored_breach():
    """W4F-7: breach names a stored event; a failed append is still visible in difference."""
    from g6.harness.protected_observation import record_snapshot
    from g6.harness.workflow.typed_writer import WriteResult
    before = inventory.ProtectedManifest("a" * 64, (), "complete")
    after = dataclasses.replace(before, set_sha256="b" * 64)
    def write(kind, data):
        return WriteResult("missing") if kind == "protected_breach" else WriteResult("written", "c" * 64)
    got = record_snapshot(SimpleNamespace(write=write), after, moment="after",
                          previous=(before, WriteResult("written", "d" * 64)))
    assert got.breach is None and got.difference.kinds == ("path",)
