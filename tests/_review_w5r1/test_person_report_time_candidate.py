"""W5-1 candidate: expiry inside the real report loses the required time reason."""
from types import SimpleNamespace

from g6.core import storage
from g6.harness import model_free_probes as p


def run(monkeypatch, tmp_path, *, expire_in_report):
    clock = [0.0]
    monkeypatch.setattr(p, "_clock", lambda: clock[0])
    monkeypatch.setattr(storage, "state_path", lambda: tmp_path)
    def prepare(*args, **kwargs):
        if not expire_in_report:
            clock[0] = p.CAP_S
        return None
    monkeypatch.setattr(p.vt, "prepare", prepare)
    def expire(*args, **kwargs):
        clock[0] = p.CAP_S
    monkeypatch.setattr(p.probe_custody, "_mkdir_guarded", expire)
    derived = p.Derived(instances=[SimpleNamespace(id="probe", template="example.v1")])
    session = tmp_path / "completion_loop" / ("b" * 32)
    session.mkdir(parents=True)
    return p.run("synthetic", SimpleNamespace(), derived, config={}, deadline=300,
                 artifact="a" * 64, before={}, session_folder=session)


def test_expiry_inside_person_report_is_recorded_as_time(monkeypatch, tmp_path):
    result = run(monkeypatch, tmp_path, expire_in_report=True)
    assert {"check": "person probe report", "reason": "time"} in result.not_reached


def test_control_expiry_before_person_report_is_recorded_as_time(monkeypatch, tmp_path):
    result = run(monkeypatch, tmp_path, expire_in_report=False)
    assert {"check": "person probe report", "reason": "time"} in result.not_reached
