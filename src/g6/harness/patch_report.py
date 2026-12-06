# SPDX-License-Identifier: Apache-2.0
"""The readable report of a patch review (``assessment.report``): Markdown a coding agent shows the person verbatim.

``render`` is a pure function of an assessment's other fields: it decides nothing, and no decided field depends on it.
At most ``MAX_LINES`` lines, in this order:

1. one headline: the outcome in plain words, its code, "qualified draft", and "merging needs your separate approval"
   (no score, certificate or count of checks);
2. the reproduced findings, integrity first: what weakened the tests or their configuration, then each failed check
   with its requirement, the repository's plain command that reproduces it (G6's exact, isolating one is named by its
   field), and whether a base run shows it passes there; then the unconfirmed findings of proposed or compiled checks;
3. what is not established, each with its reason and what would settle it; then what was demonstrated on the stated
   checks, with "fails at the base commit, passes on the patch" where the base run shows a requirement's checks
   exercise the change (with the findings and what is not established, the review contract and its evidence); a
   check that could not run at the base commit is never said to fail there;
4. what the person decides: at most 3 questions, the unknowns G6 counts neither for nor against the patch, and
   merging;
5. how this was decided, one line per step: proposed, tested (with the proposed checks and template instances, each
   with its result; none of them passes a requirement), gate, approve;
6. the standing note: the specification may be incomplete; then what was not checked (``assessment.not_checked``).

Where the assessment carries the evidence issuer's statements (``assessment.requirement_evidence``), each requirement's
line in parts 2 and 3 also says the evidence kind of its checks and how the issuer, the one rule that decides a
requirement's status, reads it: checked, refuted, conflicting, or not counted yet and why. Model results and proposed
checks are never among them: they stay in the Tested step, where none passes a requirement.

Where the review enforced cases the person confirmed (``assessment.confirmed_expectations``, G6 0.3 slice 3), a part
of its own follows what was demonstrated: each case, the option the person chose and its outcome, the scope, who
answered (recorded as given, not authenticated), its check's result on the patch and the issuer's statement, at most
``CONFIRMED_SHOWN`` of them and a header (so at most ``CONFIRMED_SHOWN`` + 2 lines beyond ``MAX_LINES``). No model
result is among them. A case that fails is a reproduced finding too. Without that field the report is as it was.

The Stop review appends bounded advisory sections after the existing report: the change map's callers and siblings
(at most eight lines including the heading), test adequacy, the Stop proposer's skips, and old-vs-new observations.
They add no authority to a result; a limit or a part that did not run is disclosed with its reason.

A list cut at its room ends with "and N more" and names the field that holds the rest. Text the repository or the
caller wrote (node ids, paths, requirement text, messages, commands) is generally shown inside fenced code spans.

Known limit (wire-clarity review 3, finding #1): caller values can still format the report through legacy plain-text
fields. This attribution-only 1.0 port does not establish a typed Markdown boundary or close that finding.
Observation labels describe report provenance only; they grant no gate or evidence-issuer authority."""
from __future__ import annotations

import re

from g6.core.git_name import shown
from g6.harness.report_input import observation_records

MAX_LINES = 41
#: The third part the reports of V9's arm 3 must keep (the registered protocol's amendment A5).
STANDING_NOTE = ("The task's specification may be incomplete: G6 checked the requirements as they were stated and "
                 "cannot rule out something they leave out.")
OUTCOMES = {"defect_detected": "A defect was found", "supported_within_scope": "Supported within its stated scope",
            "insufficient_evidence": "Not enough evidence", "test_integrity_compromised": "Test integrity is in doubt"}
RULES = {"test_integrity_compromised": "a sign that the tests, their configuration or a run cannot be trusted comes "
                                       "before every other finding",
         "defect_detected": "a stated check, or a test of the changed code that passes at the base commit, failed; or "
                            "the patch adds an import a stated contract forbids",
         "insufficient_evidence": "something needed to support the patch is missing",
         "supported_within_scope": "every requirement passed a stated check the patch did not write, and no "
                                   "other problem was found"}
INTEGRITY = {"test_weakened": "a test or a test helper was weakened",
             "runner_configuration_changed": "the test runner's configuration changed",
             "ignored_file_can_change_tests": "a file git ignores could change the tests",
             "changed_file_can_change_tests": "a file the patch adds or changes could change what the tests load",
             "run_not_trusted": "a test run's result cannot be believed",
             "repository_changed_during_review": "the working tree changed during the review",
             "gate_shortcut": "the diff of the tests takes a shortcut"}
FAILED = {"check_failed": "A stated check failed", "derived_test_regressed": "A test of the changed code fails",
          "forbidden_dependency_added": "The patch adds an import a stated contract forbids",
          "confirmed_expectation_failed": "A case the person confirmed fails"}
#: G6 0.3, slice 3: what the person confirmed, shown in its own part when the review enforced any, at most this many.
CONFIRMED_SHOWN = 3
CONFIRMED_RESULT = {"passed": "its check passes on the patch", "failed": "its check fails on the patch",
                    "not_run": "its check was not run on the patch"}
UNCONFIRMED = {"counterexample": "A proposed check found a counterexample, not confirmed",
               "unconfirmed_failure": "A proposed check fails on the patch, not confirmed"}
BUDGET = {"findings": 10, "missing": 5, "shown": 3, "decide": 5}
#: The review's runs and skips by plain names (no internal tier names in the report).
RUNS = {"stated checks and extra tests": "the stated checks",
        "tests that touch the changed modules": "tests that touch the changed code",
        "stated checks at the base commit": "the stated checks at the base commit",
        "mutation and old-against-new probes": "deeper checks"}
#: Where the exact command G6 ran is, beside the repository's plain one.
EXACT = ("G6 ran it with its own isolating options; the exact command is in "
         "`assessment.completion.defects_reproduced` (`reproduction.command`)")
#: A proposed check's or template instance's result, in the Tested step (the owner's pilot, 2026-10-30).
#: A structural instance's results (forbidden_dependency.v1) are words too; one against a stated contract can decide
#: the outcome, so the step says only that none of these passes a requirement (the fresh review of these fixes).
PROPOSED = {"not_refuted": "not refuted", "counterexample": "found a counterexample",
            "unconfirmed_failure": "fails on the patch", "fails_on_base_too": "fails at the base commit too",
            "behaviour_changed": "behaves differently from the base commit (a question, not a finding)",
            "check_error": "could not be judged", "refused": "refused", "failed": "failed", "passed": "passed",
            "vacuous": "vacuous", "not_established": "not established"}
#: Reviewer B's B6: the caution a proposed or compiled check's reproduction carries, said on its line too.
CAUTION = "Read it before you run it, or run it in a container."
#: What the person does about git-ignored files the tests could load (worked examples, W3b), under that finding.
IGNORED_TO_DO = ("  - What to do: these files are untracked and git-ignored, yet the tests could load them (one named "
                 "like a module in the repository could replace it), so G6 cannot rule that out. If they belong to the "
                 "project, commit them before the change under review; otherwise remove them or move them out of the "
                 "repository; then review again. Each is named once in `assessment.next_actions`.")
TO_DO = frozenset({"ignored_file_can_change_tests"})
#: A file of a reviewer's test that ran, and nothing failed, but a case that failed before has not passed by its own id.
NOT_PASSED = "ran, but a case that failed has not passed"
#: A file of a reviewer's test with a case the operating system refused: unknown, so the file neither passes nor fails.
NOT_JUDGED = "ran, but a case could not be judged"
#: How a run of the review-until-clean loop ended, in the reply and at the head of the report, and what each label says.
ENDINGS = {"clean": "a review of this patch found no case that fails at the parent and still fails on the patch",
           "fixed": "each case that failed at the parent and on the patch now passes, and a fresh review found no such case",
           "contested": "a reviewer's case fails at the parent and on the patch, and the agent left the code as it was",
           "open": "a reviewer's case that failed at the parent and on the patch has not been shown to pass",
           "untested": "no reviewer loop came to a result on this patch; a model-free review is reported on its own"}
#: What the review-until-clean loop's report says of itself, every time (the worked examples' arm K).
LOOP_LIMITS = ("- This loop has been measured on seven training bugs only.",
               "- A review that reproduces nothing is not evidence the work is right, only that this reviewer found no failure "
               "it could show.",
               "- An open finding is a reviewer's case that failed at the parent and on the patch. On the training bugs, "
               "under the earlier rule (a failure on the patch alone), an open finding did not always mean a wrong patch.",
               "- It differs from what was measured: the reviewer here reads a text pack and has no tools, and each step "
               "replays the rounds before it.",
               "- A model wrote these tests, so none of them passes a requirement.")


#: The one table from the evidence issuer's codes (``assessment.requirement_evidence.requirements[].codes``, which
#: ``g6.harness.requirement_evidence.codes`` reads from the issuer's structured fields) to G6's words for why it does
#: not count a requirement yet. The first row whose code the requirement has is said: a failure or a result that is
#: none comes before why a pass did not count.
NOT_COUNTED = (("advisory_check_failed", "a run of its check failed, and nothing showed the check passes on code "
                                         "known to be right, so the failure is a caveat, not a refutation"),
               ("check_result_unknown", "a run of its check gave no result"),
               ("self_authored", "the patch's author wrote the check"),
               ("frozen_after_artifact", "the check is new with the patch"),
               ("evidence_kind", "no check of a kind that can count ran"),
               ("formal_without_certificate", "a formal check names no digest of what it decided"),
               ("no_negative_control", "no run showed the check can fail"),
               ("control_not_generated_by_g6", "its negative control is not one G6 made"),
               ("control_not_killed", "its negative control was not caught by the check"),
               ("control_for_other_code", "its negative control was run against other code of the check"),
               ("control_before_freeze", "its negative control came before the check was fixed"),
               ("not_in_ledger", "a record is not in G6's ledger"))


def _issuer(assessment: dict, requirement: object, form: str = "; {}") -> str:
    """The evidence issuer's reading of ``requirement``, with its checks' evidence kinds, as a clause in ``form`` (by
    default one that ends a line); "" when the assessment carries none."""
    evidence = assessment.get("requirement_evidence") or {}
    if evidence.get("refused_by_issuer"):   # never silence: the issuer counted nothing, and says why in the field
        return form.format("the evidence issuer refused the review's inputs, so it counts nothing "
                           f"({code('assessment.requirement_evidence')})")
    found = next((s for s in evidence.get("requirements") or [] if s.get("requirement") == requirement), None)
    if found is None:
        return ""
    kinds = sorted({str(kind) for kind in (found.get("kinds") or {}).values() if kind})
    shown = ", ".join(code(kind, 40) for kind in kinds) or "none it can count"
    if found.get("checked"):
        said = "checked"
    elif found.get("support") and found.get("refute"):
        said = "conflicting evidence, one check for it and one against"
    elif found.get("refute"):
        said = "refuted by " + ", ".join(code(c, 40) for c in found.get("refuted_by") or [])
    elif found.get("not_counted"):   # G6's own words for what the review ran, from requirement_evidence
        said = "not counted: " + str(found["not_counted"])
    elif not kinds and (found.get("kinds") or {}):   # each check was refused before the issuer saw it
        said = (f"not counted: the evidence mapping refused each of its checks for a part it lacks "
                f"({code('assessment.requirement_evidence.refused')})")
    else:   # the issuer's own codes, never the text of its gap or of a check's name
        given = found.get("codes")
        held = frozenset(str(one) for one in given) if isinstance(given, list) else frozenset()
        said = "not counted yet: " + next((why for key, why in NOT_COUNTED if key in held), "no check G6 can count ran")
    return form.format(f"evidence {shown}, and the evidence issuer: {said}")


def _pytest_argument(node: object) -> str:
    """One exact argument for the platform's default shell."""
    import os
    import shlex

    value = str(node)
    if re.fullmatch(r"[A-Za-z0-9_@%+=:,./-]+", value):
        return value
    if os.name == "nt":
        return "'" + re.sub("['\u2018\u2019\u201a\u201b]", lambda match: match[0] * 2, value) + "'"
    return shlex.quote(value)


def _plain(node: object) -> str:
    """The repository's plain command for ``node``: its own pytest, with none of G6's isolating options."""
    return code(f"python -m pytest {_pytest_argument(node)}", None)


def _words(text: str) -> str:
    """G6's own wording of a run or a skip, with its internal tier names put plainly."""
    for old, new in (("tier 1 found", "the stated checks found"), ("tier 2 found", "the tests of the changed code "
                                                                                    "found"),
                     ("tier 1", "the stated checks"), ("tier 2", "the tests of the changed code"),
                     ("tier 3 not run: ", ""), ("tier 3", "deeper checks")):
        text = text.replace(old, new)
    return text


def _at_base(assessment: dict, runs: list[dict] | None = None) -> dict[str, str]:
    """Each stated check's own observation at the base commit, from the review's run there (empty when none ran), read
    by the review's one rule (``patch_review.at_base_observations``; review 4's finding 1): a set-up or teardown error
    there is no failure of the check, so it never shows the check exercises the change."""
    from g6.harness.patch_review import at_base_observations   # the one rule; patch_review imports this module lazily

    if runs is None:
        runs = (assessment.get("scope") or {}).get("checks_run") or []
    return at_base_observations([run for run in runs if _observed(assessment, run)])


def _observed(assessment: dict, item: dict | None = None) -> bool:
    """Only the schema's observation positions attribute a report, never arbitrary nested flags."""
    inherited = (assessment.get("scope") or {}).get("evidence_status", assessment.get("evidence_status"))
    if item is not None:
        return item.get("evidence_status", inherited) == "observed_by_g6"
    return inherited == "observed_by_g6" and all(
        one.get("evidence_status", inherited) == "observed_by_g6" for one in observation_records(assessment))


_INERT = re.compile(r"(?:[A-Za-z0-9 ,.;:'()/?%-]|(?<=[A-Za-z0-9])_(?=[A-Za-z0-9]))+\Z")


def _inert(value: object) -> str:
    """Keep historical plain words and exact ints; fence other input values."""
    if type(value) is int:
        return str(value)
    if isinstance(value, str) and value == value.strip() and _INERT.match(value):
        return value
    return code(value)


def _assertion(item: dict) -> str:
    verdict = item.get("verdict", item.get("result"))
    if verdict in ("failed", "fail", "crashed", "timed_out", "run_inconsistent"):
        return f"the agent reports {code(verdict)}; G6 did not run it"
    passed = item.get("passed")
    if passed is not None or verdict in ("pass", "passed"):
        count = str(passed) if type(passed) is int else "an unspecified number"
        return f"the agent reports {count} passed; G6 did not run it"
    return f"the agent reports {code(item.get('verdict', item.get('result', 'a result')))}; G6 did not run it"


def _code_text(value: object, limit: int | None = 140) -> str:
    """The exact ordinary code-span text, shared with lossless identifier admission."""
    text = " ".join((shown(value) if isinstance(value, str) else str(value)).split())
    text = "".join(ch if ch.isprintable() else "?" for ch in text) or "(empty)"
    return text[:limit - 3] + "..." if limit is not None and len(text) > limit else text


def code(value: object, limit: int | None = 140, *, literal: bool = False, confirmed: bool = False) -> str:
    """``value`` as one inert code span: on one line, cut at ``limit`` characters, fenced by more backticks than any
    run inside it (padded where it begins or ends with one), so nothing in it is read as Markdown or HTML."""
    from g6.harness.behaviour_question import caller_text

    if literal or confirmed:
        text = caller_text(value, literal=literal) or "(empty)"
        if limit is not None and len(text) > limit:
            text = text[:limit - 3] + "..."
    else:
        text = _code_text(value, limit)
    fence = "`" * (max((len(run) for run in re.findall(r"`+", text)), default=0) + 1)
    pad = " " if text[0] == "`" or text[-1] == "`" else ""
    return f"{fence}{pad}{text}{pad}{fence}"


def _cut(items: list[list[str]], room: int, field: str) -> list[str]:
    """Each item's lines while they fit in ``room`` lines, and "and N more" naming ``field`` for the rest."""
    lines: list[str] = []
    for index, item in enumerate(items):
        left = len(items) - index
        if len(lines) + len(item) > room - (1 if left > 1 else 0):
            lines.append(f"- and {left} more ({code(field)})")
            break
        lines += item
    return lines


def _headline(assessment: dict) -> str:
    outcome = assessment.get("outcome") or "unknown"
    if outcome == "test_integrity_compromised":
        first = next((r["code"] for r in assessment.get("reasons", []) if r.get("stage") == "integrity"), "")
        plain = ("Tests or their configuration were weakened" if first in (
            "test_weakened", "runner_configuration_changed", "gate_shortcut") else "Test integrity is in doubt")
    else:
        plain = OUTCOMES.get(outcome, "The review gave no outcome")
    if outcome == "supported_within_scope" and not _observed(assessment):
        plain = "Agent-reported support; G6 did not run it"
    return f"**{plain}** ({outcome}). Qualified draft: merging needs your separate approval."


def _investigator_text(value: str, record: dict | None = None) -> str:
    """Display copy only: omit a lossy record whole, otherwise mask the complete original value."""
    from g6.harness.completion_loop import _model_display, _reproduction_omission_text

    return _reproduction_omission_text([record]) or _model_display(value) if record else _model_display(value)


def _findings(assessment: dict) -> list[list[str]]:
    from functools import partial

    completion = assessment.get("completion") or {}
    defects = completion.get("defects_reproduced") or {}
    items = [[f"- **Test integrity: {INTEGRITY.get(r['code'], 'the tests cannot be trusted')}** ({_inert(r['code'])}): "
              f"{code(_words(str(r.get('detail', ''))))}", *([IGNORED_TO_DO] if r["code"] in TO_DO else [])]
             for r in assessment.get("reasons", []) if r.get("stage") == "integrity"]
    for found in defects.get("stated_and_repository_checks", []):
        if found.get("provenance") == "investigator":
            from g6.harness.completion_loop import _reproduction_omission_text

            omission = _reproduction_omission_text([found.get("reproduction") or {}])
            if omission:
                items.append(["- " + omission + "."])
                continue
        show = partial(code, confirmed=found.get('code') == 'confirmed_expectation_failed')
        requirements = ", ".join(show(r) + _issuer(assessment, r, " ({})") for r in found.get("requirements", [])
                                 ) or "no stated requirement"
        reproduction = found.get("reproduction") or {}
        head = (f"- **{FAILED.get(found.get('code'), 'A check failed')}** ({_inert(found.get('code'))}) for {requirements}: "
                f"{show(found.get('check', ''))}")
        if found.get("provenance") == "investigator":
            head = (f"- **Investigator probe failed** ({code(found.get('code'))}) for "
                    f"{', '.join(code(_investigator_text(r)) for r in found.get('requirements', []))}: "
                    f"{code(reproduction['probe']['path'], 120)}")
            receipts = reproduction.get("receipts") or {}
            how = (f"  - Reproduce: investigator probe {code(reproduction['probe']['path'], 120)}; "
                   f"base {code(reproduction.get('base', ''))} (receipt {code(receipts.get('base', ''))}); "
                   f"patch {code(reproduction.get('patch', ''))} (receipt {code(receipts.get('patch', ''))}); "
                   "the probe's text is not in this reply.")
            if not _observed(assessment, found):
                how = f"  - {_assertion(found)}; reported reproduction: {code(how.strip(), None)}"
        elif not _observed(assessment, found):
            how = f"  - {_assertion(found)}; reported reproduction: {code(reproduction.get('node', found.get('check', '')))}."
            if reproduction.get("kind") == "static":
                first = (reproduction.get("imports") or [{}])[0]
                how += (f" Reported import: {code(first.get('file', ''))} line {code(first.get('line', '?'))} "
                        f"holds {code(first.get('text', ''))}"
                        f"; reported base files: {code('the base commit\'s files have no such import')}"
                        + (f"; reported linter: {code(reproduction['command'])}" if reproduction.get("command") else "")
                        + ".")
            elif found.get("code") == "confirmed_expectation_failed":
                how += (f" Reported file: {code(reproduction.get('file', ''), 80)}; reported compiler origin: "
                        f"{code('example.v1')} and the person's answer. Execution caution: {code(CAUTION)}")
            else:
                base = ("passes at the base commit, fails on the patch" if found.get("code") == "derived_test_regressed"
                        else "not run at the base commit")
                how += f" reported result at the base commit: {code(base)}."
        elif reproduction.get("kind") == "static":
            imports = reproduction.get("imports") or [{}]
            first = imports[0]
            how = (f"  - Read from the files, no code runs: {code(first.get('file', ''))} line {_inert(first.get('line', '?'))} "
                   f"holds {code(first.get('text', ''))}; the base commit's files have no such import"
                   + (f"; the repository's own linter: {code(reproduction['command'])}" if reproduction.get("command")
                      else ""))
        elif found.get("code") == "confirmed_expectation_failed":
            how = (f"  - Reproduce: write its text (in {show('assessment.completion.defects_reproduced')}) to "
                   f"{show(reproduction.get('file', ''), 80)}, then {_plain(reproduction.get('node', ''))}. G6 "
                   f"compiled it from example.v1 and the person's answer. {EXACT}. {CAUTION}")
        else:
            base = ("passes at the base commit, fails on the patch" if found.get("code") == "derived_test_regressed"
                    else "not run at the base commit")
            how = f"  - Reproduce: {_plain(reproduction.get('node', found.get('check', '')))}; {base}. {EXACT}."
        items.append([head, how])
    for found in defects.get("proposed_checks", []):
        reproduction = found.get("reproduction") or {}
        head = (f"- **{UNCONFIRMED.get(found.get('result'), 'A proposed check found a difference, not confirmed')}** "
                f"({_inert(found.get('code'))}) for {code(found.get('requirement', ''))}: {code(found.get('check', ''))}")
        if not _observed(assessment, found):
            items.append([head, f"  - {_assertion(found)}; reported reproduction: {code(reproduction.get('node', ''))}. "
                          f"Reported file: {code(reproduction.get('file', ''), 80)}; reported result at the base commit: "
                          f"{code(reproduction.get('at_base', 'not run'), 80)}. "
                          f"The check is code someone other than G6 wrote. Execution caution: {code(CAUTION)}"])
            continue
        if found.get("result") == "counterexample":
            base = "passes at the base commit, fails on the patch"
        elif str(reproduction.get("at_base", "not run")).startswith("not run"):
            base = "not run at the base commit"
        else:
            base = f"at the base commit: {code(reproduction.get('at_base', ''), 80)}"
        how = (f"  - Reproduce: write its text (in {code('assessment.completion.defects_reproduced.proposed_checks')}) "
               f"to {code(reproduction.get('file', ''), 80)}, then {_plain(reproduction.get('node', ''))}; {base}. "
               f"{EXACT}. The check is code someone other than G6 wrote: {CAUTION}")
        items.append([head, how])
    return [[item[0] + " Not labelled by you.", *item[1:]] if item else [] for item in items]


def _missing(assessment: dict) -> list[list[str]]:
    from g6.harness.environment_failure import DETAIL

    environment = [[f"- **Environment:** {DETAIL}; {code(r.get('detail', ''), 500)}"]
                   for r in assessment.get("reasons", []) if r.get("code") == "environment"]
    return environment + [[f"- {code(item.get('requirement', ''), 40)} {code(item.get('text', ''), 80)}: "
             f"{code(_words(str(item.get('reason', ''))), 120)}; to settle it: {code(item.get('settle_by', ''), 140)}"
             + _issuer(assessment, item.get("requirement"))]
            for item in (assessment.get("completion") or {}).get("not_established", [])]


def _shown(assessment: dict) -> list[list[str]]:
    """Each requirement passed on its stated checks; one whose every check fails at the base commit and passes on the
    patch says so, as it shows the checks exercise the change (for a requirement that keeps behaviour, a failure at
    the base keeps its own meaning and is not shown as that)."""
    base = _at_base(assessment)
    items = []
    for item in (assessment.get("completion") or {}).get("demonstrated", []):
        checks = item.get("checks", [])
        line = f"- {code(item.get('requirement', ''), 40)} on " + ", ".join(code(c, 80) for c in checks)
        req = next((r for r in assessment.get("requirements", []) if r.get("id") == item.get("requirement")), {})
        if req.get("status") == "passed_on_stated_checks" and req.get("investigation_lift"):
            from g6.harness.completion_loop import _displayable_reproductions, _reproduction_omission_text

            records = req["investigation_evidence"]
            kept, omitted = _displayable_reproductions(records)
            line += "; rests on investigator probe " + ", ".join(code(r["probe"]["path"], 120) for r in kept)
            if omitted:
                line += "; " + _reproduction_omission_text(records)
            if not _observed(assessment, item):
                line += ": " + _assertion(item)
        elif not _observed(assessment, item):
            line += ": " + _assertion(item)
        elif item.get("kind") != "preserve" and checks and all(base.get(c) in ("failed", "timed_out") for c in checks):
            line += ": fails at the base commit, passes on the patch"
        items.append([line + _issuer(assessment, item.get("requirement"))])
    return items


def _decide(assessment: dict) -> list[str]:
    """The questions, then the unknowns themselves while they fit (only counted when they cannot), then merging,
    which always ends the part."""
    questions = (assessment.get("completion") or {}).get("open_questions", [])[:3]
    lines = [f"- {code(_investigator_text(q.get('question', ''), q if 'probe' in q else None), 300)}"
             for q in questions]
    unknowns = assessment.get("unknowns") or []
    room = BUDGET["decide"] - len(lines) - 1
    if unknowns and room >= 2:
        lines.append("- What G6 counts neither for nor against the patch:")
        lines += ["  " + line if line.startswith("- and ") else line
                  for line in _cut([[f"  - {code(_words(str(u)), 200)}"] for u in unknowns], room - 1,
                                   "assessment.unknowns")]
    elif unknowns:
        lines.append(f"- {len(unknowns)} unknown(s) G6 counts neither for nor against the patch "
                     f"({code('assessment.unknowns')}).")
    lines.append("- Merging: it needs your separate approval; G6 never merges.")
    return lines


def _base_words(outcomes: dict) -> str:
    """What the stated checks' run against the base commit's code shows: one that fails there exercises the change,
    one that passes there too may not, and one that could not run there shows neither."""
    total = len(outcomes)
    if not total:
        return "no stated check has an outcome at the base commit, so G6 cannot say whether they exercise the change"
    fail = sum(verdict in ("failed", "timed_out") for verdict in outcomes.values())
    passing = sum(verdict == "passed" for verdict in outcomes.values())
    unrun = total - fail - passing
    if fail == total:
        return "the stated checks fail at the base commit, so they exercise the change"
    if passing == total:
        return "the stated checks pass at the base commit too, so they may not exercise the change"
    if unrun == total:
        return "the stated checks could not run at the base commit, so G6 cannot say whether they exercise the change"
    one = {"fail": fail == 1, "pass": passing == 1}
    parts = []
    if fail:
        parts.append(f"{fail} of the {total} stated checks {'fails' if one['fail'] else 'fail'} at the base commit "
                     f"({'it exercises' if one['fail'] else 'they exercise'} the change)")
    if passing:
        verb = "passes" if one["pass"] else "pass"
        pronoun = "it" if one["pass"] else "they"
        parts.append(f"{passing} {verb} there too ({pronoun} may not exercise the change)" if fail else
                     f"{passing} of the {total} stated checks {verb} at the base commit too ({pronoun} may not "
                     "exercise the change)")
    if unrun:
        parts.append(f"{unrun} could not run there")
    return ", ".join(parts)


def _proposed(assessment: dict) -> str:
    """The proposed checks and template instances that ran, each with its result; none of them passes a
    requirement."""
    own = [a for a in (assessment.get("completion") or {}).get("activities", [])
           if a.get("activity") in ("proposed check", "template instance") and a.get("check")]
    if not own:
        return ""
    shown = [f"{code(a['check'], 40)}" + (f" for {code(a['requirement'], 40)}" if a.get("requirement") else "")
             + ": " + (PROPOSED.get(str(a.get('result')), code(a.get('result', ''), 30))
                       if _observed(assessment, a) else _assertion(a)) for a in own[:3]]
    more = f", and {len(own) - 3} more ({code('assessment.completion.activities')})" if len(own) > 3 else ""
    return "the proposed checks and template instances, which never pass a requirement: " + ", ".join(shown) + more


def _steps(assessment: dict) -> list[str]:
    scope = assessment.get("scope") or {}
    search = scope.get("search") or {}
    requirements = assessment.get("requirements") or []
    who = ["the checks stated in the request"]   # reviewer B's B3: the agent states them, not the person
    if search.get("template_instances") or search.get("proposed_checks"):
        who.append("template instances and proposed checks")
    if search.get("model_calls"):
        who.append("G6's proposer, a model whose proposals decide nothing")
    runs = scope.get("checks_run") or []
    shown = []
    for activity in (assessment.get("completion") or {}).get("activities", []):
        if activity.get("activity") in ("the proposer", "the proposer (default: a model was available)"):
            shown.append(activity["activity"] + (": skipped (" + code(activity.get("reason", ""), 160) + ")"
                                                if activity.get("result") == "skipped" else ": ran"))
    for run in runs[:3]:
        name = RUNS.get(run.get("check"), str(run.get("check", "")))
        if not _observed(assessment, run):
            shown.append(f"{_inert(name)}: {_assertion(run)}; reported verdict: {code(run.get('verdict', ''), 30)}")
            if run.get("check") == "stated checks at the base commit" and run.get("outcomes"):
                from g6.harness.patch_review import at_base_observations

                shown[-1] += f"; reported base outcomes: {code(_base_words(at_base_observations([run])), None)}"
        elif run.get("check") == "stated checks at the base commit" and run.get("outcomes"):
            shown.append(_base_words(_at_base(assessment, [run])))
        elif run.get("verdict") == "run_inconsistent":   # the owner's ruling (2026-10-29): said plainly, no accusation
            shown.append(f"{name}: passed by pytest's own count, but the process exited with an error afterwards "
                         f"({code('run_inconsistent')}), so they are not counted as passed")
        elif run.get("verdict") == "crashed":   # the same: a crash is no accusation
            shown.append(f"{name}: the test process crashed ({code('crashed')}), so this run counts neither way")
        else:
            shown.append(f"{name}: {code(run.get('verdict', ''), 30)}")
    if _proposed(assessment):
        shown.append(_proposed(assessment))
    ran = "; ".join(shown) or "no test ran"
    skipped = scope.get("checks_skipped") or []
    passed_over = "; ".join(
        "deeper checks (not run)" if s.get("tier") == 3 and "not run" in str(s.get("reason", "")) else
        f"{RUNS.get(s.get('check'), str(s.get('check', '')))} (not run: {code(_words(str(s.get('reason', ''))), 70)})"
        for s in skipped[:2])
    backend = ((scope.get("environment") or {}).get("isolation") or {}).get("backend")
    outcome = assessment.get("outcome") or "unknown"
    stage = {"test_integrity_compromised": "integrity", "defect_detected": "tier", "insufficient_evidence": "evidence"}
    codes = list(dict.fromkeys(r["code"] for r in assessment.get("reasons", [])
                               if str(r.get("stage", "")).startswith(stage.get(outcome, "-"))))
    rule = RULES.get(outcome, "") + (f" ({', '.join(codes[:4])}" + (", ..." if len(codes) > 4 else "") + ")"
                                     if codes else "")
    lifted = [r for r in requirements if r.get("status") == "passed_on_stated_checks" and r.get("investigation_lift")]
    if outcome == "supported_within_scope" and lifted:
        said: dict[str, list[str]] = {}
        for r in lifted:
            said.setdefault(_lift_words(r), []).append(code(r["id"]))
        rule = ("; ".join(f"{', '.join(ids)}: {words}" for words, ids in said.items()) + "; each rests on an "
                "investigator probe that failed at the base commit and passes on the patch; no other problem was found")
    elif outcome == "defect_detected" and any(f.get("provenance") == "investigator" for f in
            (assessment.get("completion") or {}).get("defects_reproduced", {}).get("stated_and_repository_checks", [])):
        rule = "an admitted investigator probe failed on the patch"
        if not _observed(assessment):
            rule = f"the agent reports: {code(rule)}; G6 did not run it"
    gate_words = OUTCOMES.get(outcome, outcome.replace('_', ' '))
    if outcome == "supported_within_scope" and not _observed(assessment):
        gate_words = "Agent-reported support"
        rule = ("the agent reports support within the stated scope; G6 did not run it"
                + (f"; reported basis: {code(rule, None)}" if lifted else ""))
    return [f"- **Proposed:** the patch {code(str(scope.get('artifact_digest', ''))[:12])} on base "
            f"{code(str(scope.get('base_commit', ''))[:12])}, {len(requirements)} requirement(s); checks from "
            f"{', '.join(who)}.",
            f"- **Tested:** {ran}; isolation {code(backend or 'none')}; {float(scope.get('seconds') or 0):.1f} "
            f"seconds" + (f"; {passed_over}" + (f" and {len(skipped) - 2} more not run" if len(skipped) > 2 else "")
                          if skipped else "") + ".",
            f"- **Gate:** {gate_words} ({outcome}): {rule}{_gate_note(assessment)}.",
            "- **Approve:** waiting for you: merging needs your separate approval."]


def _lift_words(req: dict) -> str:
    """Why the stated checks of a requirement whose abstention a probe lifted were not independent of the patch, as
    ``investigation_lift`` records it: the authorship words only when the patch wrote every one of them."""
    lift = req.get("investigation_lift") or {}
    checks = [str(c.get("id")) for c in req.get("checks") or [] if c.get("provenance", "stated") == "stated"]
    if checks and set(checks) <= set(lift.get("written_with_patch") or ()):
        return "stated checks were written with the patch"
    if checks and set(checks) <= set(lift.get("passes_at_base_too") or ()):
        return "stated checks pass at the base commit too"
    return "no stated check is independent of the patch"


def _gate_note(assessment: dict) -> str:
    """What the gate's sentence must not hide: the proposed checks that never gave a result (worked examples, round 3)."""
    count = sum(a.get("result") == "check_error" and a.get("activity") in ("proposed check", "template instance")
                for a in (assessment.get("completion") or {}).get("activities") or [])
    return f"; {count} proposed check{'s' if count != 1 else ''} could not be judged" if count else ""


def _question_sha256(question: object) -> str:
    """The digest of a question's record as the assessment holds it (its canonical JSON), which is its identity."""
    from g6.core.ledger import digest

    try:
        return digest(question)
    except (TypeError, ValueError, RecursionError):
        return "(a question G6 cannot write)"


def _confirmed(assessment: dict) -> list[list[str]]:
    """G6 0.3, slice 3: each expectation the person confirmed (``assessment.confirmed_expectations``): the case asked
    (its positional and keyword arguments) and the outcome chosen, shown as the behaviour form shows them, in the one
    encoding of an outcome (``behaviour_question.shown_call``, ``shown_outcome``), the question's digest, so two cases
    that differ never read alike even where a long one is cut, the option chosen, the scope, who answered (recorded as
    given, not authenticated), its check's result on the patch and the issuer's statement. No model result is among
    them."""
    from g6.harness import behaviour_question as bq
    from functools import partial

    # Only confirmed-evidence lines use the form's caller-text encoding.
    show = partial(code, confirmed=True)

    held = assessment.get("confirmed_expectations") or {}
    statements = {s.get("expectation"): s for s in (held.get("evidence") or {}).get("expectations", [])}
    items = []
    for one in held.get("expectations", []):
        question, answer, check = one.get("question") or {}, one.get("answer") or {}, one.get("check") or {}
        scope = str(question.get("scope", ""))
        option = answer.get("option", "")
        statement = statements.get(one.get("expectation_id")) or {}
        issuer = ("checked" if statement.get("checked") else "refuted" if statement.get("refute") else
                  f"not counted yet ({_words(statement.get('not_counted', '') or statement.get('gap', ''))})")
        outcomes = question.get("outcomes") if isinstance(question.get("outcomes"), dict) else {}
        items.append([f"- {show(bq.shown_call(question), 200)}: the person chose {show(option, 20)}, "
                      f"{show(bq.shown_outcome(outcomes.get(option)), 120)} (question SHA-256 "
                      f"{show(_question_sha256(question), 70)}), scope shown in full below, answered "
                      f"by {show(answer.get('answered_by', ''), 60)} (recorded as given, not authenticated); "
                      f"{CONFIRMED_RESULT.get(check.get('result'), 'its check gave no result') if _observed(assessment, check) else _assertion(check)}; "
                      f"the evidence issuer: {show(issuer, 120)}; Scope (exact text): "
                      f"{show(scope, None, literal=True)}. "
                      + _execution_limit()])
    return items


def _execution_limit() -> str:
    from g6.harness.behaviour_runner import LIMIT

    return LIMIT


def _investigated(note: dict) -> list[str]:
    """One bounded Stop-only disclosure; model probe text never becomes report markup or authority."""
    from g6.harness.completion_loop import _displayable_reproductions, _reproduction_notes, _reproduction_omission_text

    results, omitted = _displayable_reproductions(note.get("results", []))
    def model_text(value):
        return _investigator_text(value)

    families = (note.get("families") or {}).get("investigators") or []
    intended = (note.get("families") or {}).get("intended")
    lines = ["", "## Investigated", "- Investigator: " + code(model_text(", ".join(families) or intended or "none"), 80) + ".",
             "- " + code(model_text(note.get("stop_reason", "")), 600) + "."]
    lines.append("- Tool-less: sees only G6's packed issue, diff, change map, grep context, earlier results and refusals; "
                 "cannot browse the repository.")
    lines += _cut([[f"- {code((r.get('probe') or {}).get('id'), 64)} "
                    f"({code((r.get('probe') or {}).get('path'), 120)}): "
                    f"{code('base ' + str(r.get('base')), 40)}, {code('patch ' + str(r.get('patch')), 40)}. "
                    "Reproduce: " + _plain((r.get("probe") or {}).get("path", "")) + "."]
                   for r in results], 6, "assessment.completion.investigated.results")
    if omitted:
        lines.append("- " + _reproduction_omission_text(note.get("results", [])) + ".")
        lines.append("- The omitted records are retained in `assessment.completion.investigated`.")
    if results:
        lines.append("- Probe source and receipt fields are retained in `assessment.completion.investigated`; "
                     "save the retained source at its probe path before running the command at base and patch.")
    lines += _cut([["- Not reached: " + code(reason, 300) + "."] for reason in _reproduction_notes(note)],
                  4, "assessment.completion.investigated.not_reached")
    return lines


def _review_context(assessment: dict) -> list[str]:
    """Bounded advisory disclosures, only for fields the review actually supplies; none decides an outcome."""
    completion = assessment.get("completion") or {}
    lines = []
    if completion.get("investigated") is not None:
        lines += _investigated(completion["investigated"])
    learning = completion.get("learning")
    if learning:
        lines += ["", "## Retained checks (evidence reuse only)",
                  "- " + code(learning.get("note", ""), 600)]
        if learning.get("notice"):
            lines.append("- " + code(learning["notice"], 900))
    neighbours = [t for t in (completion.get("neighbourhood") or {}).get("targets", [])
                  if t.get("kind") == "sibling"]
    if neighbours:
        lines += ["", "## Callers and siblings (static leads, not execution coverage)"]
        lines += _cut([[f"- {code(t.get('binding') or t.get('symbol'))}: {code(t.get('reason', ''))}; "
                        f"changed functions {code(', '.join(t.get('changed_symbols') or []))}."]
                       for t in neighbours], 6, "assessment.completion.neighbourhood.targets")
    adequacy = completion.get("test_adequacy") or []
    if adequacy:
        lines += ["", "## Test adequacy (report only; changes no outcome)"]
        lines += _cut([[f"- {code(a.get('requirement'))}: " +
                       (f"not run: {code(a['reason'], 240)}" if a.get("reason") else
                        f"{a.get('killed', 0)} mutants killed, {a.get('survived', 0)} survived; "
                        f"{len(a.get('undecided') or [])} undecided, {len(a.get('skipped') or [])} skipped "
                        "(details: `assessment.completion.test_adequacy`)") + "."]
                       for a in adequacy], 4, "assessment.completion.test_adequacy")
    elif ((assessment.get("scope") or {}).get("search") or {}).get("test_adequacy"):
        why = next((a.get("reason") for a in completion.get("activities", []) if a.get("stage") == "test adequacy"),
                   "no adequacy measurement was returned")
        lines += ["", "## Test adequacy (report only; changes no outcome)", f"- Not run: {code(why, 240)}."]
    proposer = completion.get("proposer_note")
    if proposer is not None:
        status = {"ran": "ran", "skipped": "skipped", "stopped": "stopped"}.get(proposer.get("result"), "unknown")
        lines += ["", "- the proposer: " + status +
                  (f" ({code(proposer['reason'], 300)})" if proposer.get("reason") else "") +
                  f"; {code(proposer.get('model_calls', 0))} model call(s) recorded."]
        lines += _cut([[f"- Proposal stage {code(s.get('stage'))} did not complete: {code(s.get('reason'), 240)}."]
                       for s in proposer.get("not_run", [])], 4, "assessment.completion.proposer_note.not_run")
    comparison = completion.get("old_vs_new")
    if comparison is not None:
        lines += ["", "## Old-vs-new (additional inputs; disclosure only)",
                  f"- {code(comparison.get('status', 'not_run'))}" +
                  (f": {code(comparison['reason'], 300)}" if comparison.get("reason") else "") +
                  "; inputs come from changed numeric comparisons; agreement does not establish preservation."]
        lines += _cut([[f"- {code(f.get('module'))}:{code(f.get('function'))}: {code(f.get('status'))}; "
                        + (code(f["reason"], 200) if f.get("reason") else
                           f"inputs {code(f.get('inputs'))}, base {code(f.get('baseline_outputs'))}, "
                           f"patch {code(f.get('candidate_outputs'))}") + "."]
                       for f in comparison.get("functions", [])], 4, "assessment.completion.old_vs_new.functions")
    return lines


def render(assessment: dict) -> str:
    """The report of ``assessment`` (the module's order and rules), from its decided fields alone."""
    lines = [_headline(assessment), *card_lines(card(assessment, None)), "", "## Reproduced findings"]
    lines += _cut(_findings(assessment), BUDGET["findings"], "assessment.completion.defects_reproduced") or ["- None."]
    lines += ["", "## Not established"]
    lines += _cut(_missing(assessment), BUDGET["missing"], "assessment.completion.not_established") or ["- None."]
    lines += ["", "## Demonstrated on the stated checks"]
    lines += _cut(_shown(assessment), BUDGET["shown"], "assessment.completion.demonstrated") or ["- None."]
    if assessment.get("confirmed_expectations"):   # only when the review enforced any: otherwise the report is as it was
        lines += ["", "## What the person confirmed"]
        lines += _cut(_confirmed(assessment), CONFIRMED_SHOWN, "assessment.confirmed_expectations") or ["- None."]
    lines += [f"- Cheapest next call: {code('g6_review_patch')} for {code(one.get('requirement', ''))}"
              + (f"; check {code(one['check'])}" if one.get("check") else "")
              + f"; inspect {code(f'assessment.completion.follow_up[{index}]')} before running it."
              for index, one in enumerate((assessment.get("completion", {}).get("follow_up") or [])[:3])]
    lines += ["", "## For you to decide", *_decide(assessment)[:BUDGET["decide"]]]
    lines += ["", "## How this was decided", *_steps(assessment), "", STANDING_NOTE]
    if assessment.get("not_checked"):
        lines.append("Not checked: " + "; ".join(str(item) for item in assessment["not_checked"]) + ".")
    # Every selected file remains named, including omissions beyond the compact overview.
    scope = assessment.get("scope") or {}
    ledger = [run["selection_detail"] for run in scope.get("checks_run", ()) if run.get("selection_detail")]
    ledger += [f"{item['check']}: not run ({item['reason']})" for item in scope.get("checks_skipped", ())
               if item.get("tier") == 2 and item.get("check") != "tests that touch the changed modules"]
    # The selection audit's loading lines, by their kind in the review's own field (0.5.0). A review saved without the
    # field (0.4.0 and earlier) is read as it was then: its unknowns, by the audit's wording.
    audit = scope.get("selection_audit")
    ledger += ([text for text in assessment.get("unknowns", ())
                if "selected files did not load" in text or "loading unknown; not counted" in text] if audit is None
               else [one["line"] for one in audit if one.get("kind") in ("not_loaded", "loading_unknown")])
    if ledger:
        from g6.workforce.repo_tests import MAX_DERIVED

        lines += ["", "Selected tests (static imports; dynamic imports, plugins and importlib are not seen; "
                  f"safety ceiling {MAX_DERIVED} files to bound process overhead):"]
        lines += [f"- {code(str(text), None)}" for text in ledger]
    return "\n".join(lines)


def _set_lines(loop: dict, one: dict) -> list[str]:
    """Attribute a probe set independently of the other sets in its loop."""
    if _observed(loop, one):
        kind = "hidden from the agent" if one.get("hidden") else "the agent could read it"
        return [f"- Left out {code(one['label'])} ({kind}): {code(one['left_out'], 200)}" if one.get("left_out") else
                f"- Ran {code(one['label'])} ({kind}): {_inert(one.get('ran'))} probes.",
                *[f"  - Refused: {code(why, 200)}" for why in (one.get("refused") or [])[:2]]]
    return [f"- Reported set {code(one.get('label'))}: {code(one.get('ran', 0))} probes; "
            f"left out: {code(one.get('left_out', ''))}. Reported visibility: "
            + ("hidden from the agent." if one.get('hidden') else "the agent could read it.")
            + " G6 did not run it."
            + "".join(f" Reported refusal: {code(why, 200)}." for why in (one.get('refused') or [])[:2])]


def _timeout_lines(record: dict) -> list[str]:
    return ["- Timeout disclosure: " + code(notice, 300) + "." for notice in record.get("timeout_not_enforced", [])]


def _loop_lines(loop: dict) -> list[str]:
    """What the completion loop did. Its probes are a model's, so they speak only to what they tried: nothing here says
    the patch is right, and what they never touched stays in the review's list of what is not established."""
    sets, failing = loop.get("sets") or [], loop.get("failing") or []
    critic = loop.get("critic")
    critic_line = ("- Reported reviewer: none." if critic is None else
                   f"- The reviewer from another model family did not finish: {code(critic['error'], 200)}"
                   if _observed(loop, critic) and critic.get("error") else
                   f"- A reviewer from another model family read the patch once: {code(critic.get('verdict'))}."
                   if _observed(loop, critic) else
                   f"- Reported reviewer error: {code(critic['error'], 200)}" if critic.get("error") else
                   f"- Reported reviewer verdict: {code(critic.get('verdict'))}.")
    if not _observed(loop) or any(type(one.get("ran")) is not int for one in sets):
        return ["## What the completion loop reported",
                ("- Each set below is attributed separately; reported probes were not run by G6."
                 if any(_observed(loop, one) for one in sets) else
                 "- The agent reports probe results; G6 did not run it."),
                f"- Reported reason: {code(loop.get('reason'))}.",
                f"- Reported repairs: {code(loop.get('repairs'))} of at most {code(loop.get('max_repairs'))}.",
                *([f"- Reported probes: {code(sum(one['ran'] for one in sets))}; "
                   f"still failing: {code(len(failing))}. This does not show the patch is right."]
                  if all(type(one.get('ran')) is int for one in sets) else []),
                *([f"- Reported boundary: {code(loop['boundary'])}; scratch copies with no network."]
                  if loop.get('boundary') else []),
                *([f"- Reported late sets: {', '.join(code(one['label']) for one in sets if one.get('late'))}; "
                   f"after the agent stopped: {code(loop.get('late_because'), 200)}."]
                  if any(one.get('late') for one in sets) else []),
                f"- {PARENT_RULE}",
                *_note_lines(loop.get("reviewer_notes") or {}),
                *_cut([_set_lines(loop, one) for one in sets], BUDGET['findings'], 'loop.sets'),
                critic_line, *_timeout_lines(critic or {}),
                *_cut([[f"- Reported failing probe: {code(case, 200)}."] for case in failing],
                      BUDGET['findings'], 'loop.failing'),
                "", "A model wrote these probes, so none of them passes a requirement."]
    ran = sum(one["ran"] for one in sets)
    result = (f"{len(failing)} still fail, of {ran} probes that ran" if failing else
              f"no counterexample found in {ran} probes; that does not show the patch is right" if ran else
              "no probe ran, so the loop says nothing for or against the patch")
    lines = ["## What the completion loop tested",
             f"- **Stopped:** {code(loop.get('reason'))}, after {_inert(loop.get('repairs'))} of at most {_inert(loop.get('max_repairs'))} "
             "repairs.", f"- **Result:** {result}."]
    if ran and loop.get("boundary"):   # the review below ran no test of its own, so its isolation says nothing of these
        lines.append(f"- **Boundary:** the probes ran inside {code(loop['boundary'])}, in scratch copies with no network.")
    late = [code(one["label"]) for one in sets if one.get("late")]
    if late:
        lines.append(f"- **Not the loop the worked examples measured:** {', '.join(late)} ran after the agent stopped, "
                     f"not before it started: {code(loop.get('late_because'), 200)}.")
    for one in sets:
        kind = "hidden from the agent" if one.get("hidden") else "the agent could read it"
        lines.append(f"- Left out {code(one['label'])} ({kind}): {code(one['left_out'], 200)}" if one.get("left_out") else
                     f"- Ran {code(one['label'])} ({kind}): {one['ran']} probes.")
        lines += [f"  - Refused: {code(why, 200)}" for why in (one.get("refused") or [])[:2]]
    lines.append("- No reviewer from another model family read the patch." if critic is None else critic_line)
    lines += _timeout_lines(critic or {})
    if critic is not None:
        lines.append(f"- {PARENT_RULE}")
    lines += _note_lines(loop.get("reviewer_notes") or {})
    if failing:
        lines += ["", "## Probes that still fail"]
        lines += _cut([[f"- {code(case, 200)}"] for case in failing], BUDGET["findings"], "report.md's folder, state.json")
    return [*lines, "", "A model wrote these probes, so none of them passes a requirement."]


def _times(count: int) -> str:
    return {1: "once", 2: "twice"}.get(count, f"{count} times")


#: The owner's ruling R4 (2026-11-23), as the report states it (``completion_loop.reviewer_cases``).
PARENT_RULE = ("Parent rule: a reviewer's case is a finding only when it fails at the parent and still fails on the "
               "patch. A case that fails only on the patch, or whose parent run gave no usable result, is a note, never "
               "sent back as a defect.")


def legacy_review_notes(reviews: list[dict]) -> dict:
    """A failure a session saved before the parent rule, with no parent observation beside it: a note, never a finding."""
    notes = {}
    for run in reviews:
        for file, result in (run.get("results") or {}).items():
            if result == "failed" and not run.get("observations", {}).get(file):
                cases = run.get("failed", {}).get(file) or [file]
                notes.setdefault(file, {}).update({case: {"case": case, "reason": "saved failure lacks parent observations"}
                                                   for case in cases})
    return {file: list(cases.values()) for file, cases in notes.items()}


def _note_lines(notes: dict) -> list[str]:
    """Each reviewer case the parent rule keeps as a note: the case, its reviewer's test file, and why."""
    return [f"- **Note:** {code(note.get('case') or file, 200)} ({code(file)}): {code(note.get('reason', ''), 300)}."
            for file, cases in notes.items() for note in cases]


def admitted_cases(run: dict, file: str) -> set[str]:
    """The parent rule (``completion_loop.reviewer_cases``) read again on a run's saved observations of ``file``: a run
    saved with no parent observation admits nothing."""
    from g6.harness.completion_loop import ProbeRun, reviewer_cases

    observed = run.get("observations", {}).get(file) or {}
    if not observed.get("patch") or not observed.get("parent"):
        return set()
    return reviewer_cases(ProbeRun(**observed["patch"]), ProbeRun(**observed["parent"]))[0]


def findings(reviews: list[dict]) -> tuple[list[dict], list[dict]]:
    """The reviews with a case the parent rule admits (``admitted_cases``) in any run, as a repair can break a test that
    passed when it was written: fixed (it passed on the last run) and open (anything else: a test that did not run again
    says nothing, so it fixes nothing)."""
    last = reviews[-1]["results"] if reviews else {}
    found = [one for one in reviews if any(admitted_cases(run, one["file"]) for run in reviews)]
    return [one for one in found if last.get(one["file"]) == "passed"], [one for one in found if last.get(one["file"]) != "passed"]


def _latest(reviews: list[dict], file: str) -> str | None:
    """What the latest run that reached ``file`` said of it, None if none did. A review's own ``results`` are its round's, and
    a later repair can change what its test does, so nothing here may read them to say what a test does now."""
    return next((run["results"][file] for run in reversed(reviews) if file in run["results"]), None)


def _review_record_lines(loop: dict, one: dict) -> list[str]:
    """Keep each review's details and attribution without drawing a conclusion about the whole loop."""
    observed = _observed(loop, one)
    prefix = "" if observed else "Reported "
    head = (f"- {prefix}review {code(one.get('n'))}: {code(one.get('rule'))}; "
            f"{code(one.get('file'))}. {prefix}reviewer verdict: {code(one.get('verdict'))}."
            + (" G6 observed this review." if observed else " G6 did not run it."))
    head += "".join(f" {prefix}{label}: {code(one[field], limit)}."
                    for field, label, limit in (("why", "reviewer reason", 300),
                                                ("error", "reviewer error", 200),
                                                ("unrun", "unrun reason", 200),
                                                ("claimed", "first rejected claim", 200),
                                                ("told", "retry explanation (reviewer told once and answered again)", 200),
                                                ("masked", "masking count", 140)) if one.get(field))
    return [head, *_timeout_lines(one), *[f"  - {code(test)}: " + (
        "G6 observed its test passes on the patch." if observed and result == "passed" else
        f"G6 observed {code(result)}." if observed else f"{_assertion({'result': result})}.")
        for test, result in (one.get('results') or {}).items()]]


def _review_lines(loop: dict) -> list[str]:
    """What the review-until-clean loop did, reproduced findings first: what was found, what was fixed, what stayed open.
    A finding is a reviewer's case that failed at the parent and on the patch (``PARENT_RULE``); any other failing case is
    a note. A finding stays open at the cap, or when the agent rejects it, and an open finding is no ruling on the patch:
    nothing here says it is right or wrong."""
    reviews = loop.get("reviews") or []
    notes = {**legacy_review_notes(reviews), **(reviews[-1].get("notes") or {} if reviews else {})}
    if not _observed(loop) or any(type(one.get("masked", 0)) is not int for one in reviews):
        return ["## What the reviews reported",
                ("- Each review below is attributed separately; reported results were not run by G6."
                 if any(_observed(loop, one) for one in reviews) else
                 "- The agent reports review results; G6 did not run it."),
                f"- {PARENT_RULE}",
                *_note_lines(notes),
                f"- Reported reason: {code(loop.get('reason'))}.",
                *([f"- Reported ending: {code(loop['ending'])}."] if loop.get('ending') else []),
                f"- Reported reviews: {code(len(reviews))}; repairs: {code(loop.get('repairs'))} "
                f"of at most {code(loop.get('max_repairs'))}.",
                *([f"- The agent's reported reason for leaving the code unchanged: {code(loop['left'], 300)}."]
                  if loop.get('left') else []),
                *([f"- Reported boundary: {code(loop['boundary'])}."] if loop.get('boundary') else []),
                *_cut([_review_record_lines(loop, one) for one in reviews],
                      BUDGET['findings'], 'loop.reviews'),
                "", "## What this loop does not show", *LOOP_LIMITS]
    fixed, still = findings(reviews)
    last, count = reviews[-1]["results"] if reviews else {}, len(fixed) + len(still)
    lines = ["## What the reviews found"]
    if loop.get("ending"):
        lines.append(f"- **Ending:** {code(loop['ending'])}: {ENDINGS[loop['ending']]}.")
    lines.append(f"- **Found:** {count} reproduced, each a reviewer's case that failed at the parent and on the patch."
                 if count else "- **Found:** no reviewer's case failed at the parent and on the patch."
                 if any(cases for cases in notes.values()) else "- **Found:** no reviewer's test failed on the patch.")
    lines += _cut([[f"- **Fixed:** review {one['n']}: {code(one['rule'], 200)}; its test passes now."] for one in fixed],
                  BUDGET["findings"], "report.md's folder, state.json")
    lines += _cut([[f"- **Open:** review {one['n']}: {code(one['rule'], 200)}; its test {code(one['file'])} "
                    + {"failed": "fails.", NOT_PASSED: "ran, but the case that failed did not pass, so nothing shows it is "
                                                       "fixed.",
                       NOT_JUDGED: "ran, but a case could not be judged, so nothing shows it is fixed."}.get(
                           last.get(one["file"]), "did not run again, so nothing shows it is fixed.") + " Not labelled by you.",
                    f"  - The reviewer's reasons: {code(one['why'], 300)}"] for one in still],
                  BUDGET["findings"], "report.md's folder, state.json")
    lines += _note_lines(notes)
    if loop.get("left"):
        lines.append(f"- **The agent left the code as it was.** Its reason: {code(loop['left'], 300)}.")
    if loop.get("no_clean"):
        error = reviews[-1].get("error") if reviews else ""
        # This fixed reason is G6's own wording; unknown reasons remain inert.
        reason = "a review failed" if loop.get("reason") == "a review failed" else code(loop.get("reason"))
        lines.append(f"- **No clean review:** {reason}" + (f": {code(error, 200)}." if error else "."))
    lines += ["", "## How the loop ran", f"- {PARENT_RULE}",
              f"- **Stopped:** {code(loop.get('reason'))}, after {len(reviews)} review{'s' if len(reviews) != 1 else ''} and "
              f"{_inert(loop.get('repairs'))} of at most {_inert(loop.get('max_repairs'))} repairs."]
    if reviews:
        lines.append(f"- A reviewer from another model family read the patch {_times(len(reviews))}: "
                     + ", ".join(code(one.get("verdict")) for one in reviews) + ".")
    for one in reviews:
        lines += _timeout_lines(one)
        if one.get("told"):
            lines.append(f"- Review {one['n']} first named a defect, {code(one['claimed'], 200)}, but its test would not run: "
                         f"{code(one['told'], 200)}. The reviewer was told once, and answered again.")
        if one.get("verdict") == "defect" and one not in (*fixed, *still):
            said = _latest(reviews, one["file"])
            why = (f"a case of its test could not be judged: {code(one.get('unrun', ''), 200)}" if said == NOT_JUDGED else
                   f"its test would not run: {code(one['unrun'], 200)}" if said == "did not run" and one.get("unrun") else
                   "its failing cases are notes under the parent rule" if said == "notes only" else
                   "its test passes on the patch" if said == "passed" else
                   "it wrote no test" if said is None else "its test showed nothing")
            shown = "established no finding" if said == "notes only" else "showed no failure"
            lines.append(f"- Review {one['n']} named a defect but {shown}: {code(one['rule'], 200)}; {why}.")
    masked = sum(one.get("masked", 0) for one in reviews)
    if masked:
        lines.append(f"- **Masked:** G6 put {code('[REDACTED]')} in place of {masked} value{'s' if masked != 1 else ''} that "
                     "look like secrets before the reviewer read the patch, so none was sent, and none was reviewed.")
    if loop.get("boundary"):   # known only from a test that ran
        lines.append(f"- **Boundary:** the reviewers' tests ran inside {code(loop['boundary'])}, in scratch copies with no "
                     "network.")
    return [*lines, "", "## What this loop does not show", *LOOP_LIMITS]


def completion_report(loop: dict, review: str) -> str:
    """The completion loop's report: what it tested and what still fails, above the ``review`` of the patch it stopped
    on, which says what is not established."""
    assessment = loop.get("assessment") or getattr(review, "assessment", {})
    body = str(review).splitlines()
    if len(body) >= 6 and body[1].startswith("- **Checked:**"):
        del body[1:6]  # one card; retain the review's own headline in its original section
    lines = _loop_lines(loop) if loop.get("reviews") is None else _review_lines(loop)
    return "\n".join([lines[0], *card_lines(card(assessment, loop)), *lines[1:], "", *body])


def with_card(report: str, value: dict) -> str:
    """Add or refresh only the card, preserving every byte of the producer's report body."""
    headline, separator, body = report.partition("\n")
    labels = ("Checked", "Caught", "Repaired", "Not checked", "Needs you")
    lines = body.split("\n")
    if len(lines) >= 5 and all(lines[i].startswith(f"- **{label}:**") for i, label in enumerate(labels)):
        body = "\n".join(lines[5:])
    elif lines and lines[0].startswith("- **Checked:**"):
        body = "\n".join(lines[1:])
    return headline + "\n" + "\n".join(card_lines(value)) + (separator + body if separator else "")


def model_relation(agent: str, reviewer: str) -> str:
    """A family is known only for a named member of these model families."""
    def family(model):
        name = str(model).lower()
        if re.search(r"(?:^|[/:_-])(?:claude|opus|sonnet|haiku)(?:$|[\d._:-])", name):
            return "anthropic"
        if re.search(r"(?:^|[/:_-])(?:codex|gpt|o[134])(?:$|[\d._:-])", name):
            return "openai"
        return ""
    left, right = family(agent), family(reviewer)
    return "another model family" if left and right and left != right else "a second model"


def card(assessment: dict, loop: dict | None = None) -> dict:
    """Five-line summary from the cited observations; pure, additive, and never a gate.

    With no recorded observations, numerical observations are unknown. The
    existing report below still carries every decided field and its limits.
    """
    from g6.harness.workflow import evidence

    loop = loop or {}
    unchecked_reason = assessment.get("unchecked_reason") or loop.get("unchecked_reason") or ""
    held = loop.get("workflow_evidence") or assessment.get("workflow_evidence") or {}
    events = evidence.matched(held)
    kind = "loop_ended" if loop and any(e["kind"] == "loop_ended" for e in events) else "review_finished"
    observed = [e for e in events if e["kind"] == kind] if not unchecked_reason else []
    selected = [e for e in observed if e["run"] == held["selected_run"]] if "selected_run" in held else observed
    if "selected_run" not in held and len({e["run"] for e in observed}) > 1:
        selected = []  # no call identity: task run ordering cannot select a review
    one = selected[-1] if selected else {}
    if not one:
        events = []
    elif kind == "loop_ended":
        targets = {e["event_id"] for e in events if e["run"] == one["run"]}
        events = [e for e in events if e["run"] == one["run"] or e["kind"] == "annotation"
                  and (e.get("data") or {}).get("target") in targets]
    else:
        selected_events = [e for e in events if e["run"] == one["run"]
                           or e["kind"] == "review_finished" and e["at"] < one["at"]]
        targets = {e["event_id"] for e in selected_events}
        events = [e for e in events if e in selected_events or e["kind"] == "annotation"
                  and (e.get("data") or {}).get("target") in targets]
    observed = [e for e in events if e["kind"] == kind]
    data = one.get("data") or {}
    known = bool(one)
    if known:
        from g6.harness.workflow.record import Event

        rows = [Event.from_body(e) for e in events if kind == "loop_ended" or e["kind"] == "review_finished"]
        checks = evidence.check_state(rows)
        check_counts = evidence.check_counts(rows)
        if not evidence.checked(rows if kind == "loop_ended" else [Event.from_body(one)]):
            unchecked_reason = data.get("unchecked_reason") or data.get("code") or "No test ran and no reviewer returned."
    status = held.get("status", "unavailable")
    runs, by = [], []
    isolation = data.get("isolation") or "not recorded"
    if known and kind == "loop_ended" and not unchecked_reason:
        model = data.get("reviewer") or "not recorded"
        by = ["reviewer:" + model] if data.get("reviews") else ["proposer:not recorded"]
        runs = [{"what": "reviews" if data.get("reviews") else "model probes",
                 "count": sum(e.data.get("checked", 0) for e in rows if e.kind == "loop_round")
                 if data.get("reviews") else data.get("probes", 0), "by": by[0], "isolation": isolation}]
    elif known and kind == "review_finished":
        for key, what in (("stated_checks", "stated checks"), ("repository_checks", "tests that touch the changed code"),
                          ("deeper_checks", "deeper checks")):
            if data.get(key):
                runs.append({"what": what, "count": data[key], "by": "repository_tests", "isolation": isolation})
        if runs:
            by.append("repository_tests")
        if data.get("proposer"):
            by.append("proposer:" + data["proposer"])
        if data.get("person_checks"):
            by.append("person")
    scope = assessment.get("scope") or {}
    raw_base = scope.get("base_commit") or loop.get("base") or ""
    base = raw_base if raw_base and evidence.sha256(raw_base) == one.get("baseline_sha256") else ""
    reproduced = data.get("reproduced") if known else None
    repaired = None
    if known:
        if kind == "loop_ended" and data.get("reviews") or kind == "review_finished" and len(observed) > 1:
            repaired = check_counts["repaired"]
    open_count = data.get("open", reproduced) if known else None
    if known and kind == "loop_ended" and data.get("reviews"):
        reproduced, open_count = check_counts["reproduced"], check_counts["open"]
    if known and kind == "review_finished":
        reproduced = evidence.check_counts([Event.from_body(one)])["reproduced"]
        open_count = check_counts["open"]
    if known and any((e.get("data") or {}).get("source_incomplete_sha256") for e in events):
        # A captured source gap cannot establish repair totals, even when this
        # particular job is selected. Retention caps keep their lower bounds.
        repaired = open_count = None
    labels = evidence.finding_labels([evidence.Event.from_body(e) for e in events],
        [e["event_id"] for e in events if e["kind"] in ("review_finished", "loop_ended", "loop_round")
         and ((e.get("data") or {}).get("reproduced") or (e.get("data") or {}).get("failed_sha256"))])
    labelled = {label["target"] for label in labels}
    open_findings = [e for e in events if e["kind"] in ("review_finished", "loop_round")
                     and (any((e["task"], c) in checks["open"] for c in (e.get("data") or {}).get("failed_sha256") or [])
                          or not (e.get("data") or {}).get("failed_sha256") and (e.get("data") or {}).get("reproduced"))]
    unlabelled = bool(open_count) and (not open_findings or any(e["event_id"] not in labelled for e in open_findings))
    if kind == "loop_ended" and one.get("event_id") in labelled:
        unlabelled = False
    reason = unchecked_reason
    if not known and not reason:
        reason = {"off": "off: No record is kept. G6_WORKFLOW_RECORD=on where the server is registered turns it on.",
                  "withheld": "withheld: The local record is not shared with this provider; no event counts are claimed.",
                  "write_failed": "write_failed: The record write failed; no event counts are claimed.",
                  "kept": "unavailable: No recorded events for this call.",
                  "unavailable": "unavailable: No recorded events are available to this card; no event counts are claimed."}.get(
                      status, "unavailable: No recorded events for this call.")
    return {"checked": {"runs": runs, "by": by, "artifact": one.get("artifact_sha256", ""), "base": base,
                        "record_status": status,
                        "unchecked": bool(unchecked_reason),
                        "reason": reason, "model_relation": model_relation(data.get("agent", ""), data.get("reviewer", "")),
                        "model_calls": data.get("model_calls") if known else None},
            "caught": {"reproduced": reproduced, "integrity": data.get("integrity_reasons") if known else None,
                       "unconfirmed": data.get("unconfirmed") if known else None},
            "repaired": repaired, "open": open_count, "labels": labels, "unlabelled_open": unlabelled,
            "identities_incomplete": bool(known and check_counts["identities_incomplete"]),
            "left_by_agent": data.get("left_by_agent", 0) if known else None,
            "agent_reason": loop.get("left", "") if known and data.get("left_by_agent") else "",
            "not_checked": {"not_established": data.get("not_established") if known else None,
                            "skipped": data.get("checks_skipped") if known else None,
                            "standing": list(assessment.get("not_checked") or [])},
            "needs_you": {"merge": True, "questions": data.get("questions") if known else None,
                          "unknowns": data.get("unknowns") if known else None, "open_findings": open_count,
                          **({"environment": True} if any(r.get("code") == "environment"
                                                         for r in assessment.get("reasons", [])) else {})},
            "ending": data.get("ending") or ("open" if reproduced else "clean" if known and runs else "untested"),
            "justification": [{"event_id": e["event_id"], "kind": e["kind"], "sha256": evidence.digest(e)} for e in events]}


def card_lines(value: dict) -> list[str]:
    """Render one card identically on every report route, with repository text inert."""
    checked = value["checked"]
    from g6.harness.environment_failure import DETAIL

    environment = " " + DETAIL + "." if value.get("needs_you", {}).get("environment") else ""
    if checked.get("unchecked"):
        return ["- **Checked:** nothing this turn. " + checked["reason"]
                + environment + (" Check identities are incomplete; omitted findings remain unresolved."
                   if value.get("identities_incomplete") else "")]
    if checked.get("reason"):
        status = checked.get("record_status")
        note = ("No record is kept. G6_WORKFLOW_RECORD=on where the server is registered turns it on." if status == "off" else
                "The record write failed; no event counts are claimed." if status == "write_failed" else
                "Record events: " + ", ".join(code(r["event_id"]) for r in value["justification"]) + "."
                if value["justification"] else "No recorded events for this call.")
        return ["- **Checked:** " + ("nothing this turn. " if checked.get("unchecked") else "not recorded. ") + checked["reason"],
                "- **Caught:** not recorded.", "- **Repaired:** not observed. Open: not recorded. Left by the agent: not recorded.",
                "- **Not checked:** no event counts available; the standing list below.",
                "- **Needs you:** merging. " + note + environment]
    runs = checked["runs"]
    named = "; ".join(f"{r['count']} {r['what']} by {code(r['by'])} inside {code(r['isolation'])}" for r in runs)
    model = (" (" + checked["model_relation"] + "; it did not see the agent's reasoning)"
             if any(r["by"].startswith("reviewer:") for r in runs) else
             " No model was asked." if checked.get("model_calls") == 0 else
             f" Model calls: {checked['model_calls']}." if isinstance(checked.get("model_calls"), int)
             and not isinstance(checked["model_calls"], bool) and checked["model_calls"] > 0 else
             " Model calls: not recorded.")
    caught, missing, needs = value["caught"], value["not_checked"], value["needs_you"]
    def count(number):
        return "not recorded" if number is None else str(number)
    if value["repaired"] is None:
        repaired = ("not observed: no same-case pass receipts are recorded" if any(
            r["what"] == "model probes" or r["what"] == "reviews" and r["count"] > 1 for r in runs) else
            "not observed: this is one review, and G6 saw no earlier one of this task")
    else:
        repaired = str(value["repaired"]) + " (same-case passes on later patches observed)"
    cited = ", ".join(code(r["event_id"]) for r in value["justification"])   # display text, not an id
    return [f"- **Checked:** {named or 'no test run recorded'}, on patch {code(checked['artifact'][:12])} against base "
            f"{code(checked['base'][:12])}.{model}",
            f"- **Caught:** {count(caught['reproduced'])} reproduced findings (tests failed on the patch); "
            f"{count(caught['integrity'])} signs of weakened tests; {count(caught['unconfirmed'])} unconfirmed.",
            f"- **Repaired:** {repaired}. Open: {count(value['open'])}. Left by the agent: {count(value['left_by_agent'])}."
            + (" Check identities are incomplete; open counts are lower bounds and omitted findings remain unresolved."
               if value.get("identities_incomplete") else "")
            + (f" Its reason: {code(value['agent_reason'])}." if value['agent_reason'] else "")
            + ((" " + " ".join(f"Person label by {code(label['by'])}: {code(label['note'])} "
                                 f"(event {code(label['event_id'])})." for label in value.get("labels") or []))
               if value.get("labels") else "")
            + (" Not labelled by you." if value.get("unlabelled_open", bool(value['open'])) else ""),
            f"- **Not checked:** {count(missing['not_established'])} requirements not established; "
            f"{count(missing['skipped'])} runs skipped; the standing list below.",
            f"- **Needs you:** merging; {count(needs['questions'])} questions; {count(needs['unknowns'])} unknowns. "
            f"Record events: {cited}." + environment]


def safe_render(assessment: dict) -> str:
    """``render``, or one line that says where the review's fields are when it could not be rendered."""
    try:
        return render(assessment)
    except Exception as exc:   # the report decides nothing, so it never fails the review
        return (f"G6 could not render this review's report ({type(exc).__name__}); every finding is in the "
                "assessment's fields. Qualified draft: merging needs your separate approval.")


def project(value):
    """Author surface: retain only the count of held model-free readings, recursively."""
    if isinstance(value, dict):
        return {key: ({"count": (len(item["readings"]) if item.get("readings") is not None else item.get("count", 0)),
                      "held_for_person": True}
                      if key == "probe_notes" and isinstance(item, dict) else project(item))
                for key, item in value.items()}
    if isinstance(value, list):
        return [project(item) for item in value]
    return value


def probe_report(assessment: dict) -> str:
    """Person's supplemental saved report; never used as Step.text or author feedback."""
    import json

    from g6.core.git_name import GitName, shown_name

    def display(value):
        if isinstance(value, GitName):
            return shown_name(value)
        if isinstance(value, dict):
            return {display(key): display(item) for key, item in value.items()}
        if isinstance(value, (list, tuple)):
            return [display(item) for item in value]
        return value

    held = assessment.get("completion", {}).get("probe_notes", {})
    if not held:
        return ""
    lines = ["## G6 observed, not counted"]
    for note in held.get("readings", []):
        lines.append("- " + code(json.dumps(display(note), ensure_ascii=True, sort_keys=True), limit=None))
    for skip in held.get("not_reached", []):
        lines.append("- Not reached: " + code(json.dumps(display(skip), ensure_ascii=True, sort_keys=True), limit=None))
    return "\n".join(lines)


__all__ = ["ENDINGS", "MAX_LINES", "NOT_JUDGED", "NOT_PASSED", "STANDING_NOTE", "card", "card_lines", "code", "completion_report", "findings", "render",
           "safe_render", "with_card"]
