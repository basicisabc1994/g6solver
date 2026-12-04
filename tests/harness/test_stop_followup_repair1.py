"""Repair 1 class regressions, offline: display copies and absolute send ceilings."""
import copy
import json
import shlex
from types import SimpleNamespace

import pytest

from g6.core import component_process, keys
from g6.harness import authority, completion_defaults as defaults, completion_loop as loop
from g6.harness import investigator as inv, patch_report, patch_review


@pytest.fixture(autouse=True)
def settings(monkeypatch):
    monkeypatch.setattr(keys, "read", lambda: {})


def result(ident="rule", path="tests/test_rule.py"):
    return inv.ProbeResult(probe=inv.Probe(id=ident, path=path, kind="symptom", target="calc.add",
        quotes=["add returns the sum"], rationale="check"), quotes_verified=True, base="failed", patch="failed",
        receipts=inv.Receipts(base="b", patch="p"), written_by="investigator", round=1).model_dump(mode="json")


@pytest.mark.parametrize("ident,path", [
    ("ghp_" + "a" * 24, "tests/test_rule.py"),
    ("rule", "tests/" + "x" * 102 + "/test_rule.py"),
    ("rule", "tests/two  spaces/test_rule.py"),
])
def test_every_authority_display_omits_whole_record(ident, path):
    one = result(ident, path)
    reading = authority.classify(one, requirement="task")
    assessment = {"outcome": "defect_detected", "evidence_status": "observed_by_g6",
        "requirements": [{"id": "task", "status": "passed_on_stated_checks", "investigation_lift": {},
                          "investigation_evidence": [one]}],
        "completion": {"open_questions": [reading], "demonstrated": [{"requirement": "task", "checks": []}],
            "defects_reproduced": {"stated_and_repository_checks": [{"code": authority.INCOMPLETE,
                "provenance": "investigator", "requirements": ["task"], "check": path, "reproduction": one}]}}}
    assessment["requirements"][0]["investigation_lift"] = {"reason": "investigator"}
    original = copy.deepcopy(assessment)
    for text in [str(patch_report._findings(assessment)), str(patch_report._shown(assessment)),
                 str(patch_report._decide(assessment)), defaults.repair_evidence(assessment)]:
        assert "omitted" in text
        assert ident not in text if ident != "rule" else path not in text
    assert assessment == original


@pytest.mark.parametrize("ident,note", [("ghp_", "could not inspect ghp_" + "a" * 24),
                                        ("a", "wall-clock limit")])
def test_notes_mask_whole_before_omission_and_preserve_stock_reasons(ident, note):
    one = result(ident, "tests/two  spaces/test_rule.py")
    report = inv.InvestigationReport(results=[one], not_reached=[note], stop_reason="wall-clock limit")
    original = report.model_dump(mode="json")
    token = loop._STOP_INVESTIGATION.set({"report": report})
    try:
        texts = [loop._reproduction_prefix(), report.markdown(), str(patch_report._investigated(original))]
    finally:
        loop._STOP_INVESTIGATION.reset(token)
    for text in texts:
        assert "a" * 24 not in text
        assert "wall-clock limit" in text if ident == "a" else True
    assert report.model_dump(mode="json") == original


@pytest.mark.parametrize("path", ["tests/one space/test_rule.py", "tests/plain/test_rule.py",
                                 "tests/" + "x" * 101 + "/test_rule.py"])
def test_each_runnable_command_preserves_one_operational_argument(path):
    one = result(path=path)
    assessment = {"outcome": "defect_detected", "completion": {"defects_reproduced": {
        "stated_and_repository_checks": [{"code": authority.INCOMPLETE, "provenance": "investigator",
                                         "reproduction": one}]}}}
    reply = defaults.repair_evidence(assessment).split("Reproduce: ", 1)[1]
    report = "\n".join(patch_report._investigated({"results": [one]}))
    command = report.split("Reproduce: `", 1)[1].split("`", 1)[0]
    assert shlex.split(reply) == shlex.split(command) == ["python", "-m", "pytest", path]


@pytest.mark.parametrize("path,reason", [("tests/two  spaces/test_rule.py", "display"),
    ("tests/ghp_" + "a" * 24 + "/test_rule.py", "masking")])
def test_omission_reason_is_specific_at_every_aggregate(path, reason):
    report = inv.InvestigationReport(results=[result(path=path)])
    token = loop._STOP_INVESTIGATION.set({"report": report})
    try:
        data = json.loads(loop._reproduction_prefix().split("\n", 2)[2])
    finally:
        loop._STOP_INVESTIGATION.reset(token)
    for text in [" ".join(data["results_dropped_reasons"]), report.markdown(),
                 str(patch_report._investigated(report.model_dump(mode="json")))]:
        assert reason in text
        if reason == "display":
            assert "masking" not in text.split("results omitted:")[-1]


def test_warning_summary_projects_reading_without_rewriting_evidence(tmp_path):
    one = result(path="tests/two  spaces/test_rule.py")
    reading = authority.classify(one, requirement="task")
    original = copy.deepcopy(reading)
    reply = patch_review._reply(SimpleNamespace(repo=tmp_path, base_commit="base", files=()), [],
        [{"stage": "evidence", "code": reading["code"], "detail": reading["detail"]}], [], [], [], [], {}, {}, [],
        "a" * 64, "", None, 0, issuer_inputs={"investigation": [reading], "check_sha": {}, "written": lambda _: False})
    assert "omitted" in reply["warning_card"]["message"]
    assert "rule: base failed" not in reply["warning_card"]["message"]
    assert reply["assessment"]["completion"]["investigation"] == [original]
    assert reading == original


@pytest.mark.parametrize("delay", [0, 5, 20])
def test_installation_gap_is_charged_or_send_is_declined(tmp_path, monkeypatch, delay):
    now, sent = [100.0], []
    monkeypatch.setattr(inv.time, "monotonic", lambda: now[0])

    class Caller:
        value = 600

        @property
        def timeout(self):
            return self.value

        @timeout.setter
        def timeout(self, value):
            self.value = value
            if value != 600:
                now[0] += delay

        def complete(self, *args):
            assert component_process._WINDOW.get().deadline <= 130
            sent.append(now[0] + self.timeout)
            return '{"probes": []}'

    caller = Caller()
    request = SimpleNamespace(prompt=lambda: "offline", repo=tmp_path, issue="rule", instruction="plan",
                              seconds=30, deadline=130.0, workspace=tmp_path)
    session = inv.CompletionSession(caller, "codex")
    session.run(request)
    assert all(end <= 130 for end in sent)
    assert caller.timeout == 600
    if not sent:
        assert any("not sent" in note for note in session.timeout_not_enforced)


@pytest.mark.parametrize("getter", ["timeout", "inner"])
def test_expiry_after_any_discovery_getter_prevents_next_getter(monkeypatch, getter):
    now, reads = [100.0], []
    monkeypatch.setattr(inv.time, "monotonic", lambda: now[0])

    class Leaf:
        @property
        def timeout(self):
            reads.append("leaf timeout")
            return 600

    class Caller:
        @property
        def timeout(self):
            if getter == "timeout":
                now[0] = 105
            return 600

        @property
        def inner(self):
            reads.append(now[0])
            now[0] = 105
            return Leaf()

    with pytest.raises(inv._RoundRefused, match="time"):
        with inv.CompletionSession(Caller(), "codex")._round_timeouts(5, deadline=105):
            pytest.fail("expired discovery reached send")
    assert reads == ([] if getter == "timeout" else [100.0])


def test_retry_critic_is_not_sent_after_run_spends_ceiling(tmp_path, monkeypatch):
    now, sends = [100.0], []
    monkeypatch.setattr(loop, "_clock", lambda: now[0])
    monkeypatch.setattr(loop.repo_tests, "diff_read", lambda *a: SimpleNamespace(text="diff"))

    def critic(*args, **kwargs):
        sends.append(kwargs.get("deadline"))
        folder = args[4]
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "test_critic.py").write_text("# offline", encoding="utf-8")
        return dict(verdict="defect", rule="rule", why="why", test="test", error="")

    def run(*args, **kwargs):
        now[0] = 130
        return loop.ProbeRun(None, {}, {}, "unavailable")

    monkeypatch.setattr(loop, "run_critic", critic)
    monkeypatch.setattr(loop, "run_set", run)
    reviews = []
    loop.review_round(SimpleNamespace(repo=tmp_path), "rule", object(),
        SimpleNamespace(critic="system", sources=()), tmp_path, reviews, deadline=130)
    assert sends == [130]
    assert "time" in reviews[-1]["error"]


@pytest.mark.parametrize("delay,timeout,expected", [(0, 600, [(100.0, 30.0)]), (30, 600, []), (0, 7, [(100.0, 7)])])
def test_actual_critic_send_checks_ceiling_after_pack(tmp_path, monkeypatch, delay, timeout, expected):
    now, sends = [100.0], []
    monkeypatch.setattr(loop, "_clock", lambda: now[0])
    monkeypatch.setattr(inv.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(loop, "_shown", lambda *a: SimpleNamespace(masked="diff"))
    monkeypatch.setattr(loop, "_pack", lambda *a: "pack")

    def pack(*a):
        now[0] += delay
        return "pack", False

    monkeypatch.setattr(loop, "_masked_pack", pack)
    monkeypatch.setattr(loop.consent, "guard", lambda caller: caller)
    monkeypatch.setattr(loop.cloud, "repository_source", lambda *a: "repository")

    class Caller:
        def complete(self, *args):
            assert component_process._WINDOW.get().deadline <= 130
            sends.append((now[0], self.timeout))
            return "offline malformed reply"

    caller = Caller()
    caller.timeout = timeout
    said = loop.run_critic(SimpleNamespace(repo=tmp_path, sources=()), "rule", caller, "system", tmp_path,
                           patch=SimpleNamespace(text="diff"), deadline=130)
    assert sends == expected
    if delay:
        assert "time" in said["error"]
    assert caller.timeout == timeout


@pytest.mark.parametrize("mode", ["ignores", "raises"])
def test_deadline_declines_an_uninstallable_timeout(tmp_path, monkeypatch, mode):
    monkeypatch.setattr(inv.time, "monotonic", lambda: 100.0)
    sends = []

    class Caller:
        @property
        def timeout(self):
            return 600

        @timeout.setter
        def timeout(self, value):
            if mode == "raises":
                raise ValueError("offline setter refusal")

        def complete(self, *args):
            sends.append(self.timeout)
            return '{"probes": []}'

    session = inv.CompletionSession(Caller(), "codex")
    session.run(SimpleNamespace(prompt=lambda: "offline", repo=tmp_path, issue="rule", instruction="plan",
        seconds=30, deadline=130.0, workspace=tmp_path))
    assert sends == []
    assert any("not sent" in note for note in session.timeout_not_enforced)


@pytest.mark.parametrize("reason", ["wall-clock limit", "run budget", "round limit", "unknown author family",
    "no investigator of another family is available", "refused round reply", "refused workspace edits",
    "no new probes", "session failed (RuntimeError)", "investigation unavailable (ValueError)"])
def test_short_id_reference_omits_whole_note_and_preserves_stock_stop(reason):
    one = result("a", "tests/two  spaces/test_rule.py")
    note = "Could not read prefixasuffix: stopped."
    assert loop._reproduction_text(note, [one]) == loop._reproduction_omission_text([one])
    assert loop._reproduction_text(reason, [one]) == reason


def test_enforceable_outer_timeout_does_not_hide_unenforceable_sender(monkeypatch):
    monkeypatch.setattr(inv.time, "monotonic", lambda: 100.0)

    class Sender:
        @property
        def timeout(self):
            return 600

    session = inv.CompletionSession(SimpleNamespace(timeout=600, inner=Sender()), "codex")
    with session._round_timeouts(30, deadline=130) as allowed:
        assert not allowed
    assert "Investigator time limit was not enforceable at caller level 1" in session.timeout_not_enforced
