# SPDX-License-Identifier: Apache-2.0
"""Review 2 probes (not findings): directory listings and time per read and per hook write. Run with -s."""
import os
import time
from pathlib import Path

import pytest

from g6.harness.workflow import policy, typed_writer as tw
from g6.harness.workflow.record import ProjectRecord, project_id
from tests.workflow.kit import TASK, started


@pytest.fixture
def record(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    repo = tmp_path / "repo"
    repo.mkdir()
    record = ProjectRecord(project_id(repo))
    record.root.mkdir(parents=True, exist_ok=True)
    return record


def counting(monkeypatch):
    calls = {}
    real = os.listdir

    def listdir(path="."):
        calls[Path(path).name] = calls.get(Path(path).name, 0) + 1
        return real(path)

    monkeypatch.setattr(os, "listdir", listdir)
    return calls


@pytest.mark.parametrize("runs", [1, 200])
def test_probe_events_listings(record, monkeypatch, runs):
    for n in range(runs):
        started(record, origin=f"o{n}")
    calls = counting(monkeypatch)
    start = time.perf_counter()
    assert len(record.events()) >= runs
    print(f"\nPROBE events runs={runs} listings={calls} seconds={time.perf_counter() - start:.3f}")


@pytest.mark.parametrize("others", [0, 3000])
def test_probe_hook_write_listings(record, monkeypatch, others):
    run = started(record)
    folder = record.root / policy.SESSIONS
    folder.mkdir(exist_ok=True)
    for n in range(others):
        (folder / (f"{n:064x}" + policy.SESSION_STATE)).write_bytes(b"{}")
    session = "d" * 64
    tw.append_typed(record, TASK, run, "hook_observed", session_id=session, phase="unknown",
                    data=dict(event="prompt", input_schema="valid"))
    calls = counting(monkeypatch)
    start = time.perf_counter()
    result = tw.append_typed(record, TASK, run, "hook_observed", session_id=session, phase="unknown",
                             data=dict(event="prompt", input_schema="valid"))
    print(f"\nPROBE hook others={others} status={result.status} listings={calls} "
          f"seconds={time.perf_counter() - start:.3f}")
