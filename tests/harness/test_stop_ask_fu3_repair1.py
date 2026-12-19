# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Ledger-bound recovery: inventory, foreign evidence and actual durable-write cuts."""
import ast
import inspect
import json
import os
import threading
from pathlib import Path

import pytest

from g6.harness import question_transport as qt, session_frame
from tests.harness.test_stop_ask import Respondent
from tests.harness.test_stop_ask_fu2_repair2 import OLD, ProcessCrash
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401

H = "a" * 64
REFUSED = "question_recovery_refused"
KINDS = {"state": ".state", "backup": ".restore", "marker": ".restore.state", "intent": ".intent"}


def send(boundary, folder, **kwargs):
    return qt.dispatch(boundary, folder, "inert", candidate_event=H, pre_checkpoint_sha256=H, **kwargs)


def evidence(folder):
    return {p.name: p.read_bytes() for p in folder.iterdir() if p.name.startswith(qt.SLOTS)}


@pytest.fixture(autouse=True)
def cleanup():
    yield
    qt.mount(None)


def test_inventory_has_one_gate():
    """Adding an ungated sidecar path or bypassing the gate must fail this inventory."""
    assert set(qt.RECOVERY_ARTIFACTS) == set(KINDS)
    tree = ast.parse(inspect.getsource(qt))
    for function in tree.body:
        if not isinstance(function, ast.FunctionDef):
            continue
        # Only the gate may turn a recovery suffix into an I/O path.
        for node in ast.walk(function):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr == "with_name"
                    and any(isinstance(value, ast.Constant) and value.value in KINDS.values()
                            for value in ast.walk(node) if isinstance(value, ast.Constant)
                            and isinstance(value.value, str))):
                assert function.name == "owned_by", function.name
    source = inspect.getsource(qt)
    assert "def _owns(" not in source, "a second ownership authority bypasses owned_by"


def test_inventory_all_recovery_io_is_inside_gate(tmp_path, sink, monkeypatch):
    """An actual file access outside owned_by fails, including atomic staging I/O."""
    gate = qt.owned_by
    operations = set()

    def checked(artifact, ledger, owner):
        if isinstance(artifact, tuple):
            operations.add(artifact[:2])
        return gate(artifact, ledger, owner)

    def wrap(original):
        def operation(path, *args, **kwargs):
            if any(path.name.startswith(qt.SLOTS + suffix) for suffix in KINDS.values()):
                assert any(frame.function == "owned_by" for frame in inspect.stack()), path
            return original(path, *args, **kwargs)
        return operation

    monkeypatch.setattr(qt, "owned_by", checked)
    for name in ("open", "read_bytes", "replace", "unlink"):
        monkeypatch.setattr(Path, name, wrap(getattr(Path, name)))
    slot = tmp_path / qt.SLOTS
    slot.write_bytes(OLD)
    qt.mount(Respondent(qt.Reply("not_stated")))
    assert send(sink[0], tmp_path).status == "sent"
    assert qt.checkpoint(sink[0], tmp_path, H) == "changed"
    assert send(sink[0], tmp_path, _before_dispatch=lambda proceed: False).status == "unavailable"
    qt._prepare_slots(slot, slot.read_bytes())
    qt._restore_slots(slot, slot.read_bytes())
    # Exercise both ledger-only reopen and the explicit pre-intent rollback path.
    for mode in ("mid_write", "rollback", "preparation"):
        folder = tmp_path / mode
        folder.mkdir()
        ledger = folder / qt.SLOTS
        ledger.write_bytes(OLD)
        if mode == "preparation":
            with monkeypatch.context() as cut:
                cut.setattr(qt, "_mark_slots", lambda *args: (_ for _ in ()).throw(ProcessCrash()))
                with pytest.raises(ProcessCrash):
                    qt._prepare_slots(ledger, OLD)
            assert qt.used(folder) == 1
        else:
            qt._prepare_slots(ledger, OLD)
            replacement = dict(json.loads(OLD), used=2,
                               record_id=qt.owned_by("identity", ledger, None)["record_id"])
            ledger.write_bytes(json.dumps(replacement).encode())
            if mode == "rollback":
                qt._finish_slots(ledger, retain_backup=True)
                qt._restore_slots(ledger, OLD)
            assert qt.used(folder) == 1
        assert ledger.read_bytes() == OLD
    assert {(kind, "write") for kind in KINDS} <= operations
    assert {(kind, "delete") for kind in ("intent", "marker", "backup")} <= operations


@pytest.mark.parametrize("kind", [*KINDS, "rollback", "all_sidecars"])
def test_each_foreign_artifact_refused_without_any_change(tmp_path, sink, monkeypatch, kind):
    donor, recipient = tmp_path / "donor", tmp_path / "recipient"
    donor.mkdir()
    recipient.mkdir()
    for folder in (donor, recipient):
        (folder / qt.SLOTS).write_bytes(OLD)
    respondent = Respondent(qt.Reply("not_stated"), qt.Reply("not_stated"))
    qt.mount(respondent)
    # A real unconfirmed start supplies authentic local artifacts of every kind.
    with monkeypatch.context() as cut:
        cut.setattr(threading.Thread, "start", lambda worker: (_ for _ in ()).throw(RuntimeError("no worker")))
        cut.setattr(qt, "_recover_start", lambda path: None)
        for folder in (donor, recipient):
            assert send(sink[0], folder).status == "unavailable"
    if kind == "rollback":
        # Produce the actual legacy rollback request, not a hand-built owner.
        donor_slot = donor / qt.SLOTS
        with monkeypatch.context() as cut:
            cut.setattr(qt, "_mark_slots", lambda *args: (_ for _ in ()).throw(ProcessCrash()))
            with pytest.raises(ProcessCrash):
                qt._restore_slots(donor_slot, OLD)
        suffixes = [".restore.state"]
    else:
        suffixes = list(KINDS.values()) if kind == "all_sidecars" else [KINDS[kind]]
    for suffix in suffixes:
        (recipient / (qt.SLOTS + suffix)).write_bytes((donor / (qt.SLOTS + suffix)).read_bytes())
    before, rows = evidence(recipient), len(sink[1])
    for _ in range(3):
        assert qt._recover_start(recipient / qt.SLOTS) == REFUSED
        result = send(sink[0], recipient, _before_dispatch=lambda proceed: pytest.fail("refused callback ran"))
        assert result.status == "unavailable" and result.result == REFUSED
        assert qt.checkpoint(sink[0], recipient, H) == REFUSED
        assert evidence(recipient) == before
        assert not respondent.calls and len(sink[1]) == rows


@pytest.mark.parametrize("owner", [{"request_id": H}, "unknown", None])
def test_malformed_owner_is_never_legacy(tmp_path, sink, owner):
    slot = tmp_path / qt.SLOTS
    slot.write_bytes(OLD)
    qt._mark_slots(slot, dict(generation=1, mid_write=False, owner=owner))
    qt.mount(Respondent(qt.Reply("not_stated")))
    before = evidence(tmp_path)
    for _ in range(3):
        assert send(sink[0], tmp_path).status == "unavailable"
        assert qt.checkpoint(sink[0], tmp_path, H) == REFUSED
        assert evidence(tmp_path) == before and not sink[1]


def test_recovery_cannot_admit_a_different_primary_record(tmp_path, sink):
    slot = tmp_path / qt.SLOTS
    slot.write_bytes(OLD)
    qt._prepare_slots(slot, OLD)
    replacement = dict(json.loads(OLD), used=2, record_id="f" * 64)
    slot.write_text(json.dumps(replacement), encoding="utf-8")
    before = evidence(tmp_path)
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    for _ in range(3):
        assert qt._recover_start(slot) == REFUSED
        assert send(sink[0], tmp_path).result == REFUSED
        assert qt.checkpoint(sink[0], tmp_path, H) == REFUSED
        assert evidence(tmp_path) == before and not sink[1] and not respondent.calls


@pytest.mark.parametrize("kind", [*KINDS, "rollback"])
def test_legacy_crash_evidence_requires_operator(tmp_path, sink, kind):
    slot = tmp_path / qt.SLOTS
    slot.write_bytes(OLD)
    qt._prepare_slots(slot, OLD)
    if kind == "intent":
        (tmp_path / (qt.SLOTS + ".intent")).write_text(json.dumps({"step": "intent"}), encoding="utf-8")
    else:
        suffix = KINDS["marker" if kind == "rollback" else kind]
        artifact = tmp_path / (qt.SLOTS + suffix)
        record = json.loads(artifact.read_bytes())
        record.pop("owner", None)
        if kind == "rollback":
            record["rollback"] = True
        artifact.write_text(json.dumps(record), encoding="utf-8")
    before = evidence(tmp_path)
    qt.mount(Respondent(qt.Reply("not_stated")))
    for _ in range(3):
        assert qt.checkpoint(sink[0], tmp_path, H) == REFUSED
        # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling C, report path): the runtime reply itself carries the stable
        # refusal code besides status "unavailable", so the contract text is not the only evidence.
        reply = send(sink[0], tmp_path)
        assert reply.status == "unavailable"
        assert reply.result == REFUSED
        assert evidence(tmp_path) == before and not sink[1]
    # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling C, report path): read the committed control contract through this
    # file's location (not the untracked, cwd-relative .build/report.md) and assert dd54eff4's exact operator sentence.
    contract = (Path(__file__).resolve().parents[2] / "docs" / "product_global_specs"
                / "w2_control_contract.md").read_text(encoding="utf-8")
    assert ("Recovery checks every artifact's attempt owner and ledger identity together; "
            "`question_recovery_refused` retains unknown or legacy crash evidence without sending or writing "
            "events, and requires the operator to archive the session, reconcile the primary and backups while "
            "preserving spent slots, then remove only the reconciled recovery sidecars before retrying."
            ) in contract.splitlines()


@pytest.mark.parametrize("cut", ["marker_only", "backup_published", "mid_write", "restored", "backup_removed"])
def test_legacy_checkpoint_cuts_are_read_only(tmp_path, sink, cut):
    slot = tmp_path / qt.SLOTS
    slot.write_bytes(OLD)
    qt._prepare_slots(slot, OLD)
    state = json.loads((tmp_path / (qt.SLOTS + ".state")).read_bytes())
    state.pop("owner")
    marker = dict(state)
    if cut in ("marker_only", "backup_published"):
        state = dict(generation=0, mid_write=False)
    elif cut in ("restored", "backup_removed"):
        state["mid_write"] = False
    (tmp_path / (qt.SLOTS + ".state")).write_text(json.dumps(state), encoding="utf-8")
    (tmp_path / (qt.SLOTS + ".restore.state")).write_text(json.dumps(marker), encoding="utf-8")
    if cut in ("marker_only", "backup_removed"):
        (tmp_path / (qt.SLOTS + ".restore")).unlink()
    else:
        (tmp_path / (qt.SLOTS + ".restore")).write_bytes(OLD)
    before = evidence(tmp_path)
    for _ in range(3):
        assert qt._recover_start(slot) == REFUSED
        assert qt.checkpoint(sink[0], tmp_path, H) == REFUSED
        assert send(sink[0], tmp_path).result == REFUSED
        assert evidence(tmp_path) == before and not sink[1]


def test_ordinary_unowned_legacy_attempt_works(tmp_path, sink):
    (tmp_path / qt.SLOTS).write_bytes(OLD)
    qt._mark_slots(tmp_path / qt.SLOTS, dict(generation=7, mid_write=False))
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    assert send(sink[0], tmp_path).status == "sent"
    assert qt.used(tmp_path) == 2 and len(respondent.calls) == 1
    assert json.loads((tmp_path / qt.SLOTS).read_bytes())["extra"] == [7]


@pytest.mark.parametrize("protocol", ["start", "confirmed", "checkpoint", "rollback"])
@pytest.mark.parametrize("fault", [OSError, ProcessCrash], ids=["io_error", "crash"])
def test_every_owned_durable_write_cut_recovers(tmp_path, monkeypatch, protocol, fault):
    """Discover real writable opens/write/flush/fsync/rename/unlink and event boundaries.

    Each discovered boundary is cut, before and after. No stranded own session is
    skipped. Removing a whole backup/marker/intent step also fails semantic controls.
    """
    original_open, original_replace, original_unlink = Path.open, Path.replace, Path.unlink
    original_start = threading.Thread.start
    fsync, publish, recover = os.fsync, session_frame.write, qt._recover_start
    from g6.harness.workflow.record import ProjectRecord
    from g6.harness.workflow_boundary import EventBoundary

    def exercise(name, cut):
        folder = tmp_path / name
        folder.mkdir()
        monkeypatch.setenv("G6_HOME", str(folder / "home"))
        monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
        record = ProjectRecord("b" * 64)
        run = record.start_run("c" * 64, "tool_calls", "fu3-write-cuts", baseline_sha256=H)
        boundary = EventBoundary(record, "c" * 64, run, "d" * 64, "repair")
        slot = folder / qt.SLOTS
        slot.write_bytes(OLD)
        # Establish an owned primary without spending one of the three slots.
        qt._prepare_slots(slot, OLD)
        qt._finish_slots(slot)
        respondent = Respondent(qt.Reply("not_stated"), qt.Reply("not_stated"))
        qt.mount(respondent)
        operations, descriptors, workers = [], set(), []
        fired = False

        def invoke(label, action, abandon=None):
            nonlocal fired
            result = None
            for when in ("before", "after"):
                operations.append((when, label))
                if not fired and cut == len(operations) - 1:
                    fired = True
                    if when == "after" and abandon:
                        abandon(result)
                    raise fault(str(operations[-1]))
                if when == "before":
                    result = action()
            return result

        class Stream:
            def __init__(self, stream, path):
                self.stream, self.path = stream, path
                descriptors.add(stream.fileno())

            def __enter__(self):
                self.stream.__enter__()
                return self

            def __exit__(self, *args):
                descriptors.discard(self.stream.fileno())
                return self.stream.__exit__(*args)

            def __getattr__(self, key):
                return getattr(self.stream, key)

            def write(self, data):
                return invoke("write " + self.path.name, lambda: self.stream.write(data))

            def flush(self):
                return invoke("flush " + self.path.name, self.stream.flush)

        def opening(path, mode="r", *args, **kwargs):
            if path.parent != folder or not any(flag in mode for flag in "wax+"):
                return original_open(path, mode, *args, **kwargs)
            stream = invoke("open " + path.name, lambda: original_open(path, mode, *args, **kwargs),
                            abandon=lambda opened: opened.close())
            return Stream(stream, path)

        def replacing(path, target):
            if path.parent != folder:
                return original_replace(path, target)
            return invoke("replace " + path.name, lambda: original_replace(path, target))

        def removing(path, *args, **kwargs):
            if path.parent != folder or not path.exists():
                return original_unlink(path, *args, **kwargs)
            return invoke("unlink " + path.name, lambda: original_unlink(path, *args, **kwargs))

        def syncing(fd):
            return invoke("fsync", lambda: fsync(fd)) if fd in descriptors else fsync(fd)

        def event(boundary, kind, data, **kwargs):
            return invoke("event " + kind, lambda: publish(boundary, kind, data, **kwargs))

        def recovering(path):
            if not (fired and fault is ProcessCrash):
                return recover(path)

        def starting(worker):
            workers.append(worker)
            return original_start(worker)

        with monkeypatch.context() as observation:
            observation.setattr(Path, "open", opening)
            observation.setattr(Path, "replace", replacing)
            observation.setattr(Path, "unlink", removing)
            observation.setattr(os, "fsync", syncing)
            observation.setattr(session_frame, "write", event)
            observation.setattr(qt, "_recover_start", recovering)
            if protocol != "confirmed":
                observation.setattr(threading.Thread, "start", lambda worker: (_ for _ in ()).throw(RuntimeError()))
            else:
                observation.setattr(threading.Thread, "start", starting)
            if protocol == "rollback":
                # LEAD NOTE 2026-12-11 (w2b fu6, :385 note): the primary's forward publication is interrupted
                # once, at whichever boundary the source really uses. A plain Path.write_bytes(slot) is torn;
                # qt._atomic_slot_file(slot) publishes and then raises, as its post-replace check can. The
                # rollback restore that follows is never faulted, so :385 needs the byte-exact restore.
                write, atomic = Path.write_bytes, qt._atomic_slot_file
                interrupted = False

                def partial(path, data):
                    nonlocal interrupted
                    if path == slot and not interrupted:
                        interrupted = True
                        write(path, b'{"used":')
                        raise OSError("primary interrupted")
                    return write(path, data)

                def published(path, data):
                    nonlocal interrupted
                    if Path(path) != slot or interrupted:
                        return atomic(path, data)
                    interrupted = True
                    atomic(path, data)
                    raise OSError("primary publication interrupted after replace")

                observation.setattr(Path, "write_bytes", partial)
                observation.setattr(qt, "_atomic_slot_file", published)
            try:
                if protocol in ("start", "confirmed"):
                    send(boundary, folder)
                else:
                    qt.checkpoint(boundary, folder, H)
            except (OSError, ProcessCrash):
                if cut is None and protocol != "rollback":
                    raise
        for worker in workers:
            worker.join(3)
            assert not worker.is_alive(), "confirmed protocol left its worker suspended"
        assert cut is None or fired, (cut, operations)
        held = qt.owned_by("inventory", slot, None)
        confirmed = (held["state"].get("start_outcome") == "started"
                     or (held["intent"] is not None and held["intent"]["step"] == "started"))
        assert [qt.used(folder) for _ in range(3)] == ([2] * 3 if confirmed else [1] * 3)
        if protocol in ("start", "confirmed", "rollback") and not confirmed:
            assert slot.read_bytes() == OLD
        rows = record.events(task=boundary.task)
        sent = [row for row in rows if row.kind == "question_dispatched"]
        cancelled = [row for row in rows if row.kind == "question_dispatch_cancelled"]
        if protocol == "start" or (protocol == "confirmed" and not confirmed):
            assert len(cancelled) == len(sent) <= 1
            assert not respondent.calls
            assert not [row for row in rows if row.kind == "question_received"]
        assert qt.checkpoint(boundary, folder, H) != REFUSED
        calls = len(respondent.calls)
        assert send(boundary, folder).status == "sent", (cut, operations)
        assert len(respondent.calls) == calls + 1
        return operations

    operations = exercise("baseline", None)
    labels = {label for _, label in operations}
    assert {"write " + qt.SLOTS + ".restore.tmp", "write " + qt.SLOTS + ".restore.state.tmp",
            "unlink " + qt.SLOTS + ".restore.state"} <= labels
    marker = operations.index(("after", "replace " + qt.SLOTS + ".restore.state.tmp"))
    backup = operations.index(("before", "replace " + qt.SLOTS + ".restore.tmp"))
    assert marker < backup
    consumed = min(i for i, (_, label) in enumerate(operations)
                   if label in {"unlink " + qt.SLOTS + ".restore", "replace " + qt.SLOTS + ".restore"})
    removed = operations.index(("before", "unlink " + qt.SLOTS + ".restore.state"))
    assert consumed < removed
    if protocol == "start":
        assert "event question_dispatch_cancelled" in labels
    if protocol in ("start", "confirmed"):
        assert {"unlink " + qt.SLOTS + ".intent", "event question_dispatched"} <= labels
        intent_published = operations.index(("after", "replace " + qt.SLOTS + ".intent.tmp"))
        assert intent_published < marker
    if protocol == "confirmed":
        assert "event question_received" in labels
    for index, label in enumerate(operations):
        trace = exercise("cut" + str(index), index)
        assert trace[:index + 1] == operations[:index + 1], (index, label, trace)
