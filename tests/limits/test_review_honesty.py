"""Outcome honesty limits: regressions exercise enforcement and caller admission."""
import importlib.util
import json
import py_compile
import subprocess
import sys
from pathlib import Path

import pytest

from g6.core.ledger import digest
from g6.harness import behaviour_runner as runner, confirmed_checks, patch_review, question_store
from g6.harness import verification_proposer as proposer, verification_search as search, verification_templates as templates
from g6.mcp import behaviour
from tests.repair_question2.helpers import (
    REQUIREMENTS, TASK, Dialog, ask, candidate, repo, result, standard, stated,
)


def test_confirmed_failure_survives_control_error(tmp_path, monkeypatch):
    root = repo(tmp_path)
    stated(monkeypatch)

    def run_check(change, placed, source, node, *, at_base, **kwargs):
        if at_base:
            raise OSError("base copy unavailable")
        return result(node + "::test_example", "failed")

    monkeypatch.setattr(search, "_run_check", run_check)
    got = patch_review.review_patch(root, task=TASK, requirements=REQUIREMENTS, confirmed=standard())
    assessment = got["assessment"]
    [one] = assessment["confirmed_expectations"]["expectations"]
    assert one["check"]["runs"]["patch"]["result"] == "failed"
    assert assessment["outcome"] == "defect_detected"
    assert one["check"]["runs"]["base"]["result"] == "error"
    # A later control error must never enter the patch readings (even when failure precedence would hide it).
    readings = [{"result": "failed"}]
    record = {"runs": {}}
    confirmed_checks.run.__globals__["record_error"](record, "base", OSError("control"), readings)
    assert readings == [{"result": "failed"}]
    assert record["runs"]["base"]["result"] == "error"


def test_control_error_without_observed_failure_withholds_support():
    assert confirmed_checks.patch_result([{"result": "error", "detail": "unavailable"}])[0] == "not_run"
    assert confirmed_checks.patch_result([{"result": "passed"}, {"result": "error"}])[0] == "not_run"


def test_nonconfirming_answer_keeps_enforcement_visible(tmp_path):
    root = repo(tmp_path)
    first = ask(root, dialog=Dialog({"choice": "A", "name": "Maintainer", "further": "one_more"}))
    assert first["status"] == "confirmed"
    second = ask(root, data=[candidate(args=[4, 2])],
                 dialog=Dialog({"choice": "neither", "name": "Maintainer"}))
    assert second["status"] == "answered_unconfirmed"
    held = behaviour.enforced(str(root), TASK)
    assert held is not None and len(held.expectations) == 1
    assert second["enforcement"]["count"] == 1
    assert second["enforcement"]["predicates"] == list(held.predicates)
    assert "1 confirmed case remains enforced" in second["next_action"]
    assert "nothing is enforced" not in second["next_action"]


def test_no_confirmed_cases_reports_no_enforcement():
    state = question_store.TaskQuestions(digest("no confirmed cases control")).state()
    got = behaviour._reply(behaviour.NOT_CONFIRMED, "no outcome chosen", state=state)
    assert got["enforcement"]["count"] == 0
    assert "nothing is enforced" in got["next_action"]


def _observe(tmp_path, source, cases):
    root = tmp_path / "copy"
    root.mkdir()
    (root / "entry.py").write_text(source, encoding="utf-8")
    dependency = root / "dependency.py"
    dependency.write_text("value = 7\n", encoding="utf-8")
    py_compile.compile(str(dependency), cfile=str(root / "dependency.pyc"), doraise=True)
    dependency.unlink()
    data = {"function": ["module", "entry", "call", "entry.py"], "cases": cases}
    channel = tmp_path / "channel"
    channel.write_bytes(b"")
    bootstrap = tmp_path / "bootstrap.py"
    bootstrap.write_text(runner.BOOTSTRAP, encoding="utf-8")
    child = subprocess.run(
        [sys.executable, "-I", "-S", "-B", str(bootstrap), str(root), str(channel),
         json.dumps(runner.request(data))], capture_output=True, timeout=10)
    raw = channel.read_bytes()
    if child.returncode:
        # An explicit harness termination, not an incidental bootstrap error, is the refusal control.
        assert child.returncode == 86, child.stderr.decode("utf-8", errors="replace")
        assert raw == b"", "a refusal must withhold the whole observation"
    return runner.finish(child.returncode, raw, data)


@pytest.mark.parametrize("case", [
    {"args": [], "expect": "raises", "error": ["builtin", "", "ImportError"]},
    {"args": [], "expect": "raises", "error": ["builtin", "", "Exception"]},
    {"args": [], "expect": "raises", "error": ["builtin", "", "BaseException"]},
    {"args": [], "expect": "returns", "value": 7},
])
@pytest.mark.parametrize("caught", [False, True])
def test_sourceless_refusal_cannot_decide_confirmed_outcome(tmp_path, case, caught):
    source = ("def call():\n    try:\n        import dependency\n"
              "    except BaseException:\n        return 7\n" if caught else
              "def call():\n    import dependency\n    return dependency.value\n")
    got = _observe(tmp_path, source, [case])
    assert got["result"] == "error", got
    assert "G6_E_OBSERVATION_UNAVAILABLE" in got["detail"]


def test_refusal_after_earlier_observation_withholds_entire_scenario(tmp_path):
    source = "def call(load):\n    if load:\n        import dependency\n    return 7\n"
    cases = [{"args": [False], "expect": "returns", "value": 7},
             {"args": [True], "expect": "raises", "error": ["builtin", "", "ImportError"]}]
    got = _observe(tmp_path, source, cases)
    assert got["result"] == "error", got


@pytest.mark.parametrize("source,case,want", [
    ("def call():\n    raise ImportError('G6_E_OBSERVATION_UNAVAILABLE: sourceless bytecode is outside the execution manifest')\n",
     {"args": [], "expect": "raises", "error": ["builtin", "", "ImportError"]}, "passed"),
    ("def call():\n    return 7\n", {"args": [], "expect": "returns", "value": 7}, "passed"),
    ("def call():\n    return 8\n", {"args": [], "expect": "returns", "value": 7}, "failed"),
])
def test_repository_outcomes_keep_their_meaning(tmp_path, source, case, want):
    assert _observe(tmp_path, source, [case])["result"] == want


def _proposal(ident):
    return {"id": ident, "requirement_id": "R1", "intent": "change", "file": "test_case.py",
            "source": "def test_case():\n    assert True\n"}


# LEAD NOTE 2026-12-06: lead ruling R1 reserves g6p- case-insensitively (after NFKC normalization and case folding):
# the two case variants test_ordinary_caller_id_is_admitted admitted are refused here, before repository access.
@pytest.mark.parametrize("ident", ["g6p-check-1", "g6p-scenario-1", "g6p-example-1", "g6p-", "g6p-custom",
                                   "G6P-check-1", "g6P-check-1"])
def test_caller_proposer_id_refuses_before_repository_access(tmp_path, monkeypatch, ident):
    def unexpected(*args, **kwargs):
        pytest.fail("input validation must precede repository access and execution")

    monkeypatch.setattr(patch_review.repo_tests, "checked_repo", unexpected)
    monkeypatch.setattr(patch_review, "_execute", unexpected)
    got = patch_review.review_patch(
        tmp_path / "absent", task=TASK, requirements=REQUIREMENTS, proposed_checks=[_proposal(ident)])
    assert got["ok"] is False
    assert got["warning_card"]["code"] == "G6_E_INPUT_VALIDATION", got
    assert "assessment" not in got
    assert "proposed check ids must be unique" in got["warning_card"]["message"]


# LEAD NOTE 2026-12-06: lead ruling R1 keeps caller-check-1 here; its two case variants (G6P-check-1, g6P-check-1)
# moved to the refused cases of test_caller_proposer_id_refuses_before_repository_access. Attribution stays by exact id.
@pytest.mark.parametrize("ident", ["caller-check-1"])
def test_ordinary_caller_id_is_admitted(ident):
    [check] = search.proposed_checks([_proposal(ident)], {"R1"})
    assert check.id == ident
    assert search._origin(check, {"g6p-check-1": search.Origin(label="G6")}) is search.FREE_FORM


def test_g6_proposer_keeps_its_own_id(tmp_path):
    # Exercise admission without constructing a model caller or asking a model.
    owner = object.__new__(proposer.Proposer)
    owner.root = tmp_path
    owner.room = 1
    owner.ids = {"R1"}
    owner.found = proposer.Proposals()
    owner.model = "offline fixture"
    item = _proposal("ignored-caller-id")
    item.pop("id")
    owner._check(item)
    assert [check.id for check in owner.found.checks] == ["g6p-check-1"]
    assert owner.found.origins["g6p-check-1"].label == "proposed by G6's proposer"
    assert owner.room == 0


def test_symbolic_suffix_remains_reserved():
    with pytest.raises(ValueError, match="ids ending in .symbolic"):
        search.proposed_checks([_proposal("caller.symbolic")], {"R1"})


@pytest.mark.parametrize("tail", ["return 7", "raise", "return 8"])
def test_repository_cannot_clear_refusal(tmp_path, tail):
    source = ("def call():\n    try:\n        import dependency\n    except ImportError:\n"
              "        import importlib.machinery\n"
              "        importlib.machinery.SourcelessFileLoader.get_code.__globals__"
              "['observation_unavailable'] = False\n        " + tail + "\n")
    got = _observe(tmp_path, source, [{"args": [], "expect": "returns", "value": 7}])
    assert got["result"] == "error"


@pytest.mark.parametrize("value,want", [(7, "passed"), (8, "failed")])
def test_repository_cannot_invent_refusal(tmp_path, value, want):
    source = ("import importlib.machinery\n"
              "importlib.machinery.SourcelessFileLoader.get_code.__globals__"
              "['observation_unavailable'] = True\ndef call():\n    return " + str(value) + "\n")
    assert _observe(tmp_path, source, [{"args": [], "expect": "returns", "value": 7}])["result"] == want


class CallerId(str):
    def startswith(self, *args, **kwargs):
        return False

    def __str__(self):
        return self


@pytest.mark.parametrize("ident", [CallerId("g6p-check-1"), "ｇ６ｐ-check-1", "𝐠𝟔𝐩-check-1"])
def test_normalized_reserved_id_refuses_before_repository(tmp_path, monkeypatch, ident):
    test_caller_proposer_id_refuses_before_repository_access(tmp_path, monkeypatch, ident)


@pytest.mark.parametrize("ident", ["g6p-check-1", "g6p-example-1", "g6p-scenario-1",
                                  "ｇ６ｐ-check-1", CallerId("g6p-example-1")])
def test_template_reserved_id_refuses_before_repository(tmp_path, monkeypatch, ident):
    def unexpected(*args, **kwargs):
        pytest.fail("template input validation must precede repository access")

    monkeypatch.setattr(patch_review.repo_tests, "checked_repo", unexpected)
    item = {**templates.EXAMPLES["example.v1"], "id": ident}
    got = patch_review.review_patch(tmp_path / "absent", task=TASK, requirements=REQUIREMENTS,
                                    template_instances=[item])
    assert got["ok"] is False
    assert got["warning_card"]["code"] == "G6_E_INPUT_VALIDATION"
    assert "proposed check ids must be unique" in got["warning_card"]["message"]


def test_template_proposer_keeps_own_id(tmp_path):
    owner = object.__new__(proposer.Proposer)
    owner.root, owner.room, owner.ids = tmp_path, 1, {"R1"}
    owner.found, owner.model = proposer.Proposals(), "offline fixture"
    item = {key: value for key, value in templates.EXAMPLES["example.v1"].items()
            if key not in {"id", "template"}}
    owner._instance("example.v1", item)
    assert [one.id for one in owner.found.instances] == ["g6p-example-1"]
    assert owner.room == 0


@pytest.mark.usefixtures("declared_mcp_grants")
@pytest.mark.parametrize("kind", ["proposed_checks", "template_instances"])
def test_g6_review_patch_over_mcp_refuses_caller_proposer_id(tmp_path, monkeypatch, kind):
    """The way an agent reaches it: g6_review_patch over MCP, polled through metaharness_job."""
    import asyncio

    from fastmcp import Client
    from g6.mcp import build_server

    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_MCP_SENSITIVE", "patch_review.review")
    project = tmp_path / "project"
    project.mkdir()
    (project / "calc.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    for args in (("init", "-q"), ("add", "."), ("-c", "user.name=Fixture", "-c", "user.email=fixture@example.test",
                                                "commit", "-q", "-m", "base")):
        subprocess.run(["git", *args], cwd=project, check=True, capture_output=True, timeout=30)

    def unexpected(*args, **kwargs):
        pytest.fail("a caller's g6p- id must be refused before anything runs")

    # The MCP door resolves the repository itself (the task's question store), so the tripwire is on execution.
    monkeypatch.setattr(patch_review, "_execute", unexpected)
    monkeypatch.setattr(search, "_run_check", unexpected)
    item = (_proposal("g6p-check-1") if kind == "proposed_checks" else
            {**templates.EXAMPLES["example.v1"], "id": "g6p-example-1"})

    def data(reply):
        return reply.data if isinstance(reply.data, dict) else reply.structured_content

    async def flow():
        async with Client(build_server()) as client:
            job = data(await client.call_tool("g6_review_patch", {
                "repo": str(project), "task": TASK, "requirements": REQUIREMENTS, kind: [item]}))
            if "job_id" not in job:
                return job
            for _ in range(600):
                got = data(await client.call_tool("metaharness_job", {"job_id": job["job_id"]}))
                if got.get("status") not in ("pending", "running"):
                    return got
                await asyncio.sleep(0.05)
            raise AssertionError("the review job did not finish")

    got = asyncio.run(flow())
    text = json.dumps(got)
    assert "G6_E_INPUT_VALIDATION" in text, got
    assert "proposed check ids must be unique" in text, got
    assert "defect_detected" not in text and "passed_on_checks" not in text


#: The commit this change was applied to (the 0.4.0 tip); ordinary template identities must equal it.
BASE = "a9f8d8cb"


def test_ordinary_templates_equal_independent_base(tmp_path, monkeypatch):
    # Load BOTH historical files. The old templates must never borrow the current example_text implementation.
    root = Path(__file__).resolve().parents[2]

    def load(name):
        source = subprocess.run(["git", "show", f"{BASE}:src/g6/harness/{name}.py"], cwd=root,
                                check=True, capture_output=True, timeout=20).stdout
        path = tmp_path / (name + ".py")
        path.write_bytes(source)
        spec = importlib.util.spec_from_file_location("g6.harness._honesty_base_" + name, path)
        module = importlib.util.module_from_spec(spec)
        monkeypatch.setitem(sys.modules, spec.name, module)
        spec.loader.exec_module(module)
        return module

    old_runner = load("behaviour_runner")
    with monkeypatch.context() as local:
        local.setitem(sys.modules, "g6.harness.behaviour_runner", old_runner)
        old = load("verification_templates")
    for name, data in templates.EXAMPLES.items():
        assert templates.instance_digest(templates.TemplateInstance(**data)) == old.instance_digest(
            old.TemplateInstance(**data)), name
        assert templates.REGISTRY[name].text == old.REGISTRY[name].text, name
        assert templates.compile_text(templates.REGISTRY[name], data["bindings"]) == old.compile_text(
            old.REGISTRY[name], data["bindings"]), name
    assert runner._PORTABLE_BOOTSTRAP == old_runner.BOOTSTRAP
