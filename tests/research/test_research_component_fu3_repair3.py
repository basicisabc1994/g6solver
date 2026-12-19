# SPDX-License-Identifier: Apache-2.0
"""Pending dead-run cleanup and correctly attributed secondary diagnostics."""
from __future__ import annotations

import errno
import json
import logging
import os
from pathlib import Path
import shutil
import threading
import time

import pytest


@pytest.fixture
def home(monkeypatch, tmp_path):
    from g6.core import llm, registry
    from g6.mcp import catalogue

    monkeypatch.setattr(llm, "provider_from_env", lambda: llm.NoModel())
    monkeypatch.setattr(registry, "_NOT_COMPONENTS", registry._NOT_COMPONENTS - {"research"})
    monkeypatch.setattr(registry, "_REGISTRY", None)
    shipped = catalogue.shipped
    monkeypatch.setattr(catalogue, "shipped", lambda: {**shipped(), "research": "g6.research"})
    result = tmp_path / "home"
    monkeypatch.setenv("G6_HOME", str(result))
    return result


def invoke(door, op, params):
    if door == "mcp":
        from g6.mcp import invoke_reply
        return invoke_reply("research", op, json.dumps(params))
    import g6
    return g6.invoke("research", op, params)


def plant(home, index=0):
    run = home / "research" / "scratch" / f"4242-{100 + index}-{index:032x}"
    run.mkdir(parents=True)
    (run / "ledger.jsonl").write_text("{}\n", encoding="utf-8")
    return run


def clock(monkeypatch, *, advancing=True):
    elapsed = []
    monkeypatch.setattr(time, "monotonic", lambda: sum(elapsed) if advancing else 0.0)
    monkeypatch.setattr(time, "sleep", elapsed.append)
    return elapsed


@pytest.mark.parametrize("observation,pending", [
    (errno.ENOENT, 0), (errno.ENOTDIR, 0),
    ("present", 1), (errno.EACCES, 1), (errno.EIO, 1),
    ("unclassified", 1), ("unclassified-not-found", 1),
])
def test_failed_removal_lstat_errno_decides_pending(home, monkeypatch, observation, pending):
    """Only explicit absence errnos may turn a failed deletion into success."""
    from g6.cli.doctor import _research_cleanup
    from g6.research import component

    run = plant(home)
    real_lstat = os.lstat
    removing, probes = [], []

    def denied(path):
        removing.append(path)
        raise PermissionError(errno.EACCES, "delete pending")

    def observed(path, *args, **kwargs):
        if Path(path) == run and removing:
            probes.append(path)
            if observation == "unclassified":
                raise OSError("unknown state")
            if observation == "unclassified-not-found":
                raise FileNotFoundError("no errno is not evidence of absence")
            if observation != "present":
                raise OSError(observation, "controlled observation")
        return real_lstat(path, *args, **kwargs)

    monkeypatch.setattr(component, "_scratch_folder", lambda: run.parent)
    monkeypatch.setattr(component, "_process_start", lambda pid: None)
    with monkeypatch.context() as fault:
        elapsed = clock(fault)
        fault.setattr(shutil, "rmtree", denied)
        fault.setattr(os, "lstat", observed)
        result = component._sweep_research_scratch(run.parent)
        assert probes, "failed removal was not rechecked with lstat"
        assert result == (0, pending)
        assert sum(elapsed) <= 1.01
        removing.clear()
        check = _research_cleanup()
    if pending:
        assert check.status == "warn", check
        assert "pending" in check.detail.lower()
        assert "no abandoned" not in check.detail.lower()
        assert "clean" not in check.detail.lower().replace("cleanup", "")
    else:
        assert check.status == "ok", check


def test_pending_delete_is_rechecked_until_peer_removes_it(home, monkeypatch):
    from g6.research import component

    run = plant(home)
    real_lstat = os.lstat
    removing, probes = [], []

    def denied(path):
        removing.append(path)
        raise PermissionError(errno.EACCES, "delete pending")

    def observed(path, *args, **kwargs):
        if Path(path) == run and removing:
            probes.append(path)
            if len(probes) == 1:
                raise PermissionError(errno.EACCES, "still pending")
            raise FileNotFoundError(errno.ENOENT, "peer finished")
        return real_lstat(path, *args, **kwargs)

    monkeypatch.setattr(component, "_process_start", lambda pid: None)
    with monkeypatch.context() as fault:
        elapsed = clock(fault)
        fault.setattr(shutil, "rmtree", denied)
        fault.setattr(os, "lstat", observed)
        assert component._sweep_research_scratch(run.parent) == (0, 0)
        assert len(probes) == 2
        assert 0 < sum(elapsed) <= 1.01


@pytest.mark.parametrize("advancing,count", [(True, 40), (False, 1)])
def test_recheck_has_attempt_and_shared_total_wait_bounds(home, monkeypatch, advancing, count):
    from g6.research import component

    runs = [plant(home, index) for index in range(count)]
    real_lstat = os.lstat
    removing, probes = set(), []

    def denied(path):
        removing.add(path)
        raise PermissionError(errno.EACCES, "persistent pending delete")

    def observed(path, *args, **kwargs):
        if Path(path) in removing:
            probes.append(Path(path))
            raise PermissionError(errno.EACCES, "persistent unreadability")
        return real_lstat(path, *args, **kwargs)

    monkeypatch.setattr(component, "_process_start", lambda pid: None)
    with monkeypatch.context() as fault:
        elapsed = clock(fault, advancing=advancing)
        fault.setattr(shutil, "rmtree", denied)
        fault.setattr(os, "lstat", observed)
        assert component._sweep_research_scratch(runs[0].parent) == (0, count)
        assert count <= len(probes) <= 11 * count
        assert 0.9 <= sum(elapsed) <= 1.01


@pytest.mark.parametrize("door", ["python", "mcp"])
def test_live_owner_never_enters_recheck_wait(home, monkeypatch, door):
    from g6.research import component

    run = plant(home)
    monkeypatch.setattr(component, "_process_start", lambda pid: 100)

    def forbidden(*args, **kwargs):
        pytest.fail("live owner reached deletion or retry wait")

    with monkeypatch.context() as fault:
        fault.setattr(shutil, "rmtree", forbidden)
        fault.setattr(time, "sleep", forbidden)
        reply = invoke(door, "echa_verify_ledger", {"ledger_jsonl": []})
    assert reply["result"]["warning_card"]["code"] == component.INPUT_INVALID
    assert (run / "ledger.jsonl").read_text(encoding="utf-8") == "{}\n"


@pytest.mark.parametrize("door", ["python", "mcp"])
def test_pending_dead_run_does_not_block_research(home, monkeypatch, door):
    from g6.research import component

    run = plant(home)
    real_process_start, real_rmtree = component._process_start, shutil.rmtree
    monkeypatch.setattr(component, "_process_start", lambda pid: None if pid == 4242 else real_process_start(pid))
    text = invoke(door, "echa_example", {})["result"]["ledger_jsonl"]

    def denied(path, *args, **kwargs):
        if Path(path) == run:
            raise PermissionError(errno.EACCES, "persistent pending delete")
        return real_rmtree(path, *args, **kwargs)

    with monkeypatch.context() as fault:
        elapsed = clock(fault)
        fault.setattr(shutil, "rmtree", denied)
        reply = invoke(door, "echa_verify_ledger", {"ledger_jsonl": text})
        assert 0.9 <= sum(elapsed) <= 1.01
    assert reply["ok"]
    assert reply["result"]["completion_state"] == "qualified-draft"
    assert list(run.parent.iterdir()) == [run]


@pytest.mark.parametrize("doctor", [False, True])
def test_real_file_racing_sweepers(home, monkeypatch, doctor):
    """Real rmtree calls race over nested files; no synthetic deletion errors."""
    from g6.cli.doctor import _research_cleanup
    from g6.research import component

    for index in range(40):
        run = plant(home, index)
        for depth in range(3):
            run = run / f"d{depth}"
            run.mkdir()
            for item in range(5):
                (run / f"f{item}.txt").write_text("x" * 100, encoding="utf-8")
    folder = home / "research" / "scratch"
    monkeypatch.setattr(component, "_process_start", lambda pid: None)
    barrier = threading.Barrier(3)
    results, checks, errors = [], [], []

    def sweep(index):
        try:
            barrier.wait(10)
            if doctor and index == 0:
                checks.append(_research_cleanup())
            else:
                results.append(component._sweep_research_scratch(folder))
        except BaseException as exc:
            errors.append(exc)

    threads = [threading.Thread(target=sweep, args=(index,)) for index in range(3)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(20)
    assert not any(thread.is_alive() for thread in threads)
    assert not errors, errors
    assert not list(folder.iterdir())
    assert all(pending == 0 for _, pending in results), results
    assert all(check.status != "fail" for check in checks), checks


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("primary", ["refusal", "stop", "none"])
def test_cleanup_has_one_note_and_log_of_its_own_type(home, monkeypatch, caplog, door, primary):
    from g6.research import component

    text = invoke(door, "echa_example", {})["result"]["ledger_jsonl"]
    original = (component._Refused(component.LEDGER_BROKEN, "primary refusal") if primary == "refusal"
                else KeyboardInterrupt("primary stop") if primary == "stop" else None)
    caught = []

    def body(value):
        if original is not None:
            raise original

    def denied(path):
        raise PermissionError(errno.EACCES, "cleanup denied")

    # Inspect the exception at the API's refusal boundary as well as propagated stops.
    real_note = component._note_cleanup

    def noted(exception, failure):
        caught.append(exception)
        real_note(exception, failure)

    monkeypatch.setattr(component, "_validate_echa_records", body)
    with monkeypatch.context() as fault:
        fault.setattr(shutil, "rmtree", denied)
        fault.setattr(component, "_note_cleanup", noted)
        caplog.set_level(logging.WARNING, logger=component.__name__)
        if primary == "stop":
            with pytest.raises(KeyboardInterrupt) as raised:
                invoke(door, "echa_verify_ledger", {"ledger_jsonl": text})
            assert raised.value is original
        else:
            reply = invoke(door, "echa_verify_ledger", {"ledger_jsonl": text})
            assert not reply["ok"]
            assert reply["result"]["warning_card"]["cleanup_warning"]["code"] == component.CLEANUP_FAILED
    records = [record.getMessage() for record in caplog.records
               if getattr(record, "code", None) == component.CLEANUP_FAILED]
    target = original if original is not None else caught[-1]
    notes = [note for note in target.__notes__ if component.CLEANUP_FAILED in note]
    assert len(records) == len(notes) == 1
    assert all("PermissionError" in text for text in records + notes)


def test_cleanup_stop_outranking_primary_names_itself(home, monkeypatch, caplog):
    from g6.research import component

    original = ValueError("primary error")
    stop = KeyboardInterrupt("cleanup stop")

    def interrupted(path):
        raise stop

    with monkeypatch.context() as fault:
        fault.setattr(shutil, "rmtree", interrupted)
        caplog.set_level(logging.WARNING, logger=component.__name__)
        with pytest.raises(KeyboardInterrupt) as caught:
            with component._ledger_file("{}\n"):
                raise original
        assert caught.value is stop
    notes = [note for note in stop.__notes__ if component.CLEANUP_FAILED in note]
    records = [record.getMessage() for record in caplog.records
               if getattr(record, "code", None) == component.CLEANUP_FAILED]
    assert len(notes) == len(records) == 1
    assert all("KeyboardInterrupt" in text for text in records + notes)
