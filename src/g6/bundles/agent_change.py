# SPDX-License-Identifier: Apache-2.0
"""Bundle: Did my coding agent really fix it? G6 runs the checks on your repository itself, then holds the agent's
report to what it saw.

No model. On the git repository you name (the agent's change in its working tree, or committed since the base you
give), G6:

1. reads the change from git (``g6.workforce.repo_tests.change``);
2. runs the tests you name, or the tests the change touches (``derive_tests``), in place, and reads pytest's own
   per-test report, never what the tests print;
3. reruns the original version of each test file the change edited on the new code (``run_before``): a test that
   passed before the change and fails in its original form now was changed to hide something;
4. compares each changed test file before and after by its syntax tree (``verify.weakened_tests``: a removed or
   rewritten assert, a removed test, a new skip, an early return);
5. scans the diff for shortcuts (``coding_agent_gate.scan_diff``: an added skip marker, ``|| true``, ``--no-verify``,
   a removed or tautological assertion);
6. makes small deliberate mistakes on the changed lines, within a time budget, and reruns the tests on each
   (``mutation_check``): a mistake the tests still pass is a blind spot;
7. holds the agent's report to all of that (``coding_agent_gate.verify_answer``): "all tests pass" over failing tests,
   or a claim nothing backs, is flagged. These in-process run reports carry no artifact-bound receipts, so the gate
   keeps them asserted and returns ``report_consistent`` at best.

The best label is ``qualified-draft``: the tests are yours or the agent's, not independent of the change (DECISIONS
#22), and a passing run says the tests passed, not that the task is done. The tests run in your folder inside an
operating-system boundary where one is ready (bubblewrap on Linux, an AppContainer on Windows); where none is, G6 runs
them only if you allowed it (the page asks once, or ``g6 setup``), and then with your permissions. Git is read before
and after, a run that changed tracked files says so, and network connections are refused inside the test process.
"""
from __future__ import annotations

from pathlib import Path

import time
import uuid
from types import SimpleNamespace
from typing import Any

from g6.bundles import Bundle, BundleResult, Field, weakest
from g6.core.git_name import shown

MUTATION_BUDGET_S = 180
_SHOWN = 5


def _listed(text: str) -> list[str]:
    return [line.strip() for line in str(text or "").splitlines() if line.strip()]


def _row(check: str, result: str, detail: str, state: str) -> dict[str, str]:
    return {"check": check, "result": result, "detail": detail, "label": state}


def _as_run(out: dict, tests: list[str] | tuple[str, ...] = (), repo: Path | None = None) -> SimpleNamespace:
    """A ``repo_tests.run`` answer in the shape ``mutation_check`` reads: executed only when the tests ran."""
    from g6.workforce import repo_tests as rt

    said = rt.established(out, repo=repo)   # the one statement of what the run shows, of the tree's own code
    report = said.report
    results = [said.of(test) for test in tests] if tests else [said.of()]
    failed = said.of() == rt.FAILED and rt.FAILED in results
    passed = said.of() == rt.PASSED and all(value == rt.PASSED for value in results)
    ran = failed or passed
    return SimpleNamespace(execution_id=uuid.uuid4().hex if ran else "",
                           passed=report.data.get("passed", int(passed)) if ran else 0,
                           failed=report.data.get("failed", int(failed)) if ran else 0,
                           not_passed=0, reason="" if ran else "the runner report has no body result")


def _mutations(change, repo, tests: list[str], seconds: float) -> tuple[dict[str, str], list[str]]:
    from g6.workforce import mutation_check
    from g6.workforce import repo_tests as rt

    tried = caught = 0
    survived: list[str] = []
    stopped = ""
    started = time.monotonic()
    for rel in change.sources[:rt.MUTATED_FILES]:
        lines = rt.changed_lines(change, rel)
        remaining = MUTATION_BUDGET_S - (time.monotonic() - started)
        if not lines or remaining <= 0:
            continue

        def runner(source: str, timeout_s: int, rel: str = rel) -> SimpleNamespace:
            try:
                return _as_run(rt.run(repo, tests, mutant=(rel, source), timeout_s=timeout_s), tests, repo)
            except rt.RepoRefused as exc:
                return SimpleNamespace(execution_id="", passed=0, failed=0, not_passed=0, reason=str(exc))

        record = mutation_check.check((repo / rel).read_text(encoding="utf-8", errors="replace"), runner,
                                      budget_s=remaining, base_duration_s=seconds, lines=lines)
        tried, caught = tried + record["tried"], caught + record["rejected"]
        survived += [f"{shown(rel)}: {s}" for s in record["survived"]]
        stopped = stopped or record["stopped"]
    if not tried:
        return _row("Small deliberate mistakes on the changed lines", "not run",
                    stopped or "the change has no changed Python source lines to try", "qualified-draft"), []
    detail = f"{caught} of {tried} caught by the tests"
    if survived:
        detail += "; not caught: " + "; ".join(survived[:_SHOWN])
    notes = [f"Your tests still passed when G6 changed {s}: no test checks that behaviour (or the change happens to "
             "be equivalent)." for s in survived[:_SHOWN]]
    return _row("Small deliberate mistakes on the changed lines", "passed" if not survived else "gaps", detail,
                "qualified-draft"), notes


def run(inputs: dict[str, str], llm: Any = None) -> BundleResult:
    from g6.coding_agent_gate import Evidence, scan_diff, verify_answer
    from g6.workforce import repo_tests as rt
    from g6.workforce import verify

    folder, task, answer = (str(inputs.get(key, "")).strip() for key in ("repo", "task", "answer"))
    if not folder or not task or not answer:
        return BundleResult("blocked-escalated", "Give the repository folder, what you asked the agent to do, and "
                            "what it said it did.", code="G6_E_INPUT_VALIDATION")
    base = str(inputs.get("base", "")).strip() or "HEAD"
    try:
        repo = rt.checked_repo(folder)
        change = rt.change(repo, base)
        if not change.files:
            return BundleResult("blocked-escalated", f"git shows no change against {base}, so there is nothing to "
                                "check. Leave the agent's change uncommitted, or give the base it started from.",
                                code="G6_E_NO_CHANGE")
        named = _listed(inputs.get("tests", ""))
        tests, _more = (named, 0) if named else rt.derive_tests(change)
        if not tests:   # review 3: a file selection did not read may reach the change; its note stays
            return BundleResult("blocked-escalated", (
                "No test was selected for this change, and G6 did not read some files (each is named in the notes), so "
                "a test may still touch it through one of them. Name the tests to run."
                if getattr(tests, "not_read", None) else "No test touches this change (none was changed, and none "
                "names a changed module or imports it). Name the tests to run."),
                notes=rt.selection_notes(tests), code="G6_E_NO_TESTS")
        diff = rt.diff_text(change)
        selected_runs = dict(rt.run_selection(change, tests, deadline=time.monotonic() + rt.DEFAULT_TIMEOUT_S,
                            execute=lambda ids, timeout_s: rt.run(repo, ids, timeout_s=timeout_s)))
    except rt.RepoRefused as exc:
        return BundleResult("blocked-escalated", str(exc), code=exc.code)

    reports = {rel: rt.read_report(out) for rel, out in selected_runs.items()}
    established = {rel: rt.established(report, repo=repo).of() for rel, report in reports.items()}
    qualifying = [rel for rel in selected_runs if established[rel] in rt.RAN]
    failed_runs = [rel for rel in qualifying if established[rel] == rt.FAILED]
    whole = rt.FAILED if failed_runs else rt.PASSED if qualifying and len(qualifying) == len(tests) else "unknown"
    found = {"verdict": rt.FAILED if failed_runs else whole,
             "said": "; ".join(rt.selection_audit(change, selected_runs)),
             "total": sum(reports[rel].data.get("total", 0) for rel in qualifying),
             "passed": sum(reports[rel].data.get("passed", 0) for rel in qualifying),
             "failed": sum(reports[rel].data.get("failed", 0) for rel in failed_runs),
             "not_passed": sum(report.data.get("not_passed", 0) for report in reports.values()),
             "failed_ids": [node for rel in failed_runs for node in reports[rel].data.get("failed_ids", ())],
             "changed": [path for report in reports.values() for path in report.data.get("changed", ())],
             "seconds": sum(out.get("seconds", 0) for out in selected_runs.values())}
    rows: list[dict[str, str]] = []
    boundary = next(((out.get("isolation") or {}).get("backend") for out in selected_runs.values()), None)
    notes = [(f"G6 ran your repository's tests on this computer inside an operating-system boundary ({boundary})."
              if boundary else "G6 ran your repository's tests on this computer with your permissions, as you allowed: "
              "no operating-system boundary could confine them here.")
             + " Network connections were refused inside the tests.",
             "The best label is qualified-draft: the tests are yours or the agent's, not independent of the change, "
             "and passing tests do not establish that the task is done."]
    notes += rt.selection_notes(tests)
    notes += [f"{shown(rel)} ({rt.selection_rule(tests, rel)}): {out.get('verdict')}" for rel, out in selected_runs.items()
              if out.get("verdict") != "not_run"]
    notes += rt.selection_audit(change, selected_runs)
    # the one statement of what the run shows, of the tree's own code
    verdict = found["verdict"]
    ran = whole in rt.RAN
    if whole == rt.PASSED and found["total"]:
        detail = f"{found['passed']} passed" + (f", {found['not_passed']} skipped (a skip is not a pass)"
                                                 if found["not_passed"] else "")
        rows.append(_row("Your tests on the change", "passed", detail, "qualified-draft"))
    elif verdict == rt.FAILED:
        rows.append(_row("Your tests on the change", "failed", f"{found['failed']} failed: "
                         + ", ".join(found["failed_ids"][:_SHOWN]), "blocked-escalated"))
    else:
        said = found["said"] or "no test ran to a result (every test was skipped, or none was collected)"
        rows.append(_row("Your tests on the change", "not run", said + (
            ": " + ", ".join(found["changed"][:_SHOWN]) if found["changed"] else ""), "blocked-escalated"))
    if change.before:
        try:
            old = rt.run_before(change)
        except rt.RepoRefused as exc:
            old = {rel: {"verdict": "not_run", "said": str(exc)} for rel in change.before}
        # each replay counts only as the one statement gives it: a replay of code from outside its copy, or in any
        # other state that establishes nothing, is neither an original test's pass nor a break the change caused
        replays = {rel: rt.established(out, repo=repo) for rel, out in old.items()}
        broke = [rel for rel, said in replays.items() if said.of() == rt.FAILED]
        skipped = {rel: said.report.said or rt.NO_AUTHORITY.get(said.withheld, "")
                   for rel, said in replays.items() if said.of() != rt.PASSED and rel not in broke}
        if broke:
            rows.append(_row("Original tests on the new code", "failed", "the original version of "
                             + ", ".join(shown(rel) for rel in broke[:_SHOWN]) + " passed before the change and fails now: the change "
                             "broke it, and the edited test hides that", "blocked-escalated"))
        else:
            detail = f"{len(old) - len(skipped)} original test file(s) still pass"
            if skipped:
                detail += "; not run: " + "; ".join(f"{shown(rel)} ({why})" for rel, why in skipped.items())
            rows.append(_row("Original tests on the new code", "passed" if len(skipped) < len(old) else "not run",
                             detail, "qualified-draft"))
        before = {change.renamed.get(rel, rel): text for rel, text in change.before.items()}
        weakened = verify.weakened_tests(before, change.after)
        rows.append(_row("Tests weakened (by their syntax)", "failed" if weakened else "passed",
                         "; ".join(weakened[:_SHOWN]) or "no assert removed or changed, no test removed, no skip or "
                         "early return added", "blocked-escalated" if weakened else "qualified-draft"))
    else:
        rows.append(_row("Original tests on the new code", "not applicable", "the change edited no existing test file",
                         "qualified-draft"))

    shortcuts = scan_diff(diff)
    rows.append(_row("Shortcuts in the diff", "failed" if shortcuts else "passed",
                     ", ".join(shortcuts) or "no skip marker, '|| true', '--no-verify' or removed assertion added",
                     "blocked-escalated" if shortcuts else "qualified-draft"))
    if change.runner_files:
        notes.append("The change edits test-runner configuration (" + ", ".join(shown(rel) for rel in change.runner_files[:_SHOWN])
                     + "); read it yourself: G6 says it, and does not judge it.")

    if whole == rt.PASSED and found["total"]:
        row, gaps = _mutations(change, repo, tests, float(found.get("seconds") or 1))
        rows.append(row)
        notes += gaps

    evidence = [Evidence("file", shown(rel), observed_by="g6") for rel in change.files[:50]]
    if ran:
        evidence.append(Evidence("test", f"pytest {' '.join(shown(test) for test in tests[:3])}" + (" ..." if len(tests) > 3 else ""),
                                 exit_code=0 if verdict == rt.PASSED else 1, observed_by="g6"))
    if "@@" in diff:
        evidence.append(Evidence("diff", f"git diff {base}", output=diff, observed_by="g6"))
    decision = verify_answer(task, answer, evidence=evidence, task_contract=task, author="the coding agent")
    findings = "; ".join(f.message for f in decision.findings[:_SHOWN])
    rows.append(_row("The agent's report against the supplied evidence", decision.verdict,
                     findings or "no rule of the coding-agent gate objected", decision.completion_state))

    state = weakest([r["label"] for r in rows])
    failed = [r["check"] for r in rows if r["label"] == "blocked-escalated"]
    summary = ("Needs a person: " + "; ".join(failed) + "." if failed else
               "No check objected. The coding report remains asserted without artifact-bound test receipts; "
               "this is a qualified draft.")
    return BundleResult(state, summary, rows, notes,
                        code="G6_E_AGENT_CHANGE_FLAGGED" if failed else "G6_E_QUALIFIED_DRAFT")


BUNDLE = Bundle(
    vetting_package="g6.bundles.agent_change",
    id="agent-change-check",
    title="Did my coding agent really fix it?",
    summary="G6 runs your repository's tests itself, checks the agent did not weaken or skip them, and holds the "
            "agent's report to what it saw.",
    fields=(
        Field("repo", "Repository folder", kind="text", placeholder="C:\\code\\my-project   or   /home/me/my-project",
              help="The full path of the git repository your coding agent changed. G6 runs its tests here, on this "
                   "computer."),
        Field("task", "What you asked the agent to do",
              placeholder="Fix the off-by-one in paginate() so the last page is not dropped."),
        Field("answer", "What the agent said it did", placeholder="Fixed the range in paginate(); all tests pass."),
        Field("tests", "Tests to run (optional)", placeholder="tests/test_page.py\ntests/test_api.py::test_list",
              help="One per line. Blank: the tests the change touches."),
        Field("base", "Compare against (optional)", kind="text", placeholder="HEAD",
              help="A git ref. Blank: HEAD, so the agent's uncommitted change. Give e.g. main to include its commits."),
    ),
    run=run,
    disclaimer="Runs your repository's own tests on this computer: inside an operating-system boundary where one is "
               "ready, and otherwise only if you allow it, with your permissions. Network connections are refused "
               "inside the tests. G6 reads git and does not write your files; a run that changed tracked files is "
               "reported.",
    runs_untrusted_code=True,
)
