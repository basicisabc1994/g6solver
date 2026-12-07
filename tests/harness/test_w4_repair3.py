# SPDX-License-Identifier: Apache-2.0
"""Review-3 regressions: deterministic scope lifetimes and discovery preflight."""
# ruff: noqa: F811
import os
import threading
from pathlib import Path

import pytest

from g6.core.model_calls import note_child_model_calls, note_model_call
from g6.core.reading import Listed
from g6.harness import protected_inventory as inventory
from g6.harness.shared_budget import BudgetRefused
from g6.self_training.merge_gate import ProtectedSet
from tests.harness.test_w4_repair import metadata
from tests.harness.test_w4_repair import observed_budget  # noqa: F401
from tests.workflow.test_typed_writer_units import memory_writer  # noqa: F401


def _send(shared, backend):
    if backend:
        with shared.backend_request(object(), max_output_chars=100):
            note_model_call()
    else:
        note_model_call()


@pytest.mark.parametrize("backend", [False, True], ids=["orphan", "backend"])
@pytest.mark.parametrize("closing", ["neither", "first", "second"])
def test_independent_work_guards_survive_overlap_and_either_exit(observed_budget, closing, backend):
    shared, events = observed_budget
    first_open, second_open, first_done, second_done = [threading.Event() for _ in range(4)]
    sent, errors = [], []

    def spend():
        admitted = 0
        for _ in range(3):
            try:
                _send(shared, backend)
                admitted += 1
            except BudgetRefused:
                pass
        sent.append(admitted)

    def first():
        try:
            with shared.work(minimum_seconds=0, cleanup_confirmed=True):
                first_open.set()
                assert second_open.wait(5)
                if closing == "second":
                    assert second_done.wait(5)
                if closing != "first":
                    spend()
        except BaseException as error:
            errors.append(error)
        finally:
            first_done.set()

    def second():
        try:
            assert first_open.wait(5)
            with shared.work(minimum_seconds=0, cleanup_confirmed=True):
                second_open.set()
                if closing != "second":
                    assert first_done.wait(5)
                if closing == "first":
                    spend()
        except BaseException as error:
            errors.append(error)
        finally:
            second_done.set()

    threads = [threading.Thread(target=first), threading.Thread(target=second)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(10)
    assert not errors and not any(thread.is_alive() for thread in threads), errors
    assert (sent, shared.requests) == ([2], 2)
    assert not shared._pending
    snapshots = [data for kind, data in events if kind == "budget_snapshot"]
    assert [data["complete"] for data in snapshots] == [False, False, False, True]


@pytest.mark.parametrize("after_exit", [False, True], ids=["before", "after"])
def test_imports_reconcile_after_backend_exit(observed_budget, after_exit):
    shared, events = observed_budget
    release, done = threading.Event(), threading.Event()
    errors = []

    def receipt():
        try:
            assert release.wait(5)
            note_child_model_calls(scoped=2, process=2)
        except BaseException as error:
            errors.append(error)
        finally:
            done.set()

    with shared.work(minimum_seconds=0, cleanup_confirmed=True):
        with shared.backend_request(object(), max_output_chars=100):
            child = threading.Thread(target=receipt)
            child.start()
            if not after_exit:
                release.set()
                assert done.wait(5)
        release.set()
        assert done.wait(5)
        child.join(5)
    assert not errors and not child.is_alive(), errors
    assert (shared.requests, events[-1][1]["complete"]) == (3, False)
    assert any(kind == "limit_reached" and data["category"] == "requests"
               and data["action"] == "breach" for kind, data in events)


@pytest.mark.skipif(os.name != "nt", reason="Windows discovery glob matching")
@pytest.mark.parametrize("phase", ["compose", "scan"])
@pytest.mark.parametrize("name,links", [
    (".env-folder/hidden.PY", 1),
    ("linked.PY", 2),
    (".env-folder/certificate/Certificate.JSON", 1),
], ids=["secret_upper", "link_upper", "certificate_upper"])
def test_discovery_case_variants_refused_before_factory(monkeypatch, phase, name, links):
    _discovery(monkeypatch, phase, name, links, over_bytes=False)


@pytest.mark.skipif(os.name != "nt", reason="Windows discovery glob matching")
@pytest.mark.parametrize("phase", ["compose", "scan"])
@pytest.mark.parametrize("name", ["source.PY", "certificate/Certificate.JSON"])
def test_discovery_case_variants_consume_byte_allowance(monkeypatch, phase, name):
    _discovery(monkeypatch, phase, name, 1, over_bytes=True)


def _discovery(monkeypatch, phase, name, links, *, over_bytes):
    import g6
    from g6.distill import merge_evidence_gate

    root = Path("synthetic-discovery").absolute()
    package = root / "g6"
    monkeypatch.setattr(g6, "__file__", str(package / "__init__.py"))
    policy = ProtectedSet(("gate",), ("g6/pinned.dat",))
    entry = Listed(name, metadata(st_nlink=links, st_size=inventory.MAX_BYTES + 1 if over_bytes else 3))
    pinned = Listed("pinned.dat", metadata())

    def listing(base, scan):
        if base == package:
            return iter(((entry, True), (pinned, True)))
        return iter(((Listed("g6/" + name, entry.info), True),
                     (Listed("g6/pinned.dat", pinned.info), True)))

    monkeypatch.setattr(inventory, "_walk", listing)
    monkeypatch.setattr(inventory, "contained", lambda base, *a, **k: base)
    monkeypatch.setattr(inventory, "_entry", lambda base, rel, *a, **k:
                        inventory.ManifestEntry(rel, 0o100644, 3, "a" * 64))
    reached = []

    def factory():
        reached.append(name)
        return policy

    monkeypatch.setattr(merge_evidence_gate, "protected_set", factory)
    if phase == "compose":
        result = inventory.compose_protected_set(root, workflow_root=root.parent / "records")
    else:
        inv = inventory.ProtectedInventory(root, policy, (), None, (), "complete")
        result = inventory.scan_manifest(inv)
    assert not reached, (phase, reached, result.status)
    assert result.status in (("incomplete", "partial") if over_bytes else ("unsafe", "unreadable"))
