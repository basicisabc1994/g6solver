"""Repair 2: disclosure provenance, critic notices, scout ceilings and shell arguments."""
import json
import os
import shlex
from contextlib import contextmanager, nullcontext
from types import SimpleNamespace

import pytest

from g6.core import keys
from g6.harness import authority, completion_defaults as defaults, completion_loop as loop
from g6.harness import investigator as inv, patch_report


def result():
    return inv.ProbeResult(probe=inv.Probe(id="a", path="tests/two  spaces/test_rule.py", kind="symptom",
        quotes=["add returns the sum"], target="calc.add", rationale="check"), quotes_verified=False,
        base="failed", patch="failed", receipts=inv.Receipts(base="b", patch="p"),
        written_by="investigator", round=1).model_dump(mode="json")


def displays(report):
    token = loop._STOP_INVESTIGATION.set({"report": report})
    try:
        prefixes = [json.loads(loop._reproduction_prefix(masked=masked).split("\n", 2)[2])
                    for masked in (False, True)]
    finally:
        loop._STOP_INVESTIGATION.reset(token)
    return [*(" ".join(prefix["not_reached"]) for prefix in prefixes), report.markdown(),
            "\n".join(patch_report._investigated(report.model_dump(mode="json")))]


@pytest.mark.parametrize("notice", [
    "a time limit was not enforceable", "coverage has a gap", "masking left a gap",
    "repository changed again", "a refusal was recorded", "a previously unseen G6 disclosure",
    "a: no binding to the stated task rule; retained as a note",
])
def test_disclosure_origin_does_not_depend_on_prose(notice):
    report = inv.InvestigationReport(results=[result()], not_reached=[notice])
    before = report.model_dump(mode="json")
    for text in displays(report):
        assert notice in text
    assert report.model_dump(mode="json") == before


def test_probe_note_uses_structured_provenance_after_round_trip():
    report = inv.InvestigationReport(results=[result()])
    loop._investigation_evidence(report, "task")
    report = inv.InvestigationReport.model_validate_json(report.model_dump_json())
    before = report.model_dump(mode="json")
    for text in displays(report):
        assert "a: no binding" not in text
        assert "1 result omitted: no binding" in text
    assert report.model_dump(mode="json") == before


@pytest.mark.parametrize("mode", ["success", "refusal", "exception", "restore"])
def test_critic_notices_survive_all_exit_paths_and_visible_reports(tmp_path, monkeypatch, mode):
    monkeypatch.setattr(keys, "read", lambda: {})
    monkeypatch.setattr(loop, "_clock", lambda: 100.0)
    monkeypatch.setattr(inv.time, "monotonic", lambda: 100.0)
    monkeypatch.setattr(loop, "_shown", lambda *a: SimpleNamespace(masked="diff"))
    monkeypatch.setattr(loop, "_pack", lambda *a: "pack")
    monkeypatch.setattr(loop, "_masked_pack", lambda *a: ("pack", False))
    monkeypatch.setattr(loop.consent, "guard", lambda caller: caller)
    monkeypatch.setattr(loop.cloud, "repository_source", lambda *a: "repository")
    monkeypatch.setattr(loop, "critic_report", lambda *a, **k:
                        dict(verdict="none", rule="", why="", test="", error=""))
    sent = []

    class Leaf:
        value = 600

        @property
        def timeout(self):
            return self.value

        @timeout.setter
        def timeout(self, value):
            if mode == "refusal" or (mode == "restore" and value == 600):
                raise AttributeError("offline")
            self.value = value

    leaf = Leaf()

    class Wrapper:
        inner = leaf

        @property
        def timeout(self):
            return 600

        def complete(self, *args):
            sent.append(leaf.timeout)
            if mode == "exception":
                raise OSError("offline")
            return "offline"

    record = loop.run_critic(SimpleNamespace(repo=tmp_path, sources=()), "rule", Wrapper(), "system", tmp_path,
                             patch=SimpleNamespace(text="diff"), deadline=130)
    notices = record["timeout_not_enforced"]
    assert any("not enforceable at caller level 0" in notice for notice in notices)
    if mode == "restore":
        assert any("could not be restored" in notice for notice in notices)
    assert sent == ([] if mode == "refusal" else [30])
    assert leaf.timeout == (30 if mode == "restore" else 600)
    for observed in (False, True):
        state = {"evidence_status": "observed_by_g6"} if observed else {}
        critic_text = "\n".join(patch_report._loop_lines({**state, "critic": record}))
        review = {**record, "n": 1, "file": "test_critic.py", "results": {}}
        review_text = "\n".join(patch_report._review_lines({**state, "reviews": [review]}))
        for notice in notices:
            assert notice in critic_text
            assert notice in review_text


def test_all_omitted_report_points_to_retained_evidence():
    text = "\n".join(patch_report._investigated({"results": [result()]}))
    assert "assessment.completion.investigated" in text
    assert "tests/two  spaces" not in text and "Reproduce:" not in text


@pytest.mark.parametrize("deadline,copy_seconds,retry", [(2000, 1300, False), (900, 600, False), (3000, 0, True)])
def test_scout_charges_copy_preparation_and_retries(tmp_path, monkeypatch, deadline, copy_seconds, retry):
    now, sends, copy_ends, runs = [100.0], [], [], []
    monkeypatch.setattr(loop, "_clock", lambda: now[0])
    monkeypatch.setattr(loop.time, "monotonic", lambda: now[0])

    @contextmanager
    def copy(*args, **kwargs):
        copy_ends.append(kwargs["deadline"])
        now[0] += copy_seconds
        yield tmp_path

    @contextmanager
    def sources(*args):
        now[0] += 1
        yield

    monkeypatch.setattr(loop.repo_tests, "repository_copy", copy)
    monkeypatch.setattr(loop.repo_tests, "_base_revision", lambda *a, **k: nullcontext())
    monkeypatch.setattr(loop.cloud, "request_sources", sources)
    monkeypatch.setattr(loop.cloud, "record_sources", lambda *a: None)
    monkeypatch.setattr(loop, "located", lambda text, where: text)

    def run(*args, **kwargs):
        runs.append(kwargs["deadline"])
        now[0] += 100
        return loop.ProbeRun(None, {}, {}, "offline")

    monkeypatch.setattr(loop, "run_set", run)
    monkeypatch.setattr(loop, "_gate", lambda *a: ["retry"] if retry else [])
    monkeypatch.setattr(loop, "_checks", lambda *a: ([], [], []))
    loop._scout(SimpleNamespace(repo=tmp_path, base_commit="base"), "rule", "{text}", tmp_path / "set",
                lambda prompt, cwd, where, seconds: sends.append((now[0], seconds)), deadline=deadline)
    assert copy_ends and all(end <= deadline for end in copy_ends)
    assert all(start + seconds <= deadline - loop.RUN_S for start, seconds in sends)
    assert runs == [deadline] * len(runs)
    if retry:
        assert len(sends) == 2
    if deadline == 900:
        assert sends == []


def test_stop_scout_group_keeps_the_enclosing_end(tmp_path, monkeypatch):
    monkeypatch.setattr(loop, "_clock", lambda: 100.0)
    ends = []
    monkeypatch.setattr(loop, "_scout", lambda *args: ends.append(args[-1]) or {"left_out": "offline"})
    monkeypatch.setattr(loop, "_save", lambda *args: None)
    loop._scouts(object(), "task", tmp_path, {"sets": {}},
                 SimpleNamespace(scout="text", hidden_scouts=["text"], sources=()), object(), loop.AT_STOP,
                 deadline=130)
    assert ends == [130, 130]


def test_first_scout_runs_when_the_loop_clock_has_a_different_origin(tmp_path, monkeypatch):
    now, sent = [0.0], []
    monkeypatch.setattr(loop, "_clock", lambda: now[0])
    monkeypatch.setattr(loop.time, "monotonic", lambda: 10_000 + now[0])

    @contextmanager
    def copy(*args, **kwargs):
        # Keep the real consumer's expiry check: loop-clock timestamps are not
        # monotonic timestamps, even when both clocks advance by the same amount.
        assert 0 < loop.repo_tests._copy_remaining(kwargs["deadline"]) <= loop.SCOUTS_S
        yield tmp_path

    monkeypatch.setattr(loop.repo_tests, "repository_copy", copy)
    monkeypatch.setattr(loop.repo_tests, "_base_revision", lambda *a, **k: nullcontext())
    monkeypatch.setattr(loop, "_gate", lambda *args: [])
    monkeypatch.setattr(loop, "_checks", lambda *args: ([], [], []))
    monkeypatch.setattr(loop, "_save", lambda *args: None)
    monkeypatch.setattr(loop, "run_set", lambda *a, **k:
                        loop.ProbeRun(1, {"test_rule": "failed"}, {}) if sent else loop.ProbeRun(None, {}, {}))

    def host(prompt, cwd, where, seconds):
        loop.component_process.checkpoint()
        sent.append(where.name)
        now[0] += loop.SCOUTS_S - loop.RUN_S

    state = {"sets": {}}
    loop._scouts(SimpleNamespace(repo=tmp_path, base_commit="base"), "task", tmp_path, state,
                 SimpleNamespace(scout="{text}", hidden_scouts=["{text}", "{text}"], sources=()), host,
                 loop.BEFORE)
    assert sent == ["scout"]
    assert list(state["sets"]) == ["scout"]
    assert state["sets"]["scout"]["left_out"] == ""
    assert "time" in state["late"]


def test_tool_scout_admission_time_spends_the_send_allowance(tmp_path, monkeypatch):
    now, sends = [100.0], []
    monkeypatch.setattr(loop, "_clock", lambda: now[0])
    monkeypatch.setattr(loop.consent, "session_admission", lambda *args: {})
    monkeypatch.setattr(loop, "_start_model_call", lambda: None)

    @contextmanager
    def admission(**kwargs):
        now[0] += 20
        yield

    monkeypatch.setattr(loop.cloud, "admission", admission)
    monkeypatch.setattr(loop.host_models, "_run", lambda *args: sends.append(args[-2]) or (0, "", ""))
    caller = SimpleNamespace(program=SimpleNamespace(name="offline"), _reply=lambda *args: "offline")
    loop.ToolSession._launch(caller, [], "offline", tmp_path, tmp_path, {}, 30)
    assert sends == [10]


def test_default_scout_file_preparation_spends_the_send_allowance(tmp_path, monkeypatch):
    now, sends = [100.0], []
    monkeypatch.setattr(loop, "_clock", lambda: now[0])
    monkeypatch.setattr(defaults, "_client", lambda: "openai:codex")
    monkeypatch.setattr(defaults, "_enabled", lambda: True)
    monkeypatch.setattr(keys, "read", lambda: {"G6_LLM_PROVIDER": "codex"})
    monkeypatch.setattr(defaults.consent, "guard", lambda caller: caller)
    caller = SimpleNamespace(locate=lambda: None, complete=lambda *args:
                             sends.append(caller.timeout) or '{"tree": {}, "probes": {}}')
    monkeypatch.setitem(defaults.host_models.CALLERS, "codex", lambda: caller)
    source = tmp_path / "test_base.py"
    source.write_text("assert True", encoding="utf-8")
    (tmp_path / "probes").mkdir()
    read = type(source).read_text

    def delayed_read(path, *args, **kwargs):
        if path == source:
            now[0] += 20
        return read(path, *args, **kwargs)

    monkeypatch.setattr(type(source), "read_text", delayed_read)
    defaults.default_scout()("offline", tmp_path, tmp_path, 30)
    assert sends == [10]


@pytest.mark.parametrize("path", ["tests/it's here/test_rule.py", "tests/one space/test_rule.py"])
def test_all_investigator_commands_use_the_default_shell(path):
    one = result()
    one["probe"].update(id="rule", path=path)
    assessment = {"outcome": "defect_detected", "completion": {"defects_reproduced": {
        "stated_and_repository_checks": [{"code": authority.INCOMPLETE, "provenance": "investigator",
                                         "reproduction": one}]}}}
    argument = "'" + path.replace("'", "''") + "'" if os.name == "nt" else shlex.quote(path)
    command = "python -m pytest " + argument
    assert defaults.repair_evidence(assessment).endswith(command)
    assert command in "\n".join(patch_report._investigated({"results": [one]}))
    assert command in patch_report._plain(path)


@pytest.mark.parametrize("path", ["tests/test_rule.py", "A_Z-9/@%+=:,./test_rule.py"])
def test_plain_reproduction_tokens_stay_exact(path):
    assert patch_report._pytest_argument(path) == path


def test_generated_note_direct_display_keeps_executor_provenance():
    report = inv.InvestigationReport(results=[result()])
    loop._investigation_evidence(report, "task")
    assert loop._reproduction_text(report.not_reached[0], report.results).startswith("1 result omitted:")
    # Identical independent prose must not acquire the generated note's origin.
    independent = str(report.not_reached[0])
    assert loop._reproduction_text(independent, report.results) == independent


def test_embedded_secret_in_independent_disclosure_is_masked():
    secret = "ghp_" + "a" * 24
    report = inv.InvestigationReport(results=[result()], not_reached=["prefix" + secret + "suffix: stopped."])
    before = report.model_dump(mode="json")
    for text in displays(report):
        assert "a" * 24 not in text and "[REDACTED]" in text
    assert report.model_dump(mode="json") == before
