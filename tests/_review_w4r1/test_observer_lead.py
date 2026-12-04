"""Self-contained candidate regressions; runner substitutions perform no executable test run."""
import hashlib
import sys
import threading
from contextlib import nullcontext
from types import SimpleNamespace

from g6.harness import patch_review, self_view, session_frame
from g6.workforce import repo_tests


NODE = "test_case.py::test_case"
SOURCE = "def test_case():\n    assert True\n"
# LEAD NOTE 2026-12-04 (0.4.0 wave 4, ruling R1-4): a check event carries the digest of the bytes the runner
# executed, read from the run itself (the real runner, repo_tests._run, now attaches check_digests to every raw
# result) or its receipt, and nothing is recorded when that digest is missing or differs from the captured one.
# The synthetic runs below therefore carry the runner's digest of SOURCE, and observers capture that digest;
# the bytes-changed case now expects no event (record nothing rather than something false).
SOURCE_SHA = hashlib.sha256(SOURCE.encode()).hexdigest()


def raw_result(*, failed=False):
    """The released runner reports completed=False for pytest exit 1, even after teardown."""
    return {"verdict": "failed" if failed else "passed", "said": "", "rootdir": "",
            "passed": 0 if failed else 1, "failed": 1 if failed else 0, "not_passed": 0,
            "total": 1, "deselected": 0, "test_outcomes": {NODE: {
                "setup": "passed", "call": "failed" if failed else "passed", "teardown": "passed"}},
            "collected_ids": [NODE], "omitted_ids": [], "changed": [], "output": "", "seconds": 0.25,
            "python": sys.executable, "interpreter_source": "g6", "command": "pytest",
            "isolation": {"backend": "synthetic-unit-fixture", "why": ""},
            "failed_ids": [NODE] if failed else [], "setup_errors": {}, "degraded": False,
            "receipt": "", "failure_messages": {NODE: "AssertionError"} if failed else {},
            "collection_stopped": None, "completed": not failed,
            "check_digests": {"test_case.py": SOURCE_SHA}}


def frame():
    events = []

    def write(kind, data):
        # Only the storage boundary is substituted. The real observer and reducer are used.
        events.append(SimpleNamespace(kind=kind, project="a" * 64,
            event_id=hashlib.sha256(str(len(events)).encode()).hexdigest(),
            data={**data, "w_version": 1, "session_id": "b" * 64, "seq": len(events)}))

    return SimpleNamespace(_entry_lock=threading.Lock(), _check_run_index=0,
                           boundary=SimpleNamespace(write=write), events=events)


def setup_frame(monkeypatch):
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    held = frame()
    monkeypatch.setattr(session_frame, "current", lambda: held)
    return held


def test_failed_pytest_run_is_in_the_executed_checks_count(tmp_path, monkeypatch):
    held = setup_frame(monkeypatch)
    raw = raw_result(failed=True)
    assert repo_tests.read_report(raw).verdict == "failed"
    session_frame.check_observer(tmp_path, [NODE], side="patch", check_sha256=SOURCE_SHA)(raw)
    assert len(held.events) == 1 and held.events[0].data["verdict"] == "failed"
    view = self_view.self_view(held.events, clock=lambda: 0.0)
    assert view.checks.executed == 1, "a fully executed failing pytest run disappeared from the summary"


def test_control_passing_pytest_run_is_in_the_executed_checks_count(tmp_path, monkeypatch):
    held = setup_frame(monkeypatch)
    session_frame.check_observer(tmp_path, [NODE], side="patch", check_sha256=SOURCE_SHA)(raw_result())
    assert self_view.self_view(held.events, clock=lambda: 0.0).checks.executed == 1


def test_observer_cannot_write_a_run_to_a_later_session(tmp_path, monkeypatch):
    original = setup_frame(monkeypatch)
    notify = session_frame.check_observer(tmp_path, [NODE], side="patch", check_sha256=SOURCE_SHA)
    later = frame()
    with session_frame.use(later):
        # Use the actual ContextVar for the frame switch, without changing the observer itself.
        monkeypatch.setattr(session_frame, "current", lambda: session_frame._CURRENT.get())
        notify(raw_result())
    assert later.events == [], "a run captured in the original session was written to a different session"
    assert len(original.events) in (0, 1)  # Losing optional telemetry is allowed; misattribution is not.


def test_control_observer_writes_to_the_original_session(tmp_path, monkeypatch):
    original = setup_frame(monkeypatch)
    session_frame.check_observer(tmp_path, [NODE], side="patch", check_sha256=SOURCE_SHA)(raw_result())
    assert len(original.events) == 1


def digest_case(tmp_path, monkeypatch, *, change_before_run):
    held = setup_frame(monkeypatch)
    path = tmp_path / "test_case.py"
    path.write_bytes(SOURCE.encode())
    actual_source = SOURCE + "# edited before runner snapshot\n" if change_before_run else SOURCE
    receipt = {"check_digests": {"test_case.py": hashlib.sha256(actual_source.encode()).hexdigest()}}
    raw = {**raw_result(), "receipt": "d" * 64, "source_before": "e" * 64,
           "check_digests": receipt["check_digests"]}

    def run(root, ids, **kwargs):
        path.write_bytes(actual_source.encode())
        return raw

    monkeypatch.setattr(repo_tests, "run", run)
    monkeypatch.setattr(patch_review.repo_tests, "run", run)
    # Receipt bytes represent the runner snapshot after the interleaved edit. No model text is involved.
    assert patch_review._execute(tmp_path, [NODE], timeout_s=30) is raw
    return held.events, receipt["check_digests"]["test_case.py"]


def test_observer_digest_matches_the_check_the_runner_executed(tmp_path, monkeypatch):
    events, executed = digest_case(tmp_path, monkeypatch, change_before_run=True)
    assert executed != SOURCE_SHA
    assert events == [], "observer recorded a run whose executed bytes differ from the captured check"


def test_control_unchanged_check_digest_matches_the_runner(tmp_path, monkeypatch):
    events, executed = digest_case(tmp_path, monkeypatch, change_before_run=False)
    assert len(events) == 1 and events[0].data["check_sha256"] == executed == SOURCE_SHA


def test_run_before_observes_both_executed_sides_before_comparison(tmp_path, monkeypatch):
    raw = raw_result()
    calls, observed = [], []
    monkeypatch.setattr(repo_tests, "repository_copy", lambda *a, **kw: nullcontext(tmp_path))
    monkeypatch.setattr(repo_tests, "_base_revision", lambda *a, **kw: nullcontext())
    monkeypatch.setattr(repo_tests, "interpreter", lambda *a: sys.executable)

    def run(root, ids, **kw):
        calls.append((root, list(ids)))
        return raw.copy()

    def observer(root, ids, *, side):
        return lambda result: observed.append((side, result))

    monkeypatch.setattr(repo_tests, "_run", run)
    change = SimpleNamespace(repo=tmp_path, before={"test_case.py": SOURCE}, renamed={},
                             base_commit="a" * 40, sources=None)
    repo_tests.run_before(change, timeout_s=30, observer=observer)
    assert len(calls) == len(observed) == 2
    assert [side for side, _ in observed] == ["base", "patch"]
