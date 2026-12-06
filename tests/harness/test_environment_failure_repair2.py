"""Repair-2 lane: real exception observations with recorded offline review runs."""
from types import SimpleNamespace
from contextlib import contextmanager
from pathlib import Path
import subprocess

import pytest

from g6.harness import environment_failure, patch_review
from g6.workforce import repo_tests
from tests.harness.test_environment_failure import blocked, phase_failure, runtime_producer
from tests.harness.test_patch_review import result
from tests.harness.test_w1_preserve import FILE, NODE, recorded as recorded, review


def stated(recorded):
    return review(recorded, [{"id": "R1", "text": "Keep addition", "checks": [NODE]}])


@pytest.mark.parametrize("when", ["setup", "call", "teardown"])
def test_empty_invocation_observation_keeps_reworded_data_defect(recorded, when):
    ran = phase_failure(when, FileNotFoundError("git fixture data is missing"))
    ran["environment_checks"] = []
    recorded[1]["patch"] = ran
    recorded[1]["selected"] = []
    assert stated(recorded)["outcome"] == patch_review.DEFECT


@pytest.mark.parametrize("exception_first", [True, False])
@pytest.mark.parametrize("other,expected", [
    ("git", patch_review.INSUFFICIENT),
    ("data", patch_review.DEFECT),
    ("assertion", patch_review.DEFECT),
    ("reworded_assertion", patch_review.DEFECT),
])
def test_each_failed_phase_needs_its_own_environment_observation(
        recorded, monkeypatch, exception_first, other, expected):
    producer = runtime_producer()

    # EF3 S2: positive attribution requires a real OS launch. A replacement
    # _execute_child raising a chosen error is now covered by the negative lane.
    monkeypatch.setenv("PATH", "")

    def emit(when, operation=None):
        failure = None
        if operation is not None:
            with pytest.raises(Exception) as failure:
                operation()
        report = SimpleNamespace(nodeid=NODE, when=when,
                                 outcome="failed" if failure else "passed", failed=failure is not None,
                                 longrepr=failure.getrepr() if failure else None)

        def observe():
            if failure:
                producer.pytest_exception_interact(None, SimpleNamespace(excinfo=failure), report)

        if exception_first:
            observe()
        producer.pytest_runtest_logreport(report)
        if not exception_first:
            observe()

    def invoke():
        subprocess.run(["git", "--version"], env={"PATH": ""}, check=True)

    def data():
        raise FileNotFoundError("git fixture data is missing")

    def assertion():
        assert False, "independent teardown defect"

    def reworded_assertion():
        class FixtureFault(AssertionError):
            pass
        raise FixtureFault("git fixture failure\nFileNotFoundError: git fixture is missing")

    emit("setup")
    emit("call", invoke)
    emit("teardown", {"git": invoke, "data": data, "assertion": assertion,
                      "reworded_assertion": reworded_assertion}[other])
    ran = result(failed=[NODE], messages=producer.messages)
    ran.update(test_outcomes=producer.test_outcomes,
               environment_observations=producer.environment_observations,
               environment_checks=list(producer.git_errors),
               environment_control={"phase": "git_control", "result": "missing"})
    recorded[1]["patch"] = ran
    recorded[1]["selected"] = []
    assert stated(recorded)["outcome"] == expected


@pytest.mark.parametrize("marker", ["G6 observed git failure: missing", "AssertionError"])
@pytest.mark.parametrize("observed", [False, True])
def test_repository_marker_text_cannot_supply_phase_observations(recorded, marker, observed):
    ran = phase_failure("call", FileNotFoundError("git unavailable\n" + marker))
    ran["test_outcomes"][NODE]["teardown"] = "failed"
    ran["failure_messages"][NODE] = "FileNotFoundError: git unavailable\nG6 observed git failure: missing\n" + marker
    ran["environment_checks"] = [NODE]  # One owned launch cannot cover another phase.
    if observed:
        ran["environment_observations"] = {NODE: {
            "call": {"assertion": False, "git_result": "missing"},
            "teardown": {"assertion": False, "git_result": ""},
        }}
    recorded[1]["patch"] = ran
    recorded[1]["selected"] = []
    assert stated(recorded)["outcome"] == patch_review.DEFECT


@pytest.mark.parametrize("marker", ["G6 observed git failure: missing", "AssertionError"])
def test_repository_marker_without_an_owned_launch_stays_defect(recorded, marker):
    ran = phase_failure("call", FileNotFoundError("git unavailable\n" + marker))
    ran.update(environment_checks=[], environment_observations={})
    recorded[1]["patch"] = ran
    recorded[1]["selected"] = []
    assert stated(recorded)["outcome"] == patch_review.DEFECT


@pytest.mark.parametrize("exception_first", [True, False])
def test_first_failure_message_remains_bounded_and_unchanged(exception_first):
    producer = runtime_producer()
    first = "FileNotFoundError: " + "x" * 2200
    for when, error, message in (("call", FileNotFoundError("git unavailable"), first),
                                 ("teardown", AssertionError("later defect"), "AssertionError: later defect")):
        with pytest.raises(type(error)) as caught:
            raise error
        report = SimpleNamespace(nodeid=NODE, when=when, failed=True, outcome="failed",
                                 longrepr=SimpleNamespace(reprcrash=SimpleNamespace(message=message)))
        if exception_first:
            producer.pytest_exception_interact(None, SimpleNamespace(excinfo=caught), report)
        producer.pytest_runtest_logreport(report)
        if not exception_first:
            producer.pytest_exception_interact(None, SimpleNamespace(excinfo=caught), report)
    assert producer.messages[NODE] == first[-2000:]
    assert producer.environment_observations[NODE]["teardown"]["assertion"] is True


def test_structured_environment_observations_survive_progress_and_report(tmp_path):
    kind = type(runtime_producer())
    counted = tmp_path / "counted.json"
    kind.write.__globals__["counted"] = str(counted)
    producer = kind()
    producer.collected = 1
    producer.collected_ids = producer.started = producer.finished = {NODE}
    producer.failed = [NODE]
    producer.test_outcomes = result(failed=[NODE])["test_outcomes"]
    # EF3 S5: emit the actual exception; public dictionaries cannot author the
    # producer's records, even in a hand-built serialization fixture.
    with pytest.raises(AssertionError) as failure:
        raise AssertionError("repository defect")
    producer.pytest_exception_interact(
        None, SimpleNamespace(excinfo=failure), SimpleNamespace(nodeid=NODE, when="call"))
    producer.write()
    progress = repo_tests._progress({"passed": 0, "failures": 1, "errors": 0, "skipped": 0}, counted)
    assert progress["environment_observations"] == producer.environment_observations
    ran = result(failed=[NODE])
    ran["environment_observations"] = progress["environment_observations"]
    report = repo_tests.read_report(ran)
    assert report.valid
    assert report.wire()["environment_observations"] == producer.environment_observations


@pytest.mark.parametrize("reading", [{}, {"git_result": "missing"}, {"assertion": False},
                                     {"assertion": False, "git_result": "invented"}])
def test_incomplete_or_unknown_phase_observations_are_unreadable(reading):
    ran = result(failed=[NODE])
    ran["environment_observations"] = {NODE: {"call": reading}}
    assert not repo_tests.read_report(ran).valid


def test_legacy_phase_hint_does_not_excuse_a_second_unobserved_failure(recorded):
    ran = phase_failure("call", FileNotFoundError("git unavailable"))
    ran["test_outcomes"][NODE]["teardown"] = "failed"
    ran["failure_messages"][NODE] += "\nFileNotFoundError: git unavailable"
    recorded[1]["patch"] = ran
    recorded[1]["selected"] = []
    assert stated(recorded)["outcome"] == patch_review.DEFECT


def test_replay_environment_annotation_needs_an_independent_control():
    ran = repo_tests._not_run_report("baseline unavailable", baseline="failed")
    ran.update(environment_checks=[NODE], environment_control={"scope": "baseline", "result": "missing"})
    assert not environment_failure.checks(repo_tests.read_report(ran))


def test_blocked_baseline_annotation_keeps_only_a_masked_bounded_quote(monkeypatch):
    @contextmanager
    def copy(*args, **kwargs):
        yield Path.cwd()

    @contextmanager
    def revision(*args, **kwargs):
        yield

    ran = blocked()
    secret = "sk-" + "x" * 360
    ran["failure_messages"][NODE] += " api_key=" + secret
    monkeypatch.setattr(repo_tests, "repository_copy", copy)
    monkeypatch.setattr(repo_tests, "_base_revision", revision)
    monkeypatch.setattr(repo_tests, "interpreter", lambda *args: "recorded-python")
    monkeypatch.setattr(repo_tests, "_run", lambda *args, **kwargs: ran)
    change = repo_tests.Change(Path.cwd(), "HEAD", "b" * 40, "b" * 40, (FILE,), {FILE: ""}, {}, (FILE,), ())
    replay = repo_tests.run_before(change, timeout_s=10, require_isolation=True)[FILE]
    quote = replay["environment_control"]["failure"]
    assert 0 < len(quote) <= 300
    assert "sk-" + "x" * 30 not in quote
    assert environment_failure.stopped(repo_tests.read_report(replay), FILE)
