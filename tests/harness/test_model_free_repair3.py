# SPDX-License-Identifier: Apache-2.0
"""Repair 3: operation starts respect the local window and enclosing controls."""
import hashlib
from pathlib import Path

import pytest

from g6.core import component_process, storage
from g6.harness import model_free_probes as mf
from g6.harness import verification_search as vs, verification_templates as vt
from tests.harness.test_model_free_repair2 import memory_probe


@pytest.fixture
def clock(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(component_process.time, "monotonic", lambda: now[0])
    for module in (mf, vs, vt):
        monkeypatch.setattr(module, "_clock", lambda: now[0])
    return now


def run(derived, change=None, folder=None, retained=()):
    return mf.run(Path.cwd(), change or object(), derived, config={}, deadline=1300,
                  artifact="e" * 64, before={}, started=1000, session_folder=folder, retained=retained)


@pytest.mark.parametrize("expired", [False, True])
def test_each_custody_save_checks_remaining_allowance(monkeypatch, clock, expired):
    tree, change, derived = memory_probe(monkeypatch)
    first = derived.instances[0]
    derived = mf.Derived(instances=[first, first.model_copy(update={"id": "g6-mf-second"})])
    search = vs.search

    def searched(*args, **kwargs):
        result = search(*args, **kwargs)
        clock[0] = 1059.75
        return result

    monkeypatch.setattr(vs, "search", searched)
    starts = []

    def save(*args):
        starts.append(clock[0])
        clock[0] += 0.5 if expired else 0.01
        return mf.probe_custody.Saved("d" * 64, "f" * 64, 1, 1, "error", "io")

    monkeypatch.setattr(mf.probe_custody, "save", save)
    result = run(derived, change)
    assert len(starts) == (1 if expired else 2)
    assert all(start < 1060 for start in starts)
    assert any(note["reason"] == "time" for note in result.not_reached) is expired


@pytest.mark.parametrize("exit_kind", ["no-session", "session", "early", "fast"])
@pytest.mark.parametrize("stop", [False, True])
def test_every_exit_checks_enclosing_control(monkeypatch, clock, exit_kind, stop):
    stopped = [False]
    monkeypatch.setattr(vt, "prepare", lambda *args, **kwargs: vt.Prepared())

    def search(*args, **kwargs):
        stopped[0] = stop
        if exit_kind == "early":
            clock[0] = 1061
        return vs.Search()

    monkeypatch.setattr(vs, "search", search)
    folder = Path.cwd() if exit_kind == "session" else None
    monkeypatch.setattr(mf, "_person_report", lambda *args: None)
    with component_process.window(300, stop_requested=lambda: stopped[0]):
        if exit_kind == "fast":
            stopped[0] = stop
        if stop:
            with pytest.raises(component_process.ExecutionInterrupted, match="operator requested stop"):
                mf.run(Path.cwd(), object(), mf.Derived(), config={"mode": exit_kind},
                       deadline=1300, artifact="e" * 64, before={}, started=1000, session_folder=folder)
        else:
            result = mf.run(Path.cwd(), object(), mf.Derived(), config={"mode": exit_kind},
                            deadline=1300, artifact="e" * 64, before={}, started=1000, session_folder=folder)
            assert not result.search.reasons


@pytest.mark.parametrize("stop", [False, True])
def test_stop_arriving_during_custody_propagates(monkeypatch, clock, stop):
    tree, change, derived = memory_probe(monkeypatch)
    stopped = [False]

    def save(*args):
        stopped[0] = stop
        return mf.probe_custody.Saved("d" * 64, "f" * 64, 1, 1, "error", "io")

    monkeypatch.setattr(mf.probe_custody, "save", save)
    with component_process.window(300, stop_requested=lambda: stopped[0]):
        if stop:
            with pytest.raises(component_process.ExecutionInterrupted, match="operator requested stop"):
                run(derived, change)
        else:
            assert run(derived, change).search.notes


@pytest.mark.parametrize("expired", [False, True])
def test_retained_custody_does_not_start_after_runner_exhaustion(monkeypatch, clock, expired):
    tree, change, derived = memory_probe(monkeypatch)
    one = derived.instances[0]
    prepared = vt.prepare(tree.root, change, [one], deadline=1002, bounded=True)
    check = prepared.checks[0]
    old = dict(check_sha256="d" * 64, base_commit=change.base_commit, instance=one.model_dump(),
               base={"result": "passed", "observations": [{"input": {"args": [11], "kwargs": {}},
                                                            "output": 22}]}, metadata={})
    monkeypatch.setattr(mf.probe_custody, "load", lambda *args: check.source.encode())
    transport = vs._run_check

    def execute(*args, **kwargs):
        result = transport(*args, **kwargs)
        clock[0] = 1061 if expired else 1001
        return result

    monkeypatch.setattr(vs, "_run_check", execute)
    saves = []
    monkeypatch.setattr(mf, "_save", lambda *args: saves.append(clock[0]))
    result = run(mf.Derived(), change, retained=[old])
    assert bool(saves) is (not expired)
    assert any(note["reason"] == "time" for note in result.not_reached) is expired


@pytest.fixture
def report_transport(monkeypatch, clock):
    home = Path.cwd() / ".build" / "home"
    folder = home / "completion_loop" / ("1" * 32)
    monkeypatch.setattr(storage, "state_path", lambda: home)
    monkeypatch.setattr(storage, "contained", lambda home, path, **kwargs: path)
    monkeypatch.setattr(Path, "mkdir", lambda *args, **kwargs: None)
    monkeypatch.setattr(vt, "prepare", lambda *args, **kwargs: vt.Prepared())
    return folder


@pytest.mark.parametrize("expire_after", [0, 1, 2, 3, 4])
def test_real_report_checks_each_publication_operation(monkeypatch, clock, report_transport, expire_after):
    old = b"earlier complete report"
    files = {"report.md": old, "report.sha256": hashlib.sha256(old).hexdigest().encode()}
    starts = []

    def operation(name):
        starts.append((name, clock[0]))
        if len(starts) == expire_after:
            clock[0] = 1061

    def write(path, body):
        operation(path.name)
        files[path.name] = body
        return len(body)

    def replace(source, target):
        operation(target.name)
        files[target.name] = files.pop(source.name)

    monkeypatch.setattr(Path, "write_bytes", write)
    monkeypatch.setattr(mf.os, "replace", replace)
    result = run(mf.Derived(), folder=report_transport)
    # W1R4-1: the two replacements form one commit; expiry inside it takes effect afterwards.
    assert len(starts) == (expire_after if expire_after in (1, 2) else 4)
    assert all(at < 1060 for _, at in starts[:3])
    assert starts[-1][1] < 1060 or expire_after == 3
    if expire_after in (1, 2):
        assert files["report.md"] == old
        assert files["report.sha256"] == hashlib.sha256(old).hexdigest().encode()
    else:
        assert files["report.sha256"] == hashlib.sha256(files["report.md"]).hexdigest().encode()
        assert b"G6 observed, not counted" in files["report.md"]
        assert not any(note["check"] == "person probe report" for note in result.not_reached)
    if expire_after in (1, 2):
        unpublished = [note for note in result.not_reached if note["check"] == "person probe report"]
        assert unpublished and unpublished[0].get("count") == 1
        assert str(report_transport) not in str(unpublished)


def test_outer_window_bounds_preparation_under_longer_review(monkeypatch, clock):
    def prepare(*args, **kwargs):
        assert component_process.checkpoint() <= 2
        clock[0] = 1061
        return vt.Prepared()

    monkeypatch.setattr(vt, "prepare", prepare)
    with component_process.window(300):
        result = run(mf.Derived())
    assert any(note["reason"] == "time" for note in result.not_reached)
    assert not result.search.reasons


@pytest.mark.parametrize("literal", ["repository prose is literal data", {"message": "held input"}])
def test_leads_preserves_real_input_literal(literal):
    result = mf.Result()
    result.search.notes.append(dict(binding="m.f", provenance=["test_literal"],
        differences=[dict(input=literal, base="22", patch="33")]))
    lead, = mf.leads(result)
    assert lead["input"] == literal
    assert lead["base"] == "22" and lead["patch"] == "33"
