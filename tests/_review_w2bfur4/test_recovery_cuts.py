"""Fault every observed filesystem boundary in an actual generation-bound recovery."""
import os
from pathlib import Path

import pytest

from g6.harness import question_transport as qt
from tests._review_w2bfur4.test_startup import OLD, ProcessCrash


@pytest.mark.parametrize("mode", ["present", "absent", "fallback"])
@pytest.mark.parametrize("fault", [OSError, ProcessCrash], ids=["io_error", "crash"])
def test_each_recovery_io_cut_reopens_exact_prior_bytes(tmp_path, monkeypatch, mode, fault):
    """Includes completed-marker cuts, fallback rebinding, fsyncs and cleanup errors.

    Seed through production backup/marker publication, then simulate an interrupted
    primary mutation. Enumerate the real successful recovery's I/O trace, injecting
    one transient exception immediately before and after each primitive operation.
    """
    previous = None if mode == "absent" else OLD

    def seed(name):
        folder = tmp_path / name
        folder.mkdir()
        slot = folder / qt.SLOTS
        if previous is not None:
            slot.write_bytes(previous)
        qt._prepare_slots(slot, previous)
        slot.write_bytes(b'{"used": 2, "interrupted": true}')
        return folder, slot

    def recover(slot, cut):
        operations = []
        originals = {name: getattr(Path, name) for name in ("read_bytes", "write_bytes", "replace", "unlink")}
        original_atomic, original_fsync = qt._atomic_slot_file, os.fsync
        fired = False
        # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling C): fallback mode arms one transient primary restoration failure.
        transient = mode == "fallback"

        def point(label):
            nonlocal fired
            operations.append(label)
            if cut == len(operations) - 1 and not fired:
                fired = True
                raise fault("recovery cut: " + label)

        def invoke(label, action):
            point("before " + label)
            value = action()
            point("after " + label)
            return value

        def wrap(name):
            def operation(path, *args, **kwargs):
                def action():
                    nonlocal transient
                    # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling C): the envelope can no longer replace the primary;
                    # fail the primary's first fsynced restoration (question_slots.json.tmp -> question_slots.json)
                    # once instead, armed only while that temporary holds the exact prior bytes.
                    if (transient and name == "replace" and path.name == qt.SLOTS + ".tmp"
                            and Path(args[0]).name == qt.SLOTS and originals["read_bytes"](path) == previous):
                        transient = False
                        raise OSError("transient primary restoration failure")
                    return originals[name](path, *args, **kwargs)
                return invoke(name + " " + path.name, action)
            return operation

        with monkeypatch.context() as instrumentation:
            for name in originals:
                instrumentation.setattr(Path, name, wrap(name))
            instrumentation.setattr(qt, "_atomic_slot_file", lambda path, data:
                invoke("atomic " + path.name, lambda: original_atomic(path, data)))
            instrumentation.setattr(os, "fsync", lambda fd: invoke("fsync", lambda: original_fsync(fd)))
            try:
                try:
                    qt._restore_slots(slot, previous)
                except OSError as error:
                    # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling C): the retry control. Only the armed transient
                    # failure is retried, inside the same instrumentation, so the retry's I/O is cut, too.
                    if error.args != ("transient primary restoration failure",):
                        raise
                    qt._restore_slots(slot, previous)
                if cut is None:
                    assert not transient
            except (OSError, ProcessCrash):
                if cut is None:
                    raise
        return operations, fired

    _, baseline = seed("baseline")
    operations, _ = recover(baseline, None)
    if mode == "fallback":
        # LEAD NOTE 2026-12-09 (w2b fu3 r1, ruling C): the first primary restoration replace fails (no "after"),
        # the retry's completes.
        assert [label for label in operations if label.endswith(" replace " + qt.SLOTS + ".tmp")] == [
            "before replace " + qt.SLOTS + ".tmp", "before replace " + qt.SLOTS + ".tmp",
            "after replace " + qt.SLOTS + ".tmp"]
    for index, expected_operation in enumerate(operations):
        folder, slot = seed("cut" + str(index))
        trace, fired = recover(slot, index)
        assert fired, (index, expected_operation, trace)
        observations = [qt.used(folder) for _ in range(3)]
        assert observations == ([0] * 3 if previous is None else [1] * 3), (
            mode, fault.__name__, index, expected_operation, observations,
            {p.name: p.read_bytes() for p in folder.iterdir() if p.is_file()})
        assert (not slot.exists()) if previous is None else slot.read_bytes() == previous
    print(f"Exercised {len(operations)} recovery cuts: {mode}, {fault.__name__}")
