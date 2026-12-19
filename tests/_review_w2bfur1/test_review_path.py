"""Review entry wire validation and explicit-probe accounting."""
import pytest
from types import SimpleNamespace

from g6.core.llm import NoModel
from g6.harness import behaviour_runner, control, control_data, patch_review, question_transport as qt
from g6.harness import session_frame, verification_search
from g6.harness.verification_templates import TemplateInstance
from tests.harness.test_control_review import TASK, rig, whole_review, events, of  # noqa: F401
from tests.harness.test_control_data import scope_table
from tests.harness.test_patch_review import ADD, BAD, GOOD, TEST, _git
from tests.harness.test_stop_ask import ADMITTED, Respondent


def instance(calls=None):
    return TemplateInstance(id="D1", template="differential.v1", requirement_id="R", intent="change",
                            bindings={"function": "calc.add", "mode": "outputs",
                                      "calls": calls or [{"args": [-2, -3]}]})


def test_production_review_wire_accepts_without_provenance(tmp_path):
    """No compiler, executor, receipt, parser or candidate shims: use public review_patch.

    The deliberately missing repo is the next validation boundary. A valid wire
    must reach repository validation; explicit provenance must be refused first.
    This checks ingress acceptance, not confined execution or eventual delivery.
    """
    common = dict(task=TASK, requirements=[{"id": "R", "text": TASK, "checks": []}],
                  llm=NoModel(), search={"propose": False, "test_adequacy": False})
    bad = patch_review.review_patch(tmp_path / "missing-repo", template_instances=[instance().model_dump()], **common)
    good = patch_review.review_patch(tmp_path / "missing-repo",
                                    template_instances=[instance().model_dump(exclude={"provenance"})], **common)
    assert "provenance is set by G6" in str(bad)
    assert "provenance" not in str(good) and "G6_E_INPUT_VALIDATION" not in str(good), good
    assert "repo" in str(good).lower(), good


@pytest.mark.parametrize("calls", [[{"args": [-2, -3]}],
    pytest.param([{"args": [-2, -3]}, {"args": [2, 3]}], marks=pytest.mark.xfail(
        strict=True, reason="known limit: a multi-input differential probe spends more than one experiment"))],
    ids=["one-input", "two-inputs"])
def test_explicit_change_review_runs_one_experiment(whole_review, monkeypatch, calls):
    rig = whole_review
    monkeypatch.setattr(control, "admission", lambda signal: ADMITTED)
    monkeypatch.setattr(control_data, "read_registry", lambda path=None: scope_table(
        control_data.feature_cell("other", "module", "no", "high", 0)))
    runs = []

    def probe(change, placed, source, node, *, at_base, **kwargs):
        assert type(source) is behaviour_runner.ExecutableSource
        runs.append((node, at_base))
        return {"verdict": "passed", "said": "", "seconds": 0.01, "source_before": "a" * 64,
                "g6_observation": {"result": "passed", "detail": "scripted confined execution",
                                   "owned_probe": True,
                                   "observations": [{"input": {"args": [-2, -3], "kwargs": {}},
                                                     "output": {"returned": 1 if at_base else -5}}]},
                "execution_artifact": {"version": "execution-run.v1", "artifact_digest": "a" * 64,
                                       "base_commit": change.base_commit if at_base else "", "files": {}}}

    monkeypatch.setattr(verification_search, "_run_check", probe)
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    try:
        with session_frame.use(rig.frame), control.stopping(rig.session, ""):
            with control.reviewing("stop", rig.root, "HEAD", TASK):
                reply = patch_review.review_patch(rig.root, task=TASK, base="HEAD",
                    requirements=[{"id": "R", "text": TASK, "checks": [ADD]}],
                    template_instances=[instance(calls).model_dump(exclude={"provenance"})],
                    llm=NoModel(), search={"propose": False, "test_adequacy": False})
            from g6.harness import completion_loop as loop
            step = control.stop_or_ask(rig.session, loop.Step(loop.STOP, "report"))
        assert reply["ok"], reply
        assert [at_base for node, at_base in runs] == [False, True, True], runs
        notes = reply["assessment"]["completion"]["probe_notes"]
        assert any(row["reason"] == "explicit change probe in Stop review" for row in notes["not_reached"])
        assert step.action == loop.CONTINUE and len(respondent.calls) == qt.used(rig.session) == 1
        decision = of(events(rig.frame), "control_decision")[-1]
        (sent,) = of(events(rig.frame), "question_dispatched")
        assert decision.data["action"] == "ask" and sent.data["candidate_event"] == decision.event_id
    finally:
        qt.mount(None)


@pytest.fixture
def unbound_rig(tmp_path):
    """Repository fixture without a workflow frame, for probe accounting alone."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "calc.py").write_text(BAD, encoding="utf-8")
    (root / "test_calc.py").write_text(TEST, encoding="utf-8", newline="\n")
    _git(root, "init", "-q")
    _git(root, "add", ".")
    _git(root, "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
         "-c", "commit.gpgsign=false", "commit", "-qm", "base")
    (root / "calc.py").write_text(GOOD, encoding="utf-8")
    return SimpleNamespace(root=root, session=tmp_path / "session")


@pytest.mark.parametrize("calls", [[{"args": [-2, -3]}],
    pytest.param([{"args": [-2, -3]}, {"args": [2, 3]}], marks=pytest.mark.xfail(
        strict=True, reason="known limit: a multi-input differential probe spends more than one experiment"))],
    ids=["one-input", "two-inputs"])
def test_probe_accounting_without_workflow_frame(unbound_rig, monkeypatch, calls):
    """Use the same scripted confined-runner fixture, without the sandbox-blocked frame bind.

    All parsing, compilation, symbolic search and automatic-stage selection stay real.
    No question delivery is claimed by this test.
    """
    supplied = whole_review.__wrapped__(unbound_rig, monkeypatch)
    runs = []

    def probe(change, placed, source, node, *, at_base, **kwargs):
        assert type(source) is behaviour_runner.ExecutableSource
        runs.append((node, at_base))
        return {"verdict": "passed", "said": "", "seconds": 0.01, "source_before": "a" * 64,
                "g6_observation": {"result": "passed", "detail": "scripted confined execution", "owned_probe": True,
                                   "observations": [{"input": {"args": [-2, -3], "kwargs": {}},
                                                     "output": {"returned": 1 if at_base else -5}}]},
                "execution_artifact": {"version": "execution-run.v1", "artifact_digest": "a" * 64,
                                       "base_commit": change.base_commit if at_base else "", "files": {}}}

    monkeypatch.setattr(verification_search, "_run_check", probe)
    with session_frame.use(None), control.stopping(supplied.session, ""):
        reply = patch_review.review_patch(supplied.root, task=TASK, base="HEAD",
            requirements=[{"id": "R", "text": TASK, "checks": [ADD]}],
            template_instances=[instance(calls).model_dump(exclude={"provenance"})],
            llm=NoModel(), search={"propose": False, "test_adequacy": False})
    assert reply["ok"], reply
    assert [at_base for node, at_base in runs] == [False, True, True], runs
    notes = reply["assessment"]["completion"]["probe_notes"]
    assert any(row["reason"] == "explicit change probe in Stop review" for row in notes["not_reached"])
