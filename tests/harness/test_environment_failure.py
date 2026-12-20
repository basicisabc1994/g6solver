"""Environment evidence is produced by G6, never by the repository's words alone.

Recorded runners are offline stand-ins; these tests make no claim about the host's
ability to launch a real confined process.
"""
from __future__ import annotations

import pytest

from g6.harness import environment_failure, patch_review
from g6.workforce import repo_tests
from tests.harness.test_patch_review import result
from tests.harness.test_w1_preserve import FILE, NODE, preservation, recorded as recorded, review


def blocked(*, node=NODE):
    ran = result(failed=[node], messages={node: "E FileNotFoundError: [WinError 2] git"})
    ran["environment_checks"] = [node]
    ran["environment_control"] = {"phase": "git_control", "result": "missing"}
    return ran


def stated(recorded, nodes=(NODE,)):
    # Lead fix 2026-12-02: a request never sets `kind` (G6_E_INPUT_VALIDATION); G6 assigns it.
    return review(recorded, [{"id": "R1", "text": "Keep addition", "checks": list(nodes)}])


def test_observed_git_control_failure_is_evidence_not_a_patch_defect(recorded):
    state = recorded[1]
    state["patch"] = blocked()
    state["selected"] = []
    assessment = stated(recorded)
    assert assessment["outcome"] == patch_review.INSUFFICIENT, assessment["reasons"]
    assert any(r["code"] == "environment" and r["stage"] == "evidence" for r in assessment["reasons"])
    assert assessment["requirements"][0]["status"] == patch_review.NOT_ESTABLISHED


def test_a_real_assertion_failure_remains_a_defect(recorded):
    recorded[1]["patch"] = result(failed=[NODE], messages={NODE: "E AssertionError: 4 != 5"})
    recorded[1]["selected"] = []
    assert stated(recorded)["outcome"] == patch_review.DEFECT


def test_a_stated_failure_at_the_base_too_keeps_its_existing_outcome(recorded):
    recorded[1]["patch"] = result(failed=[NODE])
    recorded[1]["base"] = result(failed=[NODE])
    recorded[1]["selected"] = []
    assert stated(recorded)["outcome"] == patch_review.DEFECT


def test_printed_git_error_alone_never_classifies_environment(recorded):
    recorded[1]["patch"] = result(failed=[NODE], messages={NODE: "E FileNotFoundError: [WinError 2] git"})
    recorded[1]["selected"] = []
    assert stated(recorded)["outcome"] == patch_review.DEFECT


def test_environment_never_hides_another_check_failure(recorded):
    other = FILE + "::test_assertion"
    ran = blocked()
    real = result(failed=[NODE, other])
    real.update(environment_checks=ran["environment_checks"], environment_control=ran["environment_control"])
    recorded[1]["patch"] = real
    recorded[1]["selected"] = []
    assessment = stated(recorded, (NODE, other))
    assert assessment["outcome"] == patch_review.DEFECT
    assert any(r["code"] == "environment" for r in assessment["reasons"])
    assert any(r["code"] == "check_failed" and other in r["detail"] for r in assessment["reasons"])


def test_environment_never_passes_or_fails_default_preservation(recorded):
    recorded[1]["patch"] = blocked()
    assessment = review(recorded)
    assert assessment["outcome"] == patch_review.INSUFFICIENT, assessment["reasons"]
    assert preservation(assessment)["status"] == patch_review.NOT_ESTABLISHED


@pytest.mark.parametrize("control", [{}, {"phase": "git_control", "result": "passed"},
                                     {"phase": "unknown", "result": "missing"}])
def test_missing_or_uncertain_control_keeps_failure(recorded, control):
    ran = blocked()
    ran["environment_control"] = control
    recorded[1]["patch"] = ran
    recorded[1]["selected"] = []
    assert stated(recorded)["outcome"] == patch_review.DEFECT


def test_environment_reply_report_and_five_line_card_give_the_recovery(recorded):
    from g6.harness import patch_report

    recorded[1]["patch"] = blocked()
    recorded[1]["selected"] = []
    assessment = stated(recorded)
    phrase = "the computer stopped the check, not the patch"
    assert phrase in next(r["detail"] for r in assessment["reasons"] if r["code"] == "environment")
    assert phrase in assessment["report"]
    card = patch_report.card_lines(patch_report.card(assessment))
    assert len(card) == 5
    assert phrase in "\n".join(card)
    assert "g6 doctor" in "\n".join(card)
    assert "g6 doctor" in " ".join(assessment["next_actions"])


def test_no_environment_failure_adds_no_environment_fields_or_report_text(recorded):
    from g6.harness import patch_report

    root, _ = recorded
    recorded[1]["selected"] = []
    reply = patch_review.review_patch(
        root, task="Keep addition",
        requirements=[{"id": "R1", "text": "Keep addition", "checks": [NODE]}],
        search={"propose": False})
    assessment = reply["assessment"]

    for surface in (reply, assessment, assessment["card"], assessment["card"]["needs_you"],
                    patch_report.card(assessment)["needs_you"]):
        assert "environment" not in surface
    assert not any(reason["code"] == "environment" for reason in assessment["reasons"])
    assert "**Environment:**" not in assessment["report"]
    assert "the computer stopped the check, not the patch" not in assessment["report"]


def test_environment_failure_keeps_its_masked_bounded_quote(recorded):
    ran = blocked()
    ran["failure_messages"][NODE] = "E FileNotFoundError: git api_key=sk-" + "x" * 360
    recorded[1]["patch"] = ran
    recorded[1]["selected"] = []
    assessment = stated(recorded)
    detail = next(r["detail"] for r in assessment["reasons"] if r["code"] == "environment")
    quote = detail.split("; it raised: ", 1)[1]
    assert len(quote) <= patch_review.MAX_FAILURE_EXCERPT
    assert "sk-" + "x" * 30 not in quote


@pytest.mark.parametrize("message,expected", [
    ("E AssertionError: git PermissionError", {}),
    ("E FileNotFoundError: [WinError 2] git", {NODE: "missing"}),
    ("E subprocess.CalledProcessError: Command '['git', 'init', '-q']' returned non-zero exit status 128.",
     {NODE: "refused"}),
    ("E subprocess.CalledProcessError: Command '['git', 'status']' returned non-zero exit status 128.", {}),
    ("E PermissionError: repository data", {}),
    ("E FileNotFoundError: git\nE ValueError: patch defect", {}),
    ("E FileNotFoundError: git\nE assert 4 == 5", {}),
    ("computer stopped the check; run g6 doctor", {}),
])
def test_candidate_text_has_no_authority(message, expected):
    assert environment_failure.candidates({NODE: message}) == expected
    assert not environment_failure.checks(repo_tests.read_report(result(failed=[NODE], messages={NODE: message})))


@pytest.mark.parametrize("number,diagnosis", [(2, "missing"), (13, "refused"), (1, "refused"), (5, "")])
def test_runner_start_requires_a_known_os_error(number, diagnosis):
    control = environment_failure.start_failure(OSError(number, "runner stopped"))
    assert control == ({"phase": "runner_start", "result": diagnosis} if diagnosis else {})


def test_observed_start_permission_failure_is_evidence(recorded):
    ran = result(verdict="could_not_start", backend=None)
    ran["test_outcomes"] = None
    ran.update(environment_checks=[NODE], environment_control={"phase": "runner_start", "result": "refused"})
    recorded[1]["patch"] = ran
    recorded[1]["selected"] = []
    assert stated(recorded)["outcome"] == patch_review.INSUFFICIENT


def test_an_aggregate_keeps_its_real_assertion_beside_a_blocked_node(recorded):
    other = FILE + "::test_assertion"
    ran = result(failed=[NODE, other])
    ran.update(environment_checks=[NODE], environment_control={"phase": "git_control", "result": "missing"})
    recorded[1]["patch"] = ran
    recorded[1]["selected"] = []
    assessment = stated(recorded, (FILE,))
    assert assessment["outcome"] == patch_review.DEFECT
    assert assessment["requirements"][0]["status"] == patch_review.FAILED


@pytest.mark.parametrize("control_code", [0, 73, None, environment_failure.MISSING, environment_failure.REFUSED])
def test_control_is_separate_and_keeps_the_same_confinement(tmp_path, control_code):
    import time
    from types import SimpleNamespace

    plan = SimpleNamespace(backend="recorded-confinement")
    calls = []

    def execute(argv, **kwargs):
        calls.append((argv, kwargs))
        assert kwargs["confined"] is plan
        assert kwargs["cwd"].parent == tmp_path
        assert kwargs["cwd"].name.startswith("git_control_")
        assert kwargs["env"] == {"HOME": str(tmp_path)}
        assert argv[:3] == ["python", "-I", "-B"]
        assert environment_failure.GIT_CONTROL in argv
        assert str(tmp_path) in argv[-2]
        return control_code

    nodes, control = environment_failure.probe(
        {NODE: "missing"}, repository=tmp_path / "repository", python="python", work=tmp_path,
        confined=plan, env={"HOME": str(tmp_path)},
        deadline=time.monotonic() + 5, execute=execute,
        observed={NODE: {"executable": "git", "result": "missing"}})
    assert len(calls) == 1
    assert nodes == ([NODE] if control_code == environment_failure.MISSING else [])
    assert bool(control) == bool(nodes)


def test_failed_or_expired_control_does_not_erase_repository_failure(tmp_path):
    import time
    from types import SimpleNamespace

    plan = SimpleNamespace(backend="recorded-confinement")

    def denied(*args, **kwargs):
        raise PermissionError(13, "control could not start")

    for deadline in (time.monotonic() - 1, time.monotonic() + 5):
        assert environment_failure.probe(
            {NODE: "missing"}, repository=tmp_path / "repository", python="python", work=tmp_path, confined=plan, env={},
            deadline=deadline, execute=denied) == ([], {})


@pytest.mark.parametrize("control_code,expected", [(0, False), (environment_failure.MISSING, True)])
def test_real_runner_wires_only_its_own_control_observation(tmp_path, monkeypatch, control_code, expected):
    import sys
    from types import SimpleNamespace

    root = tmp_path / "repository"
    root.mkdir()
    (root / "test_calc.py").write_text("def test_calc(): pass\n", encoding="utf-8")
    node = "test_calc.py::test_calc"
    raw = result(failed=[node], messages={node: "FileNotFoundError: [WinError 2] git"})
    counts = {**raw, "failures": 1, "errors": 0, "expected": 1, "finished": 1}
    counts["git_errors"] = {node: {"executable": "git", "result": "missing"}}
    plan = SimpleNamespace(backend="recorded-confinement", release=lambda: None)
    calls = []

    def execute(argv, **kwargs):
        assert kwargs["confined"] is plan
        calls.append(argv)
        return control_code if environment_failure.GIT_CONTROL in argv else 1

    monkeypatch.setattr(repo_tests, "_repo_env", lambda: {})
    monkeypatch.setattr(repo_tests, "_untracked", lambda *args: [])
    monkeypatch.setattr(repo_tests, "snapshot", lambda *args: {})
    monkeypatch.setattr(repo_tests, "_config_args", lambda *args: [])
    monkeypatch.setattr(repo_tests, "_environment_of", lambda *args: ())
    monkeypatch.setattr(repo_tests.confine, "interpreter_paths", lambda *args: ())
    monkeypatch.setattr(repo_tests.confine, "owned", lambda *args: False)
    monkeypatch.setattr(repo_tests.confine, "plan", lambda *args: plan)
    monkeypatch.setattr(repo_tests, "confine_record", lambda *args: {"backend": "recorded-confinement", "why": ""})
    monkeypatch.setattr(repo_tests, "confine_refused", lambda *args: "")
    monkeypatch.setattr(repo_tests, "_bounded", execute)
    monkeypatch.setattr(repo_tests, "_output", lambda *args: "")
    # restated (lead ruling, 0.5.1): the recorded tally accepts additive launch-custody context.
    monkeypatch.setattr(repo_tests, "_counts", lambda *args, **_: counts)
    monkeypatch.setattr(repo_tests, "_progress", lambda *args: counts)
    monkeypatch.setattr(repo_tests, "_loaded", lambda *args: ({}, True))
    monkeypatch.setattr(repo_tests, "_loaded_inside", lambda *args: None)
    ran = repo_tests._run(root, [node], roots=(), timeout_s=10, network=False,
                          python=sys.executable, scratch_dir=tmp_path)
    assert len(calls) == 2
    assert ran["verdict"] == "failed"
    assert bool(environment_failure.checks(repo_tests.read_report(ran))) is expected
    assert patch_review._verdicts([node], ran)[node]["verdict"] == ("not_run" if expected else "failed")


def test_a_repository_git_program_cannot_be_the_independent_control(tmp_path, monkeypatch):
    import time
    from types import SimpleNamespace

    monkeypatch.setattr(environment_failure, "find_program", lambda *args, **kwargs: str(tmp_path / "git.exe"))

    def forbidden(*args, **kwargs):
        pytest.fail("repository binary was used as a control")

    assert environment_failure.probe(
        {NODE: "missing"}, repository=tmp_path, python="python", work=tmp_path,
        confined=SimpleNamespace(backend="recorded-confinement"), env={},
        deadline=time.monotonic() + 5, execute=forbidden) == ([], {})


def runtime_producer():
    """Exercise G6's actual telemetry without running the bootstrap or a host."""
    import ast

    tree = ast.parse(repo_tests._BOOT)
    definition = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "_Counted")
    namespace = {}
    exec(compile(ast.Module(body=[definition], type_ignores=[]), "<G6 telemetry>", "exec"), namespace)
    producer = namespace["_Counted"]()
    producer.write = lambda: None
    return producer


def test_runtime_message_without_e_prefix_is_a_control_hint():
    assert environment_failure.candidates({NODE: "FileNotFoundError: [Errno 2] No such file: 'git'"}) == {NODE: "missing"}


@pytest.mark.parametrize("teardown,expected", [("failed", patch_review.DEFECT), ("passed", patch_review.INSUFFICIENT)])
def test_later_failed_phase_keeps_its_defect(recorded, teardown, expected):
    ran = blocked()
    ran["test_outcomes"][NODE]["teardown"] = teardown
    recorded[1]["patch"] = ran
    recorded[1]["selected"] = []
    assert stated(recorded)["outcome"] == expected


def test_base_control_environment_has_masked_bounded_recovery(recorded):
    from g6.harness import patch_report

    ran = blocked()
    ran["failure_messages"][NODE] += " api_key=sk-" + "x" * 360
    recorded[1]["base"] = ran
    assessment = review(recorded)
    detail = next(r["detail"] for r in assessment["reasons"] if r["code"] == "environment")
    assert environment_failure.DETAIL in detail
    assert len(detail.split("; it raised: ", 1)[1]) <= patch_review.MAX_FAILURE_EXCERPT
    assert "sk-" + "x" * 30 not in detail
    assert "g6 doctor" in assessment["report"]
    assert "g6 doctor" in "\n".join(patch_report.card_lines(assessment["card"]))
    assert preservation(assessment)["status"] == patch_review.NOT_ESTABLISHED


@pytest.mark.parametrize("operation,expected", [
    ("invoke", {NODE: {"executable": "git", "result": "missing"}}), ("data", {}), ("printed", {}),
])
def test_only_an_actual_git_invocation_is_observed(monkeypatch, operation, expected):
    import subprocess
    from types import SimpleNamespace

    producer = runtime_producer()

    def absent(*args, **kwargs):
        raise FileNotFoundError(2, "missing", "git")

    # EF3 S2: replacing _execute_child is repository Python, not an OS launch.
    # Keep the positive lane on a real launch with an empty search path.
    monkeypatch.setenv("PATH", "")
    with pytest.raises(FileNotFoundError) as caught:
        if operation == "invoke":
            subprocess.run(["git", "--version"], env={"PATH": ""})
        elif operation == "data":
            absent()  # A data read can raise exactly the same filename and exception.
        else:
            raise FileNotFoundError("git unavailable\nE FileNotFoundError: git")
    producer.pytest_exception_interact(None, SimpleNamespace(excinfo=caught), SimpleNamespace(nodeid=NODE))
    assert producer.git_errors == expected


@pytest.mark.parametrize("observed,expected", [
    ({NODE: {"executable": "git", "result": "missing"}}, [NODE]),
    ({}, []),
    ({NODE: {"executable": "data/git", "result": "refused"}}, []),
    ({NODE: {"executable": "data/git", "result": "missing"}}, []),
])
def test_control_cannot_excuse_an_unbound_failure(tmp_path, observed, expected):
    import time
    from types import SimpleNamespace

    calls = []

    def execute(argv, **kwargs):
        calls.append(kwargs["confined"])
        return environment_failure.MISSING

    plan = SimpleNamespace(backend="recorded-confinement")
    nodes, control = environment_failure.probe(
        {NODE: "missing"}, observed=observed, repository=tmp_path / "repository", python="python", work=tmp_path,
        confined=plan, env={"PATH": ""}, deadline=time.monotonic() + 5, execute=execute)
    assert calls == [plan]
    assert control == {"phase": "git_control", "result": "missing"}
    assert nodes == expected


def test_environment_call_never_hides_a_failed_subtest():
    ran = blocked()
    ran["subtests"] = {NODE: {"passed": 0, "failed": 1, "skipped": 0, "messages": "AssertionError: real defect"}}
    assert patch_review._verdicts([NODE], ran)[NODE]["verdict"] == "failed"


def test_invocation_observation_survives_progress_without_a_new_reply_field(tmp_path):
    import json

    producer = runtime_producer()
    producer.collected = 1
    producer.collected_ids = {NODE}
    producer.started = producer.finished = {NODE}
    producer.failed = [NODE]
    producer.test_outcomes = result(failed=[NODE])["test_outcomes"]
    producer.messages = {NODE: "FileNotFoundError: git"}
    producer.git_errors = {NODE: {"executable": "git", "result": "missing"}}
    counted = tmp_path / "counted.json"
    # Same payload the bootstrap writes, passed through the strict progress reader.
    counted.write_text(json.dumps({
        "collected": 1, "deselected": 0, "started": 1, "finished": 1,
        "failed_ids": producer.failed, "setup_errors": {}, "test_outcomes": producer.test_outcomes,
        "collected_ids": [NODE], "omitted_ids": [], "rootdir": "", "messages": producer.messages,
        "git_errors": producer.git_errors,
    }), encoding="utf-8")
    progress = repo_tests._progress({"passed": 0, "failures": 1, "errors": 0, "skipped": 0}, counted)
    assert progress["git_errors"] == producer.git_errors
    assert progress["test_outcomes"] == producer.test_outcomes


def phase_failure(when, error, *, other_assertion=False):
    """G6's phase observation, without optional subprocess invocation telemetry."""
    from types import SimpleNamespace

    producer = runtime_producer()
    phases = ("setup", "teardown") if when == "setup" else ("setup", "call", "teardown")
    for phase in phases:
        failure = error if phase == when else AssertionError("other phase defect") if (
            other_assertion and phase == "teardown") else None
        representation = None
        if failure is not None:
            with pytest.raises(type(failure)) as caught:
                raise failure
            representation = caught.getrepr()
        producer.pytest_runtest_logreport(SimpleNamespace(
            nodeid=NODE, when=phase, outcome="failed" if failure is not None else "passed",
            failed=failure is not None, longrepr=representation))
    ran = result(failed=[NODE], messages=producer.messages)
    ran["test_outcomes"] = producer.test_outcomes
    ran["environment_control"] = {"phase": "git_control", "result": "missing"}
    assert repo_tests.read_report(ran).valid
    assert not producer.git_errors
    return ran


@pytest.mark.parametrize("when", ["setup", "call", "teardown"])
def test_single_observed_environment_phase_is_insufficient(recorded, when):
    recorded[1]["patch"] = phase_failure(when, FileNotFoundError("git unavailable\nE FileNotFoundError: git"))
    recorded[1]["selected"] = []
    assessment = stated(recorded)
    assert assessment["outcome"] == patch_review.INSUFFICIENT, assessment["reasons"]
    assert any(reason["code"] == "environment" for reason in assessment["reasons"])
    assert assessment["requirements"][0]["status"] == patch_review.NOT_ESTABLISHED


@pytest.mark.parametrize("when", ["setup", "call"])
def test_observed_environment_phase_keeps_another_phase_assertion(recorded, when):
    recorded[1]["patch"] = phase_failure(when, FileNotFoundError("git unavailable"), other_assertion=True)
    recorded[1]["selected"] = []
    assert stated(recorded)["outcome"] == patch_review.DEFECT


@pytest.mark.parametrize("when", ["setup", "call", "teardown"])
def test_phase_repository_data_read_is_not_excused(recorded, tmp_path, when):
    with pytest.raises(FileNotFoundError) as caught:
        (tmp_path / "git").read_text(encoding="utf-8")
    recorded[1]["patch"] = phase_failure(when, caught.value)
    recorded[1]["selected"] = []
    assert stated(recorded)["outcome"] == patch_review.DEFECT


@pytest.mark.parametrize("control", [{}, {"phase": "git_control", "result": "refused"}])
def test_observed_environment_phase_needs_a_matching_control(recorded, control):
    ran = phase_failure("call", FileNotFoundError("git unavailable"))
    ran["environment_control"] = control
    recorded[1]["patch"] = ran
    recorded[1]["selected"] = []
    assert stated(recorded)["outcome"] == patch_review.DEFECT
