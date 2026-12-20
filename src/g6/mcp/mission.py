# SPDX-License-Identifier: Apache-2.0
"""The coding mission over MCP: what the ``g6_mission_*`` tools and ``g6_premortem`` do, over ``g6.workforce.api``.

A mission's repository is a name under ``api.repository_dir``; a person's is a folder anywhere, so ``register`` takes
its commit there. What the person allows and confirms goes through the client's own dialog (``g6.mcp.consent``), and
nowhere else: no tool takes an answer, a reply never offers the terminal command for it, and a decline, a cancel or a
client without a dialog leaves things as they were. ``g6.workforce.api`` calls its approver in the middle of its work
and a dialog cannot wait there, so the dialog comes first and ``_bound`` answers only for the lines the person read.

The check step (``submit``) is ``review_patch`` on the agent's working tree, with the frozen tests as its stated checks:
it sees the whole change, and a ``files`` map would not. The text then goes to ``api.submit_patch`` with what the review
found. A reproduced defect or a sign the tests cannot be believed holds it back: it uses an attempt on the mission's own
repair ladder, the mission's checks never judge it, and so the mission cannot close on it. Any other outcome goes on to
the mission's bench, whose verdicts the ladder, the receipts and the certificate read, and whose frozen copy is the one
thing the agent's tree cannot reach. So nothing here is a second bench or a second ladder, and a patch that gets that
far runs the frozen tests twice. ``insufficient_evidence`` blocks nothing, and the mission says it plainly.

Every reply carries the library envelope. A mission's own ``verified`` is held at this door as at any other.

``premortem_body`` lives in ``g6.harness.premortem`` and remains importable here; the prompt hook reads that pure
body without importing this module's MCP behaviour and consent path.
"""
from __future__ import annotations

import hashlib
import re
import subprocess
from collections.abc import Callable
from copy import deepcopy
from pathlib import Path, PurePosixPath
from typing import Any

from g6.core import git_env
from g6.core.door import allowed_sensitive, corrected_result, is_allowed, said_state
from g6.core.guidance_builders import blocked_reply, card, door_envelope
from g6.core.git_name import shown
from g6.core.ledger import digest
from g6.core.refusals import code_of
from g6.harness import verification_search
from g6.harness.patch_review import DEFECT, INTEGRITY
from g6.harness.premortem import IntentElicitor as IntentElicitor, checklist as checklist, premortem_body
from g6.invariants import ERROR_CODE_PATTERN
from g6.mcp import review_reply
from g6.mcp.consent_controls import host_controls, public_instructions
from g6.workforce import acceptance, api, bench, coding, repo_tests

#: What ``G6_MCP_SENSITIVE`` lists for the tools that run a repository's code: ``workforce.mission``, or ``workforce``.
SENSITIVE = ("workforce", "mission")
WHO = "workforce.mission"
REFUSED = "G6_E_MISSION_REFUSED"
#: The review's outcomes that hold a patch back: the mission must not close on either.
HELD = (DEFECT, INTEGRITY)
#: Said in every dialog: the name is a claim, and what declining does.
NAME = ("Type your name to agree; it is recorded as you give it and is not authenticated. To refuse, decline: nothing "
        "changes.")
# COPY: What a person allows besides the library's terms: the check step runs in their own folder, not in a copy.
IN_PLACE = ("G6 also reviews each patch in that folder itself: those runs are confined by the operating system, read "
            "the folder and cannot write to it, and are refused where no boundary can confine them.")
# COPY: Refused before anything is asked: a standard is frozen from a commit, before any change exists.
DIRTY = ("G6 froze nothing: the repository has changes that are not committed ({files}). A standard is frozen from a "
         "commit, before any change: ask the person whether to commit or set aside their changes (never do it for "
         "them), then create the mission again.")
NOT_ASKED = ("Nothing was recorded. The person decided in the client's dialog, or no dialog could be shown: ask the "
             "person whether they want this before calling the tool again, and offer no other way to agree.")
UNCONFIRMED = ("[G6_E_HUMAN_APPROVAL_REQUIRED] No person has confirmed what counts as done for this mission, so it takes "
               "no patch. Nothing ran and nothing was recorded. Call g6_mission_confirm: the person answers in the "
               "client's dialog, and there is no other way.")
NOT_WAITING = "This mission is not waiting for a patch: read g6_mission_status."
NOTHING_ASKED = ("This mission has nothing to confirm: it is confirmed, closed, or still has a question to answer. "
                 "Read g6_mission_status.")
STANDARD_CHANGED = "What counts as done changed after the person read it, so it was not confirmed. Ask them again."
LINES_CHANGED = "What the person read is not what G6 would record, so nothing was recorded. Ask them again."
PATCH_CHANGED = ("The working tree changed after its patch was captured. Nothing was submitted. "
                 "Ask the person for a new patch execution grant.")
OUT_OF_SCOPE = ("[G6_E_MISSION_OUT_OF_SCOPE] The working tree changes files the frozen standard does not permit: {files}. "
                "Only {allowed} may change. A frozen test stays as it is: nothing ran and no attempt was used.")
NO_CHANGE = ("[G6_E_MISSION_NO_CHANGE] The working tree changes nothing against the frozen commit, so nothing ran and "
             "no attempt was used.")
#: A changed file git lists under a name G6 does not open (``repo_tests._disk``: the system reads it as another file's).
UNOPENED = ("git lists changed files under names G6 does not open, as the system reads each as another file's name: "
            "{files}. Nothing ran and no attempt was used.")
DRAFT =f"{WHO}: usable with caution; g6_mission_certificate says what the evidence supports"
# COPY: A brief's instructions on this surface, in place of ``coding.OBJECTIVE_INSTRUCTIONS``: the patch is the tree.
SUBMIT_HERE = ("Change only the source files in scope in the working tree and do not change the tests. Running "
               "approved learned probes to judge this patch at close requires an exact patch execution grant. "
               "Call g6_mission_submit with this mission_id and the repository's folder: its dialog asks the person "
               "for that grant, showing the base HEAD and exact patch-tree digest, then submits. G6 runs the "
               "frozen tests after each submission and tells you what failed.")
#: The library names a mission's steps as an earlier server did, and offers its terminal for a person's: as this surface
#: offers each of them.
_TOOLS = {"create": "g6_mission_create", "status": "g6_mission_status", "submit": "g6_mission_submit",
          "accept": "g6_mission_clarify"}
MCP_GUIDANCE = {
    "confirm": "Call g6_mission_confirm; the person answers in the client's dialog.",
    "allow": "Call g6_mission_submit with this mission_id and the repository's folder; the person allows the exact "
             "patch execution grant in the client's dialog. g6_mission_create starts a new mission only.",
    "submit": SUBMIT_HERE,
}
_NAMED = re.compile(r"\bmission_(create|status|submit|accept)\b")
_DIALOG = {"confirm": "call g6_mission_confirm, which asks the person in the client's dialog",
           "allow": "call g6_mission_submit with this mission_id and the repository's folder, which asks the person "
                    "for the exact patch execution grant in the client's dialog"}
#: The library's fixed terminal instruction for a person's step (``g6.workforce.runtime``), as it writes it.
_TERMINAL = re.compile(r'(?:confirm it at your terminal: )?`?python -P -m g6\.workforce\.decide (confirm|allow) \S+ '
                       r'--reason "\.\.\."`?')
MAX_CHECKS_STATED = 200
MAX_TEST_FILES = 200


def refused() -> dict | None:
    """The refusal of a tool that runs the repository's code, unless the host allows it."""
    if is_allowed(*SENSITIVE, allowed_sensitive()):
        return None
    return public_instructions(blocked_reply(
        f"[G6_E_SENSITIVE_COMPONENT_DENIED] {WHO} runs the repository's code. "
        "The person must allow it themselves. Tell the person and stop."))


MCP_ACTION_FIELDS = ("next_action", "reuse")
MCP_TOOL_IDS = {"mission_" + name: tool for name, tool in _TOOLS.items()}


def _said_here(text: str) -> str:
    """G6's own words, at a position G6 wrote them, with each step named as this surface offers it (``_TOOLS``,
    ``_DIALOG``, ``SUBMIT_HERE``). Text marked as external data stays as it is, at any position."""
    from g6.core.agent_guidance import is_external

    if is_external(text):
        return text
    named = _NAMED.sub(lambda found: _TOOLS[found[1]], text.replace(coding.OBJECTIVE_INSTRUCTIONS, SUBMIT_HERE))
    return _TERMINAL.sub(lambda found: _DIALOG[found[1]], named)


def _tool_here(action: Any) -> None:
    from g6.core.agent_guidance import is_external

    if (isinstance(action, dict) and isinstance(action.get("tool"), str) and not is_external(action["tool"])
            and action["tool"] in MCP_TOOL_IDS):
        action["tool"] = MCP_TOOL_IDS[action["tool"]]


def _here(value: Any) -> Any:
    """``value`` with each step named as this surface offers it, at the positions the mission library writes them
    (root ``next_action`` / ``reuse``, ``clarification.next_action``, root ``more``, the acceptance question of
    ``awaiting_human``, each pull brief's ``instructions`` in ``awaiting_chat``), and the library's fixed terminal
    instruction replaced by the dialog in the result's rendered ``markdown`` (which quotes the unmet requirement G6
    wrote); everything else, caller data and evidence included, stays as it is."""
    if not isinstance(value, dict):
        return value
    result = deepcopy(value)
    for field in MCP_ACTION_FIELDS:
        _tool_here(result.get(field))
    clarification = result.get("clarification")
    if isinstance(clarification, dict):
        _tool_here(clarification.get("next_action"))
    if isinstance(result.get("more"), str):
        result["more"] = _said_here(result["more"])
    for waiting in result.get("awaiting_human") if isinstance(result.get("awaiting_human"), list) else ():
        if isinstance(waiting, dict) and waiting.get("kind") == "acceptance" and isinstance(waiting.get("question"), str):
            waiting["question"] = _said_here(waiting["question"])
    for brief in result.get("awaiting_chat") if isinstance(result.get("awaiting_chat"), list) else ():
        if isinstance(brief, dict) and isinstance(brief.get("instructions"), str):
            brief["instructions"] = _said_here(brief["instructions"])
    shown = result.get("result")
    if isinstance(shown, dict) and isinstance(shown.get("markdown"), str):
        from g6.core.agent_guidance import is_external

        if not is_external(shown["markdown"]):
            shown["markdown"] = _TERMINAL.sub(lambda found: _DIALOG[found[1]], shown["markdown"])
    return result


def reply(found: dict, *, control_id: str | None = None) -> dict:
    """``found`` in the library envelope: the state a closed mission reached, a ``qualified-draft`` while it is open."""
    from g6.core.external_data import detached
    found, sources, _ = detached(found)
    said = said_state(found) if found.get("completion_state") else "qualified-draft"
    if said == "blocked-escalated":
        shown = card(None, "G6_E_BLOCKED", f"{WHO} reported blocked-escalated: {found.get('result')}"[:500])
    else:
        shown = None if said == "verified" else card(None, "G6_E_QUALIFIED_DRAFT",
                                                     (found.get("review") or {}).get("said") or DRAFT)
    envelope = door_envelope(said, who=WHO, value=found, warning_card=shown, run_id=str(found.get("mission_id") or ""))
    state = envelope["completion_state"]
    value = {"ok": state != "blocked-escalated", **corrected_result(_here(found), state), **envelope}
    controls = {"request_id": envelope["request_id"]}
    # Only the explicit producer callsite knows whether a handle is host-minted
    # or was literally supplied by this client. Result field names establish neither.
    if control_id is not None:
        controls["mission_id"] = control_id
        if envelope["run_id"] == control_id:
            controls["run_id"] = control_id
    value["mcp_guidance"] = dict(MCP_GUIDANCE)
    return host_controls(value, controls, sources=sources)


def _refusal(said: str, code: str = REFUSED) -> dict:
    result = _here(blocked_reply(f"[{code}] {said}"))
    result["mcp_guidance"] = dict(MCP_GUIDANCE)
    result["code"] = code
    return result


def _guarded(work: Callable[[], dict]) -> dict:
    """``work()``, or what refused it as a blocked reply with its code: the exception's declared one, the one leading its
    words (``g6.core.refusals.code_of``), when it is a G6 code by G6's own rule; else ``REFUSED``."""
    try:
        return work()
    except (ValueError, LookupError, OSError, subprocess.SubprocessError) as exc:
        code = code_of(exc)
        return _refusal(str(exc), code if ERROR_CODE_PATTERN.match(code) else REFUSED)


def _bound(shown: list[str], who: str) -> api.Approver:
    """The approver ``g6.workforce.api`` calls: the name the person gave, for exactly the lines they read."""
    return lambda lines: who if list(lines) == shown else None


def _changed(found: repo_tests.Change) -> list[str]:
    """The files ``found`` changes, with what a test run leaves behind left out."""
    return [rel for rel in found.files
            if not bench._IGNORED_PART.intersection(PurePosixPath(rel).parts) and not rel.endswith(".pyc")]


def _name(root: Path) -> str:
    """The repository's name under ``api.repository_dir``: its folder's, and its path's digest, so that two folders of
    one name never share a copy."""
    plain = re.sub(r"[^A-Za-z0-9_.-]", "-", root.name).strip("-_.")[:40] or "repository"
    return f"{plain}-{hashlib.sha256(str(root).encode('utf-8')).hexdigest()[:8]}"


def register(wf: Any, repo: str) -> str:
    """The commit a clean repository stands at, in a git repository of G6's own under ``api.repository_dir``: its name,
    which is what a mission takes. The agent's tree stays the person's folder. Git carries the commit and nothing else:
    no ignored file, no configuration, no hook; and this one command may use the one transport that stays on this
    computer."""
    root = repo_tests.checked_repo(repo)
    changed = _changed(repo_tests.change(root, "HEAD"))
    if changed:
        raise repo_tests.RepoRefused("G6_E_GIT_REPO_DIRTY", DIRTY.format(files=", ".join(shown(rel) for rel in changed[:10])))
    target = api.repository_dir(wf) / _name(root)
    target.mkdir(parents=True, exist_ok=True)
    with git_env.safe_git(root) as env:
        local = {**env, "GIT_ALLOW_PROTOCOL": "file"}
        for args in (("init", "-q"), ("fetch", "-q", "--no-tags", "--depth=1", str(root), "HEAD"),
                     ("reset", "-q", "--hard", "FETCH_HEAD"), ("clean", "-qfdx")):
            subprocess.run([git_env.git_program(), "-C", str(target), *args], env=local, check=True,
                           capture_output=True, timeout=git_env.GIT_TIMEOUT_S)
    return target.name


def execution(repo: str) -> dict:
    """What ``g6_mission_create`` needs before its dialog: the ``name`` under ``api.repository_dir``, and ``question``
    and ``lines`` when no person has allowed this revision's code yet. A blocked reply when it cannot begin."""
    def work() -> dict:
        wf = api.bind()
        # Create always starts from a clean commit; existing missions never select its grant.
        name = register(wf, repo)
        terms = coding.execution_terms(wf, name)
        if coding.execution_allowed(wf, name, terms["revision"], terms["digest"]):
            return {"name": name}
        question = [f"Folder: {repo}", *terms["lines"], IN_PLACE, NAME]
        return {"name": name, "lines": terms["lines"], "question": "\n".join(question)}

    return _guarded(work)


def _patch_execution(wf: Any, root: Path, mission_id: str) -> dict:
    """The named open mission's exact frozen snapshot plus the working tree's in-scope patch.

    execution_terms performs the materialization probe before any dialog or recording.
    Neither another open mission nor the checkout's current HEAD selects this grant.
    """
    coding._refuse_links(root)
    mission = wf.missions.get(mission_id)
    standard = coding.frozen(wf, mission_id)
    name = _name(root)
    if (mission["venture_id"] != wf.venture_id or mission["status"] in ("done", "cancelled")
            or not standard or standard["repository"] != name):
        raise ValueError(NOT_WAITING)
    found = repo_tests.change(root, standard["baseline_revision"])
    changed = _changed(found)
    if not changed or found.unseen or found.submodule_changes:
        raise ValueError(NO_CHANGE)
    allowed = standard["permissions"]["files"]
    outside = [rel for rel in changed if rel not in allowed or rel in found.outside_links]
    if outside:
        raise ValueError(OUT_OF_SCOPE.format(files=", ".join(shown(rel) for rel in outside[:10]),
                                            allowed=", ".join(allowed)))
    paths = {rel: repo_tests._disk(root, rel) for rel in changed}
    if any(path is None or not path.is_file() for path in paths.values()):
        raise ValueError("The patch execution grant cannot read every changed file; nothing was granted or run.")
    files = {repo_tests._in(rel): path.read_bytes().decode("utf-8") for rel, path in paths.items()}
    return {"repository": name, "files": files,
            "terms": coding.execution_terms(wf, name, mission_id=mission_id, files=files)}


def submission_execution(mission_id: str, repo: str) -> dict:
    """Preflight submit's grant without running code or using an attempt; only wire args select the mission."""
    def work() -> dict:
        wf = api.bind()
        if wf.runtime.confirmation_pending(mission_id):
            return blocked_reply(UNCONFIRMED)
        terms = _patch_execution(wf, repo_tests.checked_repo(repo), mission_id)["terms"]
        if coding.execution_allowed(wf, terms["repository"], terms["revision"], terms["digest"], mission_id=mission_id):
            return {"mission_id": mission_id}
        return {"mission_id": mission_id, "lines": terms["lines"],
                "question": "\n".join([f"Folder: {repo}", *terms["lines"], IN_PLACE, NAME])}

    return _guarded(work)


def create(name: str, objective: str, *, lines: list[str] | None = None, who: str = "", module: str = "",
           function: str = "", helpers: list[str] | None = None, risk: str = "R2", budget_cents: int = 0) -> dict:
    """Record the person's permission (``lines``, ``who``), when one was asked, and freeze the standard."""
    def work() -> dict:
        wf = api.bind()
        if lines is not None:
            api.allow_execution(wf, name, _bound(lines, who), reason="allowed in the client's dialog")
        found = api.create_coding_mission(wf, objective, name, module=module or None, function=function or None,
                                          helpers=helpers, risk=risk, budget_cents=budget_cents)
        return reply(found, control_id=found.get("mission_id"))

    return _guarded(work)


def clarify(mission_id: str, replay_semantics: str) -> dict:
    """Answer the replay question a mission asks before its standard is frozen. This is no confirmation."""
    return _guarded(lambda: reply(api.answer_clarification(api.bind(), mission_id, replay_semantics),
                                  control_id=mission_id))


def asked(mission_id: str) -> tuple[list[str], str, str] | dict:
    """What the person reads before confirming: the lines ``api.confirm`` shows, the standard's digest, and the dialog's
    whole text. A blocked reply when nothing waits for a confirmation, so no dialog is shown for nothing."""
    def work() -> tuple[list[str], str, str]:
        wf = api.bind()
        if not wf.runtime.confirmation_pending(mission_id):
            raise ValueError(NOTHING_ASKED)
        contract = wf.missions.acceptance(mission_id)
        standard, lines = coding.frozen(wf, mission_id), acceptance.describe(contract)
        scope = standard["scope"]["selected"]
        question = [f"Confirm what counts as done for: {wf.missions.get(mission_id)['objective']}",
                    f"Scope: {scope['module']} / {scope['function']}. {coding.access_reason(standard)}".rstrip(),
                    *lines, f"Standard digest: {contract.sha256}.",
                    "G6 then runs the repository's tests, and later checks each patch against this. Merging stays your "
                    "own separate decision.", NAME]
        return lines, contract.sha256, "\n".join(question)

    return _guarded(work)


def confirm(mission_id: str, lines: list[str], sha: str, who: str) -> dict:
    """Record the person's confirmation of the standard they read, and start its checks."""
    def work() -> dict:
        wf = api.bind()
        if wf.missions.acceptance(mission_id).sha256 != sha:
            raise ValueError(STANDARD_CHANGED)
        try:
            return reply(api.confirm(wf, mission_id, _bound(lines, who), reason="confirmed in the client's dialog"),
                         control_id=mission_id)
        except api.NotConfirmed as exc:
            raise ValueError(LINES_CHANGED) from exc

    return _guarded(work)


def _stated(wf: Any, mission_id: str, standard: dict) -> tuple[list[dict], list[str]]:
    """The frozen tests as ``review_patch`` takes them: the requirement's checks are those the baseline reproduced
    failing (an old test that passes at the base commit says nothing of the change, so a requirement of those alone
    could never be supported), up to ``Requirement``'s limit, and the rest must keep passing as extra tests. With none
    reproduced, every test is stated. A check the premortem constructed exists only in the frozen copy: the bench runs
    it."""
    frozen = list(standard.get("original_required_tests", standard["required_tests"]))
    ran = coding._reproduction(wf, mission_id).get("tests") or {}
    failing = [node for node in frozen if ran.get(node) is False] or frozen
    checks = failing[:MAX_CHECKS_STATED]
    objective = wf.missions.get(mission_id)["objective"]
    return [{"id": "standard", "text": objective, "checks": checks}], [node for node in frozen if node not in checks]


def _reviewed(wf: Any, mission_id: str, found: dict) -> dict:
    """``found`` with the patch review of the mission's latest proposal, when it had one."""
    review = coding.last_review(wf.missions, wf.ledger, mission_id)
    return {**found, "review": review} if review else found


def submit(mission_id: str, repo: str, *, claim: str = "", timeout_s: int = 300,
           lines: list[str] | None = None, who: str = "") -> dict:
    """The check step: ``review_patch`` on the agent's working tree, then the same text to the mission with what the
    review found (``HELD`` holds it back, as the module says). An unconfirmed mission, a change outside the standard's
    permission and a review that refused leave the mission as it was, and use no attempt."""
    def work() -> dict:
        wf = api.bind()
        if wf.runtime.confirmation_pending(mission_id):
            return blocked_reply(UNCONFIRMED)
        if not any(spec.key == "patch" for spec in wf.runtime.awaiting(mission_id)):
            raise ValueError(NOT_WAITING)
        patch = None
        if lines is not None:
            # Capture after the dialog, before recording anything. Only the displayed
            # digest can be granted; these captured files are the submission payload.
            # Later snapshots check freshness, never replace the captured patch bytes.
            root = repo_tests.checked_repo(repo)
            artifact = digest(repo_tests.snapshot(root))
            patch = _patch_execution(wf, repo_tests.checked_repo(repo), mission_id)
            terms = patch["terms"]
            if digest(repo_tests.snapshot(root)) != artifact:
                raise ValueError(PATCH_CHANGED)
            if lines:
                if terms["lines"] != lines:
                    raise ValueError(PATCH_CHANGED)
            elif not coding.execution_allowed(wf, terms["repository"], terms["revision"], terms["digest"],
                                              mission_id=mission_id):
                raise ValueError(LINES_CHANGED)
            if digest(repo_tests.snapshot(root)) != artifact:
                raise ValueError(PATCH_CHANGED)
        standard = coding.frozen(wf, mission_id)
        root, base = repo_tests.checked_repo(repo), standard["baseline_revision"]
        if patch is not None:
            files = dict(patch["files"])
        else:
            found, allowed = repo_tests.change(root, base), standard["permissions"]["files"]
            changed = _changed(found)
            # A link leaving the repository is never read in G6's own process.
            outside = [rel for rel in changed if rel not in allowed or rel in found.outside_links]
            if outside:
                return blocked_reply(OUT_OF_SCOPE.format(files=", ".join(shown(rel) for rel in outside[:10]),
                                                          allowed=", ".join(allowed)))
            if not changed:
                return blocked_reply(NO_CHANGE)
            paths = {rel: repo_tests._disk(root, rel) for rel in changed}
            unopened = [rel for rel in changed if paths[rel] is None]
            if unopened:
                raise repo_tests.RepoRefused("G6_E_GIT_COMMAND_FAILED", UNOPENED.format(
                    files=", ".join(shown(rel) for rel in unopened[:10])))
            files = {repo_tests._in(rel): paths[rel].read_bytes().decode("utf-8") for rel in changed}
            artifact = digest(repo_tests.snapshot(root))
        reviewed = check_patch(wf, root, base, artifact, standard, patch is not None)
        if patch is not None and digest(repo_tests.snapshot(root)) != artifact:
            raise ValueError(PATCH_CHANGED)
        assessment = reviewed.get("assessment")
        if not isinstance(assessment, dict):
            return reviewed
        outcome = assessment.get("outcome")
        kept = {"outcome": outcome, "artifact_digest": reviewed.get("artifact_digest"), "held": outcome in HELD,
                "reasons": [r.get("code") for r in assessment.get("reasons") or [] if isinstance(r, dict)]}
        # Record consent only after review, with a fresh tree and the exact dialog binding.
        # Grant and submit the captured files; never rebuild the payload from disk.
        captured_granted = patch is not None and not lines

        def submit_patch() -> dict:
            nonlocal captured_granted
            # Grant-time refusals belong to the mission reply too: the review already ran.
            if patch is not None and lines:
                def fresh() -> None:
                    if digest(repo_tests.snapshot(root)) != artifact:
                        raise ValueError(PATCH_CHANGED)
                    # Keep the base awaiting admission, including awaiting_plan.
                    state = wf.missions.get(mission_id)["status"]
                    if state in ("closing", "done", "cancelled") or not any(
                            spec.key == "patch" for spec in wf.runtime.awaiting(mission_id)):
                        raise ValueError(NOT_WAITING)

                api.allow_execution(wf, patch["repository"], _bound(lines, who),
                                    reason="allowed in the client's dialog", mission_id=mission_id, files=patch["files"],
                                    before_record=fresh)
                captured_granted = True
            return reply(_reviewed(wf, mission_id, api.submit_patch(wf, mission_id, files, review=kept)),
                         control_id=mission_id)

        mission = _guarded(submit_patch)
        if mission["completion_state"] == "blocked-escalated":
            reviewed = {**reviewed, "ok": False, "completion_state": "blocked-escalated",
                        "reliability_label": "blocked-escalated"}
        if captured_granted:
            note = "Results describe the granted captured patch."
            # This read only qualifies the disclosure; submission has already happened.
            # An unreadable live tree establishes neither equality nor a difference.
            try:
                live = repo_tests.snapshot(root)
                if "unreadable" in live.values():
                    raise OSError("The live snapshot contains unreadable files.")
                differs = digest(live) != artifact
            except Exception:
                note += " The live tree could not be read; comparison with the captured patch is unavailable."
            else:
                if differs:
                    note += " The captured patch differs from the live tree."
            # finish retains the mission reply in both compact and full output.
            mission = {**mission, "captured_patch": {"digest": terms["digest"], "note": note}}
        return {**reviewed, "mission": mission}

    def check_patch(wf: Any, root: Path, base: str, artifact: str, standard: dict, captured: bool) -> dict:
        requirements, tests = _stated(wf, mission_id, standard)
        task = wf.missions.get(mission_id)["objective"]
        if captured and digest(repo_tests.snapshot(root)) != artifact:
            raise ValueError(PATCH_CHANGED)
        return review_reply.review(root, task=task, requirements=requirements, tests=tests, claim=claim,
                                   base=base, timeout_s=timeout_s, expected_artifact_digest=artifact)

    return _guarded(work)


def finish(found: Any, job_id: str) -> Any:
    """What ``metaharness_job`` returns for a finished submission: the review's compact reply, and the mission's."""
    shown = review_reply.finish(found, job_id)
    return {**shown, "mission": found["mission"]} if isinstance(found, dict) and "mission" in found else shown


def status(mission_id: str, detail: str = "summary") -> dict:
    def work() -> dict:
        wf = api.bind()
        return reply(_reviewed(wf, mission_id, api.status(wf, mission_id, detail)), control_id=mission_id)

    return _guarded(work)


def certificate(mission_id: str) -> dict:
    """The certificate, with the patch review beside it: its digest binds its fields, as ``certificate_gaps`` says."""
    def work() -> dict:
        wf = api.bind()
        return reply(_reviewed(wf, mission_id, {"mission_id": mission_id,
                                                "certificate": api.certificate(wf, mission_id)}), control_id=mission_id)

    return _guarded(work)


def premortem(repo: str, task: str, intent: dict | None = None) -> dict:
    """Before the work, from what the caller gave and the repository's files read as text: nothing runs. The intent
    contract, a proposed standard of done (a requirement that names one of the repository's test files has it as its
    stated check; any other is not established), candidate behaviours (``candidate_standard``: the task's own Python,
    statically mapped tests and, where consent allows, the default model through the shared semantic reader), the
    competing ways the task can fail and at most three questions. Retained for the exact task's Stop review as
    proposals only; nothing here is frozen. Only a mission's confirmed standard or g6_confirm_behaviour gives
    expectations authority."""
    if not task.strip():
        return blocked_reply("[G6_E_INPUT_VALIDATION] task must say what the change is for")
    try:
        root = repo_tests.checked_repo(repo)
        given = verification_search.intent_contract(intent) if intent is not None else None
    except repo_tests.RepoRefused as exc:
        return blocked_reply(f"[{exc.code}] {exc}")
    except ValueError as exc:
        return blocked_reply(f"[G6_E_INPUT_VALIDATION] intent: {exc}")

    def work() -> dict:
        from g6.harness import premortem_store

        found = premortem_body(root, task, given)
        contract, mapped, explicit = found["contract"], found["mapped"], found["standard"]
        # Candidate behaviours (0.3.0 deferral 6b): from the task's own Python, the repository's tests read statically
        # and the shared semantic reader, each with its origin. None is a requirement: only the caller states one, or
        # the person confirms the one question through g6_confirm_behaviour, whose answer marks its candidate stated.
        from g6.harness import candidate_standard
        from g6.harness.question_store import StoreUnreadable
        from g6.mcp import behaviour
        try:
            confirmed = behaviour.enforced(repo, task)
        except StoreUnreadable as exc:   # as g6_review_patch refuses it: an unreadable answer is never "none given"
            return blocked_reply(str(exc))
        candidates = candidate_standard.with_confirmed(candidate_standard.build(root, task), confirmed)
        question = candidates["question"]
        # at most three questions in all; the behaviour question, which has competing outcomes, comes first (the
        # body's own questions are the first three of its list, so none the tool would show is lost)
        questions = list(dict.fromkeys([*([question["text"]] if question else []),
                                        *found["questions"]]))[:verification_search.MAX_QUESTIONS]
        premortem_store.save(root, task, contract)
        shown = card(None, "G6_E_QUALIFIED_DRAFT", "g6_premortem: a proposal; nothing in it has been checked")
        return {"ok": True, "intent": contract.model_dump(mode="json"),
                "standard": [*explicit, *candidates["standard"]], "intent_standard": explicit,
                "hypotheses": found["hypotheses"], "questions": questions, "question": question,
                "test_files": found["tests"][:MAX_TEST_FILES], "unknowns": [*mapped.unknowns, *candidates["unknowns"]],
                "model_calls": candidates["model_calls"], "mechanisms": candidates["mechanisms"],
                **door_envelope("qualified-draft", who="g6_premortem", warning_card=shown)}

    return _guarded(work)


__all__ = ["asked", "certificate", "clarify", "confirm", "create", "execution", "finish", "premortem",
           "premortem_body", "refused", "register", "reply", "status", "submission_execution", "submit"]
