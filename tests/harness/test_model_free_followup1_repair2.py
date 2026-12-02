# SPDX-License-Identifier: Apache-2.0
"""FR2: preserve observed controls, guard lock starts, and disclose report recovery."""
import io
import os
import subprocess
import types
from pathlib import Path

import pytest

from g6.core import component_process
from g6.harness import model_free_probes as mf, probe_custody as pc
from g6.workforce import receipt_store
from tests.harness.test_model_free_followup1 import retained_probe
from tests.harness.test_model_free_followup1_repair1 import custody_transport as custody_transport
from tests.harness.test_model_free_repair3 import clock as clock, run


@pytest.mark.parametrize("retained", [False, True], ids=["new", "retained"])
@pytest.mark.parametrize("signal", ["none", "one-shot", "read-error-once"])
def test_first_outer_control_survives_custody(monkeypatch, clock, custody_transport, retained, signal):
    root, files, starts, reads, state = custody_transport
    tree, change, derived, old = retained_probe(monkeypatch)
    pending, observed = [False], []
    state["hook"] = lambda event: pending.__setitem__(0, signal != "none") if event == "lock" else None

    def stop_requested():
        if not pending[0]:
            return False
        pending[0] = False
        observed.append(signal)
        if signal == "read-error-once":
            raise OSError("recorded transient stop-read failure")
        return True

    with component_process.window(300, stop_requested=stop_requested):
        if signal == "none":
            result = run(mf.Derived() if retained else derived, change, folder=root,
                         retained=[old] if retained else [])
            assert result.custody[0].status == "saved" and starts
        else:
            with pytest.raises(component_process.ExecutionInterrupted) as caught:
                run(mf.Derived() if retained else derived, change, folder=root,
                    retained=[old] if retained else [])
            assert caught.value.stopped
            assert observed == [signal]


@pytest.mark.parametrize("control_type", [component_process.ExecutionInterrupted, component_process.ContainmentFailure])
@pytest.mark.parametrize("status", ["saved", "error"])
def test_custody_reply_cannot_replace_first_control(monkeypatch, clock, control_type, status):
    tree, change, derived, old = retained_probe(monkeypatch)
    first = control_type("first recorded control")
    if isinstance(first, component_process.ExecutionInterrupted):
        first.stopped = True
    second = component_process.ContainmentFailure("later recorded control")
    pending, observed = [], []

    def checkpoint():
        if pending:
            raise pending.pop(0)

    def save(folder, source, manifest, guard):
        pending.extend([first, second])
        for _ in range(2):
            try:
                guard()
            except mf.LETS_THROUGH as exc:
                observed.append(exc)
        return pc.Saved("d" * 64, "f" * 64, 1, 1, status, "none" if status == "saved" else "io")

    monkeypatch.setattr(component_process, "checkpoint", checkpoint)
    monkeypatch.setattr(pc, "save", save)
    with pytest.raises(control_type, match="first recorded control") as caught:
        run(derived, change)
    assert caught.value is first
    assert observed == [first, second]


@pytest.fixture
def lock_transport(monkeypatch):
    events, state = [], dict(hook=lambda *event: None)

    def event(kind, *values):
        events.append((kind, *values))
        state["hook"](kind, *values)

    class Handle(io.BytesIO):
        def fileno(self):
            return 123

        def close(self):
            event("close", self.getvalue())
            super().close()

    def opening(path, mode):
        event("open", path.name, mode)
        return Handle(b"existing sidecar bytes")

    monkeypatch.setattr(Path, "mkdir", lambda path, **kwargs: event("mkdir", path.name, kwargs))
    monkeypatch.setattr(Path, "open", opening)
    if os.name == "nt":
        import msvcrt
        monkeypatch.setattr(msvcrt, "locking", lambda fd, mode, size: event("lock", mode, size))
    else:
        import fcntl
        monkeypatch.setattr(fcntl, "flock", lambda fd, mode: event("lock", mode))
    return events, state


@pytest.mark.parametrize("interruption", ["none", "time", "stop"])
@pytest.mark.parametrize("boundary", ["mkdir", "lock"])
def test_real_lock_checks_directory_and_acquisition(monkeypatch, clock, custody_transport,
                                                  lock_transport, interruption, boundary):
    root, files, starts, reads, state = custody_transport
    events, transport = lock_transport
    custody_mkdirs = []
    monkeypatch.setattr(Path, "is_dir", lambda path: path == root.parents[2])

    def hook(event, *values):
        if event == "mkdir" and values[0] == "probe_custody":
            custody_mkdirs.append(values)
        if event == boundary and (event != "mkdir" or
                                  (values[0] == "probe_custody" and len(custody_mkdirs) == 2)):
            if interruption == "time":
                clock[0] = 1061
            elif interruption == "stop":
                state["stopped"] = True

    transport["hook"] = hook

    def guard():
        if clock[0] >= 1060 or state["stopped"]:
            raise component_process.ExecutionInterrupted("recorded lock-boundary interruption")

    # Exercise custody's forwarding and the actual lock generator together.
    monkeypatch.setattr(pc, "_locked", receipt_store._locked)
    saved = pc.save(root, b"check", dict(review_sha256="a" * 64, artifact_sha256="b" * 64), guard)
    assert saved.status == ("saved" if interruption == "none" else "error")
    opened = any(event[0] == "open" for event in events)
    assert opened is (interruption == "none" or boundary == "lock")
    assert bool(starts) is (interruption == "none")


def test_lock_helper_itself_checks_after_acquisition(monkeypatch, lock_transport):
    events, state = lock_transport
    observed = []
    path = Path.cwd() / ".build" / "recorded-lock" / "index.json"
    monkeypatch.setattr(Path, "is_dir", lambda directory: directory == path.parent.parent)

    def guard():
        observed.append(events[-1][0] if events else "before-mkdir")
        if observed[-1] == "lock":
            raise component_process.ExecutionInterrupted("recorded acquired lock interruption")

    with pytest.raises(component_process.ExecutionInterrupted, match="acquired lock"):
        with receipt_store._locked(path, guard):
            pytest.fail("interrupted lock must not yield")
    assert observed == ["before-mkdir", "mkdir", "lock"]
    assert [row[0] for row in events] == ["mkdir", "open", "lock", "lock", "close"]


@pytest.mark.parametrize("explicit_none", [False, True])
def test_unguarded_lock_matches_base_bytes_and_operations(lock_transport, explicit_none):
    events, state = lock_transport
    baseline = types.ModuleType(receipt_store.__name__)
    source = subprocess.check_output(["git", "show", "6faa7aef:src/g6/workforce/receipt_store.py"], encoding="utf-8")
    exec(compile(source, "baseline_receipt_store.py", "exec"), baseline.__dict__)
    path = Path("index.json")
    with baseline._locked(path):
        events.append(("body",))
    expected = list(events)
    events.clear()
    with receipt_store._locked(path, *([None] if explicit_none else [])):
        events.append(("body",))
    assert events == expected
    assert events[-1] == ("close", b"existing sidecar bytes")


def test_limit_explicitly_discloses_late_report_recovery():
    sentence = ("Recovery belonging to a report commit that has already started may start its own operations "
                "after the deadline or a stop: the unlink, or the spare write and replace.")
    assert sentence in mf.__doc__
    assert "except for recovery belonging to a report commit that has already started" in mf.run.__doc__
