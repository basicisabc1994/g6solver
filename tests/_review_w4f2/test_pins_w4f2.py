# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Review w4f2 pins: tests that PASS on 0ec7c29e and fail on one single-line mutation that every test of the
foundation (its five files and tests/_review_w4f1) survives. Each names its mutation from the report's table.
They are offered as tests to adopt; none is a finding by itself."""
import dataclasses
import os
import stat
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests.harness.w4_kit import Clock, boundary, installation, typed_events  # noqa: F401

EVENT = "a" * 64


def _compose(root, **kwargs):
    from g6.harness.protected_inventory import compose_protected_set
    return compose_protected_set(root, attachments=("runtime/bounds.json",), **kwargs)


def _budget(boundary, ceilings=None):
    from g6.harness.shared_budget import FAST_REVIEW, SharedBudget
    return SharedBudget(ceilings or FAST_REVIEW, boundary, clock=Clock())


# -- M04: the resolver itself refuses a short (8.3) spelling -----------------------------------------------------------

def test_pin_m04_the_resolver_refuses_the_short_spelling_of_an_existing_name(installation):
    """Contract: 'An existing part must occur in its parent's listing under exactly the supplied spelling: short
    names ... are refused.' The earlier review's short-name tests pass with that check removed, because the
    classifier's own resolution then denies the write; nothing asserts the resolver's answer."""
    import ctypes
    from g6.harness.protected_inventory import resolve_destination
    if os.name != "nt":
        pytest.skip("8.3 short names are a Windows volume feature")
    target = installation / "runtime" / "bounds.json"
    buffer = ctypes.create_unicode_buffer(2048)
    if not ctypes.windll.kernel32.GetShortPathNameW(str(target), buffer, 2048):
        pytest.skip("the volume gave no short name")
    alias = Path(buffer.value).name
    if alias == target.name:
        pytest.skip("the volume keeps no 8.3 name for this file")
    assert os.path.samefile(installation / "runtime" / alias, target)
    assert resolve_destination(installation, "runtime/" + alias).status == "unsafe"
    assert resolve_destination(installation, "runtime/bounds.json").status == "plain"


# -- M08: two names in one folder that differ only in case ----------------------------------------------------------------

def test_pin_m08_two_listed_names_that_differ_only_in_case_are_both_refused_by_the_walk(monkeypatch):
    """Contract: 'differently cased aliases ... are refused'; 'Alias, link and multiple-name checks use each
    folder's existing listing once.' No test lists two such names (Windows cannot hold them in an ordinary
    folder), so the listing is injected."""
    from g6.core.reading import Listed
    from g6.harness import protected_inventory as module
    root = Path("synthetic").absolute()

    def found(number):
        return SimpleNamespace(st_mode=stat.S_IFREG | 0o644, st_nlink=1, st_ino=number, st_dev=1, st_size=1)

    listing = [Listed("Gate.py", found(1)), Listed("gate.py", found(2)), Listed("other.py", found(3))]
    monkeypatch.setattr(module, "contained", lambda *args, **kwargs: root)
    monkeypatch.setattr(module, "walk", lambda top: iter([(str(root), [], listing)]))
    assert dict(module._walk(root, module._Scan())) == {"Gate.py": False, "gate.py": False, "other.py": True}


# -- M09: a name Windows rereads, present in the installation --------------------------------------------------------------

def test_pin_m09_a_listed_name_the_platform_rereads_is_unsafe(installation):
    """``notes.txt.`` can be made (through the verbatim form) and is opened by ordinary code as ``notes.txt``. The
    repair replaced the per-entry resolver by ``exact(path) == str(path)``; no test has such a name."""
    from g6.harness.protected_inventory import scan_manifest
    if os.name != "nt":
        pytest.skip("Windows trims a trailing dot")
    inv = _compose(installation)
    assert scan_manifest(inv).status == "complete"                       # control
    # LEAD NOTE 2026-11-30 (SD-2): the reread name sits inside the package; beside it nothing is listed.
    odd = "\\\\?\\" + str(installation / "g6" / "notes.txt.")
    with open(odd, "wb") as handle:
        handle.write(b"stand-in")
    try:
        assert "notes.txt." in os.listdir(installation / "g6")
        again = _compose(installation)
        assert again.status == "unsafe" and again.unsafe
        got = scan_manifest(inv)
        assert got.status == "unreadable" and got.unsafe
    finally:
        os.unlink(odd)


# -- M13: a record inside the installation and an unsafe name outside the package -------------------------------------------

def test_pin_m13_an_overlapping_record_is_incomplete_even_with_an_unsafe_name_outside_the_package(installation):
    """Contract: 'A workflow-record root at, under or above the installation root makes the inventory
    incomplete.' The change's tests reach only the early return (an unsafe name inside the package)."""
    # LEAD NOTE 2026-11-30 (SD-2): inside the package and still no discovery input (not .py, not a certificate),
    # so it reaches the later status line this node pins.
    (installation / "g6" / "keys.json").write_bytes(b"refused stand-in")
    outside = _compose(installation)
    assert outside.status == "unsafe" and outside.unsafe               # control: without the overlap
    inside = _compose(installation, workflow_root=installation / "record")
    assert inside.status == "incomplete" and inside.unsafe


# -- M17: the union becomes unknown after composition -----------------------------------------------------------------------

@pytest.mark.parametrize("damage", ["incomplete", "empty_bound", "empty_patterns", "raises", "not_a_set"])
def test_pin_m17_a_union_that_is_unknown_at_scan_time_withholds_completeness(installation, monkeypatch, damage):
    """Contract: 'unknown unions withhold completeness'; 'Each scan calls that factory'. The change tests the
    damage at composition only, where the scan returns early."""
    from g6.distill import merge_evidence_gate as seam
    from g6.harness.protected_inventory import learning_held, scan_manifest
    inv = _compose(installation)
    baseline = scan_manifest(inv)
    assert inv.status == baseline.status == "complete"
    original = seam.protected_set()

    def load():
        if damage == "raises":
            raise ValueError("the certificates cannot be read")
        if damage == "not_a_set":
            return None
        return dataclasses.replace(original, **{"incomplete": {"complete": False}, "empty_bound": {"bound": ()},
                                                "empty_patterns": {"patterns": ()}}[damage])

    monkeypatch.setattr(seam, "protected_set", load)
    got = scan_manifest(inv)
    assert got.status in ("partial", "unreadable") and learning_held(got, baseline=baseline)


# -- M22: a destination the system cannot resolve --------------------------------------------------------------------------

@pytest.mark.parametrize("error", [OSError, RuntimeError])
def test_pin_m22_a_destination_that_cannot_be_resolved_is_an_unsafe_path(installation, monkeypatch, error):
    """The repair's ``resolution_failed`` branch: no test makes resolution fail."""
    from g6.harness.protected_inventory import resolve_destination
    from g6.harness.protected_observation import classify_tool
    inv = _compose(installation)
    destination = resolve_destination(installation, "task.py")
    assert classify_tool(inv, "write", (destination,), tool_event_id=EVENT).decision == "allow"      # control
    real = Path.resolve

    def failing(self, *args, **kwargs):
        if self.name == "task.py":
            raise error("the system could not resolve this name")
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Path, "resolve", failing)
    got = classify_tool(inv, "write", (destination,), tool_event_id=EVENT)
    assert got.decision == "deny_unsafe_path" and "target_sha256" in got.data


# -- M28: a previous snapshot stored as a duplicate ------------------------------------------------------------------------

def test_pin_m28_a_previous_snapshot_stored_as_a_duplicate_is_referenced_and_breached():
    from g6.harness.protected_inventory import ProtectedManifest
    from g6.harness.protected_observation import record_snapshot
    from g6.harness.workflow.typed_writer import WriteResult
    before = ProtectedManifest("a" * 64, (), "complete")
    after = dataclasses.replace(before, set_sha256="b" * 64)
    writes = []

    def write(kind, data):
        writes.append((kind, dict(data)))
        return WriteResult("duplicate", "c" * 64)

    got = record_snapshot(SimpleNamespace(write=write), after, moment="after",
                          previous=(before, WriteResult("duplicate", "d" * 64)))
    assert [kind for kind, _ in writes] == ["protected_snapshot", "protected_breach"]
    assert writes[0][1]["previous_event"] == "d" * 64 and writes[1][1]["before_event"] == "d" * 64
    assert got.breach is not None and got.breach.status == "duplicate"


# -- M36: a child's sends imported by a send that skips the yielded caller --------------------------------------------------

def test_pin_m36_imported_sends_are_charged_when_the_send_skips_the_yielded_caller(boundary):
    """Contract: 'Imported scoped counts and local attempts not covered by these tickets charge the shared meter
    at exit.' Through the yielded caller the local meter's count covers the import as well, so the first term of
    the exit charge can be removed with every test passing; only a send made beside the caller needs it."""
    from g6.core.model_calls import note_child_model_calls, note_model_call
    from g6.harness.shared_budget import SLOW_REVIEW

    class Supervising:
        def complete(self, system, user, *, max_tokens):
            note_model_call()
            note_child_model_calls(scoped=3, process=3)
            return "offline"

    shared, backend = _budget(boundary, SLOW_REVIEW), Supervising()
    with shared.backend_request(backend, max_output_chars=100):
        backend.complete("", "", max_tokens=1)
    assert shared.requests == 4


# -- M38: a request still pending when the work scope closes ---------------------------------------------------------------

def test_pin_m38_a_request_pending_at_the_end_keeps_every_later_snapshot_incomplete(boundary):
    """Contract: 'Pending requests/runs ... prevent a complete end.' The end snapshot is incomplete either way
    (it looks at the pending set itself); the taint is what keeps a later snapshot from saying complete."""
    shared = _budget(boundary)
    with shared.work(minimum_seconds=1, cleanup_confirmed=True):
        ticket = shared.reserve_request()
    assert typed_events(boundary)[-1].data["complete"] is False
    shared.sent(ticket)
    shared.settle_request(ticket)
    assert shared.snapshot(complete=True).status == "written"
    assert typed_events(boundary)[-1].data["complete"] is False


# -- M40: a sent request, then a retry refused by a later guard ---------------------------------------------------------------

def test_pin_m40_a_retry_refused_after_an_earlier_send_is_not_recorded_as_sent(boundary):
    """Contract: 'Each ticket checks the counter at the next note or context exit before recording sent ... A
    refused ticket retains its own refused/settled facts.' The change tests refusal-then-send; in that order the
    ticket's own starting count is zero anyway. This is send-then-refusal."""
    from g6.core.model_calls import counting, note_model_call

    class Refused(RuntimeError):
        pass

    def deny():
        raise Refused("a guard further in refuses this note")

    class Retrying:
        def complete(self, system, user, *, max_tokens):
            note_model_call()                                # sent
            try:
                with counting(before_call=deny):
                    note_model_call()                        # the retry: refused before it is sent
            except Refused:
                pass
            return "offline"

    shared = _budget(boundary)
    with shared.backend_request(Retrying(), max_output_chars=100) as caller:
        caller.complete("", "", max_tokens=1)
    observed = [e for e in typed_events(boundary) if e.kind == "request_observed"]
    first, second = dict.fromkeys(e.data["request_id"] for e in observed)
    assert [e.data["stage"] for e in observed if e.data["request_id"] == first] == ["reserved", "sent", "settled"]
    assert [e.data["stage"] for e in observed if e.data["request_id"] == second] == ["reserved", "refused", "settled"]
    assert shared.requests == 2
