"""Unrun candidates: a real withdrawal between a guard and the source open.

The worker may commit only while production holds no relevant lock. If a repair
holds the lock across the read, the worker waits and the read precedes withdrawal.
"""
from __future__ import annotations

from threading import Event, Thread

import pytest

from g6.core import cloud_consent as cloud
from g6._context_engine import _engine as engine, _refresh, _walk
from g6._context_engine._registry import ProjectStore, Refused
from tests.knowledge.corpus.rig import NOW
from tests.limits.test_context_engine import PROVIDER, grant, project


@pytest.mark.parametrize("phase", ["walk", "index"])
@pytest.mark.parametrize("stop", ["none", "revoke", "unshare"])
def test_no_source_open_after_guard_gap_withdrawal(tmp_path, monkeypatch, phase, stop):
    rig, folder, source, store = project(tmp_path, monkeypatch, retention="audit")
    scope = grant(source)
    previous = store.published().number
    old_index = store.index_path("sqlite", previous).read_bytes()
    copies = {p.name: p.read_bytes() for p in (store.folder / "retained").glob("*")}
    (folder / "ledger.md").write_text("# Replacement\n\nThe replacement reserve is 41.\n", encoding="utf-8")
    reader_module = _walk if phase == "walk" else _refresh
    real_read = reader_module.read_file
    completed = Event()
    workers, errors, reads, triggered = [], [], [], []

    def withdraw():
        try:
            if stop == "revoke":
                ProjectStore(rig.binding).revoke(source)
            else:
                cloud.revoke(scope, PROVIDER)
            completed.set()
        except BaseException as exc:
            errors.append(exc)

    def read(path, *args, **kwargs):
        if stop != "none" and not triggered:
            triggered.append(True)
            thread = Thread(target=withdraw, daemon=True)
            workers.append(thread)
            thread.start()
            completed.wait(2)  # a fixed lock blocks withdrawal until after this read
        # This is immediately before the REAL source-file read, after the guard.
        reads.append((path.name, completed.is_set()))
        return real_read(path, *args, **kwargs)

    monkeypatch.setattr(reader_module, "read_file", read)
    try:
        done = engine.refresh(rig.to(PROVIDER, "refresh"), clock=lambda: NOW)
    except Refused as exc:
        assert exc.code == _refresh.REFRESH_FAILED
        done = {"state": "unavailable"}
    finally:
        for thread in workers:
            thread.join(5)
    assert not errors and all(not thread.is_alive() for thread in workers)
    assert store.index_path("sqlite", previous).read_bytes() == old_index
    if stop == "none":
        assert reads == [("ledger.md", False)] and done["state"] == "published"
    else:
        assert completed.is_set(), "control: the real withdrawal finished"
        assert not [name for name, after in reads if after], f"source opened after withdrawal: {reads}"
        if done["state"] != "published":
            assert store.published().number == previous
            assert {p.name: p.read_bytes() for p in (store.folder / "retained").glob("*")} == copies
            assert not store.index_path("sqlite", previous + 1).exists()

# LEAD NOTE 2026-12-03: ruling CE2-D1 (known limit): a source read already past the permission check when the person withdraws finishes; its result is refused after the read and never published. Holding a lock across every read is not done in 0.3.0.
# Each node below fails on purpose at this commit and is held strict, so it fails the run the moment it
# starts passing; the lead removes it then. Nothing else in this file is changed.
import pytest as _lead_pytest

_LEAD_KNOWN = {
    'test_no_source_open_after_guard_gap_withdrawal[revoke-walk]': 'ruling CE2-D1 (known limit): a source read already past the permission check when the person withdraws finishes; its result is refused after the read and never published. Holding a lock across every read is not done in 0.3.0.',
    'test_no_source_open_after_guard_gap_withdrawal[unshare-walk]': 'ruling CE2-D1 (known limit): a source read already past the permission check when the person withdraws finishes; its result is refused after the read and never published. Holding a lock across every read is not done in 0.3.0.',
    'test_no_source_open_after_guard_gap_withdrawal[revoke-index]': 'ruling CE2-D1 (known limit): a source read already past the permission check when the person withdraws finishes; its result is refused after the read and never published. Holding a lock across every read is not done in 0.3.0.',
    'test_no_source_open_after_guard_gap_withdrawal[unshare-index]': 'ruling CE2-D1 (known limit): a source read already past the permission check when the person withdraws finishes; its result is refused after the read and never published. Holding a lock across every read is not done in 0.3.0.',
}


@_lead_pytest.fixture(autouse=True)
def _lead_known_until_repaired(request):
    reason = _LEAD_KNOWN.get(request.node.name)
    if reason:
        request.applymarker(_lead_pytest.mark.xfail(strict=True, reason=reason))
