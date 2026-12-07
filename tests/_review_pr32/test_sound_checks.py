# Review 1 of PR #32: what was checked and found sound (every test here passes on the commit under review).
from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest


def test_a_probe_s_text_is_never_executed_in_g6_s_own_process(kit):
    marker = kit.tmp_path / "ran-in-g6.txt"
    source = f"open({str(marker)!r}, 'w').close()\nraise SystemExit('ran in G6')\n"
    report, _ = kit.investigate([kit.write_round([kit.probe()], {"symptom": source})], max_rounds=1)
    assert len(kit.runs) == 2 and not marker.exists()            # handed to the runner as text, twice, and no more
    assert kit.runs[0][2] == source and kit.runs[1][2] == source


def test_size_and_count_limits_hold_at_their_edges(kit):
    mod = kit.mod
    exact = "#" * (mod.MAX_SOURCE_BYTES - 1) + "\n"
    over = "#" * mod.MAX_SOURCE_BYTES + "\n"
    report, _ = kit.investigate([kit.write_round([kit.probe("exact"), kit.probe("over")], {"exact": exact, "over": over})],
                                max_rounds=1)
    assert [r["probe"]["id"] for r in report.results] == ["exact"]
    assert any("byte limit" in r["reason"] for r in report.refused)


def test_a_manifest_over_its_byte_or_record_limit_is_refused_whole(kit):
    mod = kit.mod
    many = [kit.probe(f"p{i}") for i in range(mod.MAX_PROBES + 1)]
    report, _ = kit.investigate([kit.write_round([many[0]], manifest=many)])
    assert not kit.runs and "bounded array" in report.refused[0]["reason"]
    kit.runs.clear()
    big = [{**kit.probe(), "target": "t" * mod.MAX_MANIFEST_BYTES}]
    report, _ = kit.investigate([kit.write_round([kit.probe()], manifest=big)])
    assert not kit.runs and "byte limit" in report.refused[0]["reason"]


def test_rounds_runs_and_requests_never_pass_the_budget(kit):
    endless = [kit.write_round([kit.probe(f"a{i}"), kit.probe(f"b{i}"), kit.probe(f"c{i}")]) for i in range(50)]
    report, session = kit.investigate(endless, max_rounds=4, max_runs=9)
    assert len(session.requests) <= 4 and report.rounds == len(session.requests)
    assert report.runs_used == len(kit.runs) == 8 and report.stop_reason == "run budget"
    assert all(timeout <= 30 for *_, timeout in kit.runs)


def test_each_observation_goes_to_its_own_probe_and_side(kit):
    answers = {("tests/test_one.py", True): "failed", ("tests/test_one.py", False): "passed",
               ("tests/test_two.py", True): "passed", ("tests/test_two.py", False): "failed"}
    # LEAD NOTE 2026-11-30 (R-F04): the same four answers, each as a report the runner could write; the bare
    # record this line returned is one the codebase's reader calls unknown. The assertions below are unchanged.
    kit.run = lambda placed, at_base: kit.runner_report(placed + "::test_probe", answers[placed, at_base])
    sources = {"one": "def test_probe():\n    assert 1\n", "two": "def test_probe():\n    assert 2\n"}
    report, _ = kit.investigate([kit.write_round([kit.probe("one"), kit.probe("two", "variant")], sources)], max_rounds=1)
    assert [(r["probe"]["id"], r["base"], r["patch"]) for r in report.results] == [
        ("one", "failed", "passed"), ("two", "passed", "failed")]
    assert [(placed, at_base, source) for placed, at_base, source, _ in kit.runs] == [
        ("tests/test_one.py", True, sources["one"]), ("tests/test_one.py", False, sources["one"]),
        ("tests/test_two.py", True, sources["two"]), ("tests/test_two.py", False, sources["two"])]


def test_two_investigations_in_one_process_share_nothing(kit):
    first, _ = kit.investigate([kit.write_round([kit.probe()]), kit.write_round([])])
    second, session = kit.investigate([kit.write_round([kit.probe()]), kit.write_round([])])
    assert len(first.results) == len(second.results) == 1 and not second.refused      # the same id and path again
    assert session.requests[0].results == [] and session.requests[0].refused == []
    assert first.families is not second.families and first.results is not second.results


def test_each_round_gets_a_new_workspace_and_a_copy_of_the_results_it_cannot_change(kit):
    seen = []

    def second(request):
        seen.append((request.workspace, sorted(p.name for p in (request.workspace / "tests").iterdir())))
        request.results[0]["base"] = "passed"                    # a session's own edit of what it was shown
        request.results.clear()
        return {"outcome": "verified", "stop_reason": "all good", "quotes_verified": True}

    report, session = kit.investigate([kit.write_round([kit.probe()]), second])
    assert seen[0][0] != session.requests[0].workspace and seen[0][1] == []           # earlier probes are not there
    assert report.results[0]["base"] == "failed" and report.stop_reason == "no new probes"
    assert "verified" not in json.dumps(report.model_dump(mode="json")).replace("quotes_verified", "")


def test_edits_of_the_copies_and_files_outside_tests_end_the_investigation_unrun(kit):
    def write(request):
        kit.write_round([kit.probe()])(request)
        (request.workspace / "patch" / "tests" / "conftest.py").write_text("x = 1\n", encoding="utf-8")
    report, _ = kit.investigate([write, kit.write_round([kit.probe("later")])])
    assert not kit.runs and report.stop_reason == "refused workspace edits" and report.rounds == 1

    def delete(request):
        kit.write_round([kit.probe()])(request)
        (request.workspace / "base" / "calc.py").unlink()
    report, _ = kit.investigate([delete])
    assert not kit.runs and report.stop_reason == "refused workspace edits"


def test_a_scripted_investigation_reads_no_key_file(kit, monkeypatch):
    from g6.core import keys

    def forbidden(*args, **kwargs):
        raise AssertionError("the key file was read")

    for name in ("read", "get"):
        monkeypatch.setattr(keys, name, forbidden)
    report, _ = kit.investigate([kit.write_round([kit.probe()]), kit.write_round([])])
    assert len(report.results) == 1


def test_importing_the_module_and_building_the_factories_opens_no_key_file(tmp_path):
    code = (
        "import sys\n"
        "seen = []\n"
        "def hook(event, args):\n"
        "    if event == 'open' and str(args[0]).replace('\\\\', '/').lower().endswith('/.env'):\n"
        "        seen.append(str(args[0]))\n"
        "sys.addaudithook(hook)\n"
        "from g6.harness import investigator as mod\n"
        # LEAD NOTE 2026-11-30 (D-2, option B): the Codex session is not in this change, so the child process
        # registers and builds the Claude factory only. The audit of opened files and every assertion below
        # are unchanged.
        "mod.SessionFactory({'claude': mod.claude_factory})\n"
        "mod.claude_factory()\n"
        "print('OPENED', seen)\n")
    home = tmp_path / "home"
    home.mkdir()
    (home / ".env").write_text("FIXTURE_ONLY=1\n", encoding="utf-8")
    env = {**os.environ, "G6_HOME": str(home), "PYTHONDONTWRITEBYTECODE": "1"}
    done = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr[-600:]
    assert done.stdout.strip().endswith("OPENED []"), done.stdout


@pytest.mark.parametrize("author,expected", [("claude", "codex"), ("claude_code", "codex"), ("anthropic", "codex"),
                                             ("codex", "claude"), ("openai", "claude"), ("", "claude")])
def test_the_other_family_is_chosen_for_each_spelling_the_module_knows(kit, author, expected):
    mod = kit.mod
    factory = mod.SessionFactory({"claude": lambda: mod.ScriptedSession([kit.write_round([])]),
                                  "codex": lambda: mod.ScriptedSession([kit.write_round([])])})
    report = mod.investigate(kit.change, {"issue": kit.ISSUE, "author_family": author}, session_factory=factory,
                             budget=mod.InvestigationBudget())
    assert report.families["investigators"] == [expected]


def test_only_the_two_sign_in_families_can_be_registered(kit):
    with pytest.raises(ValueError):
        kit.mod.SessionFactory({"gemini": lambda: None})
    with pytest.raises(ValueError):
        kit.mod.SessionFactory({}).choose("")
