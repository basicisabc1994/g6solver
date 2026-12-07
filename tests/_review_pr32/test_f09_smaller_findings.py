# Review 1 of PR #32: the smaller findings, each with its control beside it.
from __future__ import annotations

import os

import pytest

from g6.core.errors import ISOLATION_UNAVAILABLE
from g6.core.llm import LLMError
from g6.workforce import repo_tests


# --- F09: a factory that fails raises out of ``investigate``; a session that fails the same way is reported ------------

def test_finding_a_factory_that_fails_gives_a_report_not_an_exception(kit):
    mod = kit.mod
    # LEAD NOTE 2026-11-30 (D-2, option B): the Codex session is not in this change, so the factory that fails is a
    # stand-in that raises the error the Codex factory raised for a bad model name. What the test asserts of a
    # factory that fails is unchanged.
    def failing():
        raise LLMError("G6_E_LLM_BAD_MODEL: 'not a model name' is not a model name the program can be given")

    factory = mod.SessionFactory({"codex": failing})
    try:
        report = mod.investigate(kit.change, kit.ISSUE, session_factory=factory, budget=mod.InvestigationBudget())
    except LLMError as exc:
        pytest.fail(f"investigate raised out of its caller: LLMError: {str(exc)[:80]}")
    assert report.stop_reason and not report.results


def test_control_the_same_failure_inside_a_session_is_reported(kit):
    mod = kit.mod
    factory = mod.SessionFactory({"claude": lambda: mod.claude_factory("not a model name")})
    report = mod.investigate(kit.change, kit.ISSUE, session_factory=factory, budget=mod.InvestigationBudget())
    # LEAD NOTE 2026-11-30 (D-6, option A): a stop reason keeps the exception's stable code after its class, as
    # this review's finding F15 asks, and never its other text. The rest of this test is unchanged.
    assert report.stop_reason == "session failed (LLMError): G6_E_LLM_BAD_MODEL" and not report.results


# --- F10: the inventory counts both copies against the caps of one copy ------------------------------------------------

def many_files(kit):
    for index in range(6):
        (kit.root / f"module_{index}.py").write_text("x = 1\n", encoding="utf-8")
    return 6 + 2 + 1          # with calc.py, tests/test_existing.py and the tests folder: 9 entries in one copy


def test_finding_a_repository_inside_the_copy_caps_can_be_investigated(kit, monkeypatch):
    entries = many_files(kit)
    monkeypatch.setattr(repo_tests, "COPY_MAX_FILES", entries + 3)      # one copy is inside the cap
    report, session = kit.investigate([kit.write_round([])])
    assert report.rounds == 1, report.stop_reason


def test_control_with_room_for_both_copies_the_round_is_asked(kit, monkeypatch):
    entries = many_files(kit)
    monkeypatch.setattr(repo_tests, "COPY_MAX_FILES", 2 * entries + 10)
    report, session = kit.investigate([kit.write_round([])])
    assert report.rounds == 1 and report.stop_reason == "no new probes"


# --- F11: a run refused for want of confinement is counted as a G6 run -------------------------------------------------

def refusing(kit):
    def refuse(placed, at_base):
        raise repo_tests.RepoRefused(ISOLATION_UNAVAILABLE, "no backend confines this run")
    kit.run = refuse


def test_finding_a_run_refused_for_want_of_confinement_is_not_counted_as_a_run(kit):
    refusing(kit)
    report, _ = kit.investigate([kit.write_round([kit.probe()])])
    assert report.runs_used == 0, (report.runs_used, report.markdown().splitlines()[0])


def test_control_a_refused_confinement_leaves_both_sides_not_run_and_ends_the_investigation(kit):
    refusing(kit)
    report, session = kit.investigate([kit.write_round([kit.probe(), kit.probe("kept", "kept")]),
                                       kit.write_round([kit.probe("later")])])
    assert len(kit.runs) == 1 and len(session.requests) == 1          # no second attempt, no second round
    assert [(r["base"], r["patch"]) for r in report.results] == [("not_run", "not_run")]
    assert report.results[0]["receipts"] == {"base": None, "patch": None}
    assert report.stop_reason.startswith("investigation unavailable (RepoRefused)")
    assert "could not reproduce" in report.not_reached


# --- F12: one file run as two probes under two spellings (Windows and other case-insensitive file systems) -------------

@pytest.mark.skipif(os.name != "nt", reason="the two spellings name two files where names are case-sensitive")
def test_finding_one_file_is_not_run_as_two_probes_under_two_spellings(kit):
    one = kit.probe("alpha")
    two = {**kit.probe("beta", "kept"), "path": "tests/test_ALPHA.py"}
    report, _ = kit.investigate([kit.write_round([one], manifest=[one, two])])
    assert len(report.results) <= 1, [(r["probe"]["id"], r["probe"]["kind"], r["probe"]["path"]) for r in report.results]


def test_control_the_same_spelling_twice_runs_neither(kit):
    one = kit.probe("alpha")
    two = {**kit.probe("beta", "kept"), "path": one["path"]}
    report, _ = kit.investigate([kit.write_round([one], manifest=[one, two])])
    assert not report.results and not kit.runs and len(report.refused) == 2


# --- F13: a one-character quote counts as a verified verbatim rule quote -----------------------------------------------

@pytest.mark.parametrize("quote", [".", "a", "of"])
def test_finding_a_fragment_is_not_a_verified_rule_quote(kit, quote):
    report, _ = kit.investigate([kit.write_round([kit.probe("variant_one", "variant", quotes=[quote])])], max_rounds=1)
    assert report.results[0]["quotes_verified"] is False, report.not_reached


def test_control_a_sentence_of_the_issue_is_verified_and_another_text_is_not(kit):
    report, _ = kit.investigate([kit.write_round([kit.probe("one", "variant"),
                                                 kit.probe("two", "variant", quotes=["sum of floats"])])], max_rounds=1)
    assert [r["quotes_verified"] for r in report.results] == [True, False]


# --- F14: an author family in a spelling the module does not know silently gets its own family as investigator ---------

def both_families(kit):
    mod = kit.mod
    return mod.SessionFactory({"claude": lambda: mod.ScriptedSession([kit.write_round([])]),
                               "codex": lambda: mod.ScriptedSession([kit.write_round([])])})


@pytest.mark.parametrize("author", ["Claude", "claude-code", "Claude Code", "anthropic:claude_code", "CLAUDE_CODE"])
def test_finding_an_unknown_spelling_of_the_author_s_family_is_not_given_its_own_family(kit, author):
    mod = kit.mod
    try:
        report = mod.investigate(kit.change, {"issue": kit.ISSUE, "author_family": author},
                                 session_factory=both_families(kit), budget=mod.InvestigationBudget())
    except ValueError:
        return                                      # refusing a family it cannot place would also close this
    assert report.families["investigators"] != ["claude"], report.families


def test_control_the_spelling_the_module_knows_gets_the_other_family(kit):
    mod = kit.mod
    report = mod.investigate(kit.change, {"issue": kit.ISSUE, "author_family": "claude_code"},
                             session_factory=both_families(kit), budget=mod.InvestigationBudget())
    assert report.families == {"author": "claude", "investigators": ["codex"]}


# --- F15: a failed session is reported by its exception's class alone: the stable G6_E_* code is dropped ---------------

def failing(kit, message):
    def fail(request):
        raise LLMError(message)
    return kit.investigate([fail])[0]


@pytest.mark.parametrize("code", ["G6_E_CLOUD_CONSENT_REQUIRED", "G6_E_LLM_DISABLED", "G6_E_OUTSIDE_PROGRAM_MISSING"])
def test_finding_a_failed_session_keeps_its_stable_error_code(kit, code):
    report = failing(kit, f"{code}: words that may hold a path, which the report is right to leave out")
    assert code in report.stop_reason, report.stop_reason


def test_control_a_failed_session_s_free_text_stays_out_of_the_report(kit):
    report = failing(kit, "G6_E_LLM_HOST_FAILED: codex exited 1: C:\\Users\\person\\secret.txt")
    # LEAD NOTE 2026-11-30 (D-6, option A): the stable code stays and the free text still does not; the check
    # that the path is absent from the report is unchanged.
    assert report.stop_reason == "session failed (LLMError): G6_E_LLM_HOST_FAILED" \
        and "person" not in report.markdown()
    assert report.rounds == 1 and not report.results
