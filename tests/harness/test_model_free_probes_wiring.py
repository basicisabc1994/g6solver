"""The default and every explicit off control use the same probe switch."""
from types import SimpleNamespace

import pytest

from g6.harness import model_free_probes as probes


@pytest.mark.parametrize("setting,review,templates,want", [
    (None, None, True, True), ("off", None, True, False), ("on", "off", True, False),
    (None, None, False, False), ("ON", None, True, True),
])
def test_default_and_off_controls(monkeypatch, setting, review, templates, want):
    for key, value in (("G6_W1_MODEL_FREE_PROBES", setting), ("G6_W1_REVIEW", review)):
        monkeypatch.delenv(key, raising=False)
        if value is not None:
            monkeypatch.setenv(key, value)
    assert probes.enabled({"templates": templates}) is want


@pytest.mark.parametrize("failure", ["timeout", "error"])
def test_preparation_failure_still_publishes_person_report(monkeypatch, failure):
    published = []
    monkeypatch.setattr(probes, "_clock", lambda: 0.0)
    monkeypatch.setattr(probes.vt, "prepare", lambda *a, **kw: (
        None if failure == "timeout" else (_ for _ in ()).throw(RuntimeError("prepare failed"))))
    monkeypatch.setattr(probes, "_person_report", lambda folder, artifact, result, guard:
                        published.append((folder, artifact, result)))
    derived = probes.Derived(instances=[SimpleNamespace(id="probe", template="example.v1")])
    result = probes.run("repo", SimpleNamespace(), derived, config={}, deadline=300,
                        artifact="a" * 64, before={}, session_folder="session")
    assert published == [("session", "a" * 64, result)]
    assert result.not_reached


def test_person_report_quotes_git_names_without_changing_readings():
    import json

    from g6.core.git_name import GitName
    from g6.harness import patch_report

    path = GitName(b"words/line\nbreak.py")
    reading = {"quotes": [{"path": path}]}
    report = patch_report.probe_report({"completion": {"probe_notes": probes.ProbeNotes([reading], [])}})
    assert json.dumps(probes.repo_tests.shown_name(path)) in report
    assert reading["quotes"][0]["path"] is path


@pytest.mark.parametrize("failure", ["expired", "stopped"])
def test_person_report_does_not_start_after_allowance_or_stop(monkeypatch, failure):
    clock = [0.0]
    monkeypatch.setattr(probes, "_clock", lambda: clock[0])
    def prepare(*args, **kwargs):
        if failure == "stopped":
            raise probes.component_process.ExecutionInterrupted("operator stop", stopped=True)
        clock[0] = probes.CAP_S
        return None
    monkeypatch.setattr(probes.vt, "prepare", prepare)
    monkeypatch.setattr(probes, "_person_report", lambda *a: pytest.fail("report started after stop/expiry"))
    def run():
        derived = probes.Derived(instances=[SimpleNamespace(id="probe", template="example.v1")])
        return probes.run("repo", SimpleNamespace(), derived, config={}, deadline=300,
                          artifact="a" * 64, before={}, session_folder="session")
    if failure == "stopped":
        with pytest.raises(probes.component_process.ExecutionInterrupted):
            run()
    else:
        assert run().not_reached
