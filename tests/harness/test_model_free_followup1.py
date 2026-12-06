# SPDX-License-Identifier: Apache-2.0
"""Follow-up 1: report commits and actual custody starts obey the absolute end."""
import hashlib
from contextlib import contextmanager
from pathlib import Path

import pytest

from g6.core import cloud_consent, component_process, storage
from g6.harness import model_free_probes as mf, patch_report
from g6.harness import verification_search as vs, verification_templates as vt
from tests.harness.test_model_free_repair2 import memory_probe
from tests.harness.test_model_free_repair3 import clock as clock, run


@pytest.fixture
def report_files(monkeypatch):
    home = Path.cwd() / ".build" / "home"
    folder = home / "completion_loop" / ("1" * 32)
    monkeypatch.setattr(storage, "state_path", lambda: home)
    monkeypatch.setattr(storage, "contained", lambda home, path, **kwargs: path)
    monkeypatch.setattr(Path, "mkdir", lambda *args, **kwargs: None)
    monkeypatch.setattr(vt, "prepare", lambda *args, **kwargs: vt.Prepared())
    monkeypatch.setattr(patch_report, "probe_report", lambda *args: "new complete readings")
    files = {}

    def read(path):
        if path.name not in files:
            raise FileNotFoundError(path.name)
        return files[path.name]

    monkeypatch.setattr(Path, "read_bytes", read)
    monkeypatch.setattr(Path, "write_bytes", lambda path, body: files.update({path.name: body}) or len(body))
    monkeypatch.setattr(Path, "unlink", lambda path, **kwargs: files.pop(path.name, None))
    monkeypatch.setattr(mf.os, "replace", lambda source, target: files.update({target.name: files.pop(source.name)}))
    return folder, files


@pytest.mark.parametrize("earlier", [False, True])
@pytest.mark.parametrize("interruption", ["none", "time", "stop", "io"])
def test_report_commit_preserves_a_complete_pair(monkeypatch, clock, report_files, earlier, interruption):
    folder, files = report_files
    old = b"earlier complete report"
    if earlier:
        files.update({"report.md": old, "report.sha256": hashlib.sha256(old).hexdigest().encode()})
    stopped, replacements = [False], []
    transport = mf.os.replace

    def replace(source, target):
        replacements.append(target.name)
        if target.name == "report.sha256" and interruption == "io":
            # Recovery is part of the started commit, even after expiry or stop.
            clock[0], stopped[0] = 1061, True
            raise OSError("recorded receipt failure")
        transport(source, target)
        if target.name == "report.md":
            if interruption == "time":
                clock[0] = 1061
            elif interruption == "stop":
                stopped[0] = True

    monkeypatch.setattr(mf.os, "replace", replace)
    with component_process.window(300, stop_requested=lambda: stopped[0]):
        if interruption in ("stop", "io"):
            with pytest.raises(component_process.ExecutionInterrupted, match="operator requested stop"):
                run(mf.Derived(), folder=folder)
        else:
            result = run(mf.Derived(), folder=folder)
            assert not any(n["check"] == "person probe report" for n in result.not_reached)
    if interruption == "io" and not earlier:
        assert "report.md" not in files
    else:
        expected = old if interruption == "io" else b"new complete readings"
        assert cloud_consent.read_retained(Path("report.md"), files["report.sha256"].decode()) == expected
    assert replacements[:2] == ["report.md", "report.sha256"]
    assert len(replacements) == (3 if earlier and interruption == "io" else 2)


@pytest.mark.parametrize("after_write", [1, 2])
@pytest.mark.parametrize("interruption", ["none", "time", "stop"])
def test_report_checks_each_spare_and_commit(monkeypatch, clock, report_files, after_write, interruption):
    folder, files = report_files
    old = b"earlier complete report"
    files.update({"report.md": old, "report.sha256": hashlib.sha256(old).hexdigest().encode()})
    stopped, writes, replacements = [False], [], []
    transport = Path.write_bytes

    def write(path, body):
        writes.append(path.name)
        value = transport(path, body)
        if len(writes) == after_write:
            if interruption == "time":
                clock[0] = 1061
            elif interruption == "stop":
                stopped[0] = True
        return value

    monkeypatch.setattr(Path, "write_bytes", write)
    monkeypatch.setattr(mf.os, "replace", lambda source, target: replacements.append(target.name)
                        or files.update({target.name: files.pop(source.name)}))
    with component_process.window(300, stop_requested=lambda: stopped[0]):
        if interruption == "stop":
            with pytest.raises(component_process.ExecutionInterrupted, match="operator requested stop"):
                run(mf.Derived(), folder=folder)
        else:
            result = run(mf.Derived(), folder=folder)
            unpublished = [n for n in result.not_reached if n["check"] == "person probe report"]
            # PROPOSED LEAD NOTE 2026-12-06: 8cc3384f keeps the time note beside the not-persisted count ("a
            # not-persisted note must not hide expiry inside report creation").
            assert unpublished == ([dict(check="person probe report", reason="not persisted", count=1),
                                    dict(check="person probe report", reason="time")]
                                   if interruption == "time" else [])
    assert len(writes) == (2 if interruption == "none" else after_write)
    assert len(replacements) == (2 if interruption == "none" else 0)
    expected = b"new complete readings" if interruption == "none" else old
    assert cloud_consent.read_retained(Path("report.md"), files["report.sha256"].decode()) == expected


@pytest.mark.parametrize("earlier", [False, True])
def test_failed_receipt_reports_only_an_unpublished_count(monkeypatch, clock, report_files, earlier):
    folder, files = report_files
    old = b"earlier complete report"
    if earlier:
        files.update({"report.md": old, "report.sha256": hashlib.sha256(old).hexdigest().encode()})
    transport = mf.os.replace

    def replace(source, target):
        if target.name == "report.sha256":
            raise OSError("recorded receipt failure")
        transport(source, target)

    monkeypatch.setattr(mf.os, "replace", replace)
    result = run(mf.Derived(), folder=folder)
    assert result.not_reached == [dict(check="person probe report", reason="not persisted", count=1)]
    if earlier:
        assert cloud_consent.read_retained(Path("report.md"), files["report.sha256"].decode()) == old
    else:
        assert "report.md" not in files


def retained_probe(monkeypatch):
    tree, change, derived = memory_probe(monkeypatch)
    one = derived.instances[0]
    check = vt.prepare(tree.root, change, [one], deadline=1002, bounded=True).checks[0]
    old = dict(check_sha256="d" * 64, base_commit=change.base_commit, instance=one.model_dump(),
               base={"result": "passed", "observations": [{"input": {"args": [11], "kwargs": {}},
                                                            "output": 22}]}, metadata={})
    monkeypatch.setattr(mf.probe_custody, "load", lambda *args: check.source.encode())
    return tree, change, derived, old


@pytest.mark.parametrize("retained", [False, True], ids=["new", "retained"])
@pytest.mark.parametrize("interruption", ["none", "time", "stop"])
def test_custody_guard_follows_metadata_preparation(monkeypatch, clock, retained, interruption):
    tree, change, derived, old = retained_probe(monkeypatch)
    digest, saving = vt.instance_digest, mf._save
    preparing, stopped, starts = [False], [False], []

    def save(*args):
        preparing[0] = True
        return saving(*args)

    def metadata(instance):
        value = digest(instance)
        if preparing[0]:
            if interruption == "time":
                clock[0] = 1061
            elif interruption == "stop":
                stopped[0] = True
        return value

    monkeypatch.setattr(mf, "_save", save)
    monkeypatch.setattr(vt, "instance_digest", metadata)
    monkeypatch.setattr(mf.probe_custody, "save", lambda *args: starts.append((clock[0], stopped[0]))
                        or mf.probe_custody.Saved("d" * 64, "f" * 64, 1, 1, "saved", "none"))
    with component_process.window(300, stop_requested=lambda: stopped[0]):
        if interruption == "stop":
            with pytest.raises(component_process.ExecutionInterrupted, match="operator requested stop"):
                run(mf.Derived() if retained else derived, change, retained=[old] if retained else [])
        else:
            result = run(mf.Derived() if retained else derived, change, retained=[old] if retained else [])
            assert any(n["reason"] == "time" for n in result.not_reached) is (interruption == "time")
    assert starts == ([(1000.0, False)] if interruption == "none" else [])


@pytest.mark.parametrize("interruption", ["none", "time", "stop"])
def test_retained_load_checks_after_attempt_reservation(monkeypatch, clock, interruption):
    tree, change, derived, old = retained_probe(monkeypatch)
    stopped, loads = [False], []
    load = mf.probe_custody.load

    def reserve():
        if interruption == "time":
            clock[0] = 1061
        elif interruption == "stop":
            stopped[0] = True
        return True

    monkeypatch.setattr(mf.probe_custody, "load", lambda *args: loads.append(clock[0]) or load(*args))
    monkeypatch.setattr(mf.probe_custody, "save", lambda *args:
                        mf.probe_custody.Saved("d" * 64, "f" * 64, 1, 1, "saved", "none"))
    with component_process.window(300, stop_requested=lambda: stopped[0]):
        if interruption == "stop":
            with pytest.raises(component_process.ExecutionInterrupted, match="operator requested stop"):
                mf.run(tree.root, change, mf.Derived(), config={}, deadline=1300, artifact="e" * 64,
                       before={}, started=1000, retained=[old], attempts=reserve)
        else:
            result = mf.run(tree.root, change, mf.Derived(), config={}, deadline=1300, artifact="e" * 64,
                            before={}, started=1000, retained=[old], attempts=reserve)
            assert any(n["reason"] == "time" for n in result.not_reached) is (interruption == "time")
    assert loads == ([1000.0] if interruption == "none" else [])


@pytest.mark.parametrize("delayed", [False, True])
def test_report_uses_absolute_end_when_relative_entry_drifts(monkeypatch, clock, report_files, delayed):
    folder, files = report_files
    original_window = component_process.window
    writes = []
    transport = Path.write_bytes

    @contextmanager
    def window(seconds, *args, **kwargs):
        if delayed and (seconds == 60 or (clock[0] == 1059.5 and seconds == 0.5)):
            clock[0] += 1
        with original_window(seconds, *args, **kwargs) as current:
            yield current

    def search(*args, **kwargs):
        clock[0] = 1059.5
        return vs.Search()

    monkeypatch.setattr(component_process, "window", window)
    monkeypatch.setattr(vs, "search", search)
    monkeypatch.setattr(Path, "write_bytes", lambda path, body: writes.append(clock[0]) or transport(path, body))
    with original_window(300):
        result = run(mf.Derived(), folder=folder)
    assert writes == ([] if delayed else [1059.5, 1059.5])
    assert any(n["reason"] == "time" for n in result.not_reached) is delayed
    assert ("report.md" in files) is (not delayed)


def test_module_pins_the_work_start_limit_sentence():
    sentence = ("G6 bounds when work starts; a single filesystem operation, or the two replacements that publish "
                "one report, may finish after the window ends.")
    assert sentence in mf.__doc__
