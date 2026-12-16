# SPDX-License-Identifier: Apache-2.0
"""Default Stop review policy, additive to the certificate-bound sharing rules."""
from __future__ import annotations

import json
import re
from contextlib import contextmanager
from pathlib import Path

from g6.core import cloud_consent as cloud, consent_callers as consent, host_models, keys
from g6.core.decoder_limits import json_value
from g6.core.llm import LLMError, model_calls_disabled

BLOCK_LINE = "G6_LOOP_BLOCK"
HOSTS = {"anthropic:claude_code": "claude_code", "openai:codex": "codex"}


def other_provider(provider: str) -> str:
    return {"anthropic:claude_code": "openai:codex", "openai:codex": "anthropic:claude_code"}.get(provider, "")


def blocking_enabled() -> bool:
    return (keys.read().get(BLOCK_LINE) or "").strip().lower() != "off"


@contextmanager
def client_scope(provider: str, repo: str, task: str, said: str = ""):
    """Only the hook's checked task and repository establish this calling client's scope."""
    with cloud.collect_sources() as capture:
        capture.client = (provider, object())
        capture.client_roots = (Path(repo),)
        capture.client_arguments = {"repo": repo, "task": task}
        capture.supplied.update(cloud.input_source(text) for text in (task, " ".join(said.split())) if text)
        cloud.client_repository(repo)
        capture.review_repository = cloud.repository_source(repo)
        yield capture


def _client():
    capture = cloud.calling_capture()
    return capture.client[0] if capture is not None and capture.client is not None else ""


def _enabled() -> bool:
    filed = keys.read()
    # Completion defaults never opt an explicit non-host provider into sign-in spending.
    return (not model_calls_disabled(filed=filed)
            and (filed.get("G6_LLM_PROVIDER") or "auto").strip().lower() in ("auto", *HOSTS.values()))


def default_scout():
    """Tool-less generation on the explicitly approved calling host only."""
    name = HOSTS.get(_client())
    filed = (keys.read().get("G6_LLM_PROVIDER") or "auto").strip().lower()
    if not name or not _enabled() or filed != name:
        return None
    caller = consent.guard(host_models.CALLERS[name]())
    try:
        caller.locate()
    except LLMError:
        return None

    def scout(prompt, cwd, where, seconds):
        from g6.harness.completion_loop import _clock

        deadline = _clock() + seconds
        # These bytes come from the existing base-copy producer, not the live patch.
        files, size = [], 0
        for path in sorted(cwd.rglob("*.py")):
            if path.is_symlink() or not path.resolve().is_relative_to(cwd.resolve()):
                continue
            if path.stat().st_size > 100_000:
                continue
            body = path.read_text(encoding="utf-8", errors="replace")
            size += len(body)
            if size > 100_000:
                break
            files.append(f"{path.relative_to(cwd).as_posix()}:\n{body}")
        prompt = prompt + "\n\nBase files:\n" + "\n\n".join(files)
        seconds = deadline - _clock()
        if seconds <= 0:
            raise LLMError("no time left for scout; request not sent")
        caller.timeout = seconds
        raw = caller.complete(
            'G6_SCOUT_JSON: Write probes without tools. Return only JSON with "tree" (the requested tree object) '
            'and "probes" (a mapping of test_*.py basenames to Python source). Never run code. '
            'Use the supplied base files. Follow the requested cross-product and random-case counts.',
            prompt)
        try:
            data = json_value(raw)
        except ValueError as exc:
            raise LLMError("G6 scout returned invalid JSON") from exc
        if not isinstance(data, dict) or not isinstance(data.get("tree"), dict) or not isinstance(data.get("probes"), dict):
            raise LLMError("G6 scout returned no tree/probes object")
        probes = data["probes"]
        if len(probes) > 12:
            raise LLMError("G6 scout returned too many probe files")
        for name, source in probes.items():
            if (not isinstance(name, str) or not re.fullmatch(r"test_[A-Za-z0-9_]+\.py", name)
                    or not isinstance(source, str)):
                raise LLMError("G6 scout returned an invalid probe filename/source")
        from g6.harness import completion_record

        completion_record.replace_bytes(where / "tree.json", json.dumps(data["tree"]).encode("utf-8"))
        for name, source in probes.items():
            completion_record.replace_bytes(where / "probes" / name, source.encode("utf-8"))
        return "probes generated without tools"

    return scout


def review_scope(repo):
    return "review:" + cloud.repository_source(repo).split(":", 1)[1]


def task_source(repo, text, item="task", *, review=False):
    """Hook-owned task/completion text keeps its repository's review-purpose provenance when retained."""
    capture = cloud.calling_capture()
    repository = cloud.repository_source(repo)
    scope = ("review-task:" + repository.split(":", 1)[1]
             if review or capture is not None and capture.review_repository == repository
             else cloud.input_source(text))
    return cloud.Source.text(scope, item, text)


def _granted(scope: str, provider: str) -> bool:
    """The person's grant of ``scope`` to ``provider``; a sharing state G6 cannot read grants nothing."""
    try:
        return cloud.is_granted(scope, provider)
    except (RecursionError, MemoryError):
        return False


def review_scopes():
    capture = cloud.calling_capture()
    args = capture.client_arguments if capture is not None else None
    if not args or not args.get("repo") or not args.get("task"):
        return ()
    return (review_scope(args["repo"]),)


def default_critic():
    provider = other_provider(_client())
    scopes = review_scopes()
    if (not provider or not scopes or not _enabled()
            or (keys.read().get("G6_LOOP_CRITIC") or "").strip().lower() in ("off", "none")
            or not all(_granted(scope, provider) for scope in scopes)):
        return None
    caller = consent.guard(host_models.CALLERS[HOSTS[provider]](timeout=600))
    try:
        caller.locate()
    except LLMError:
        return None
    return caller


def investigator_factory(provider: str, caller=None):
    """Reuse the Stop critic's guarded caller, or obtain one under exactly its default checks."""
    from g6.harness import investigator

    scopes = review_scopes()
    if (provider != other_provider(_client()) or provider not in HOSTS or not scopes or not _enabled()
            or (keys.read().get("G6_LOOP_CRITIC") or "").strip().lower() in ("off", "none")
            or not all(_granted(scope, provider) for scope in scopes)):
        return None
    caller = default_critic() if caller is None else caller
    if caller is None:
        return None
    caller = consent.guard(caller)
    if consent.destination(caller).provider != provider:
        return None
    family = "codex" if provider == "openai:codex" else "claude"
    return investigator.SessionFactory({family: lambda: investigator.CompletionSession(caller, family)})


def consent_notice() -> str:
    provider = other_provider(_client())
    if not provider:
        return "No independent host family is available for this calling client."
    if not _enabled():
        return "Default sign-in reviews are off under the person's model settings; the model-free checks still run."
    if (keys.read().get("G6_LOOP_CRITIC") or "").strip().lower() in ("off", "none"):
        return ("Independent review is off (G6_LOOP_CRITIC in the person's key file). "
                "Remove that override to turn it on within the person's repository review grant.")
    scopes = review_scopes()
    missing = [scope for scope in scopes if not _granted(scope, provider)]
    notice = cloud.suspension_notice(provider)
    instruction = (f'call g6_cloud_grant(source="{scopes[0]}", provider="{provider}") '
                   "and let the person answer in the client's dialog" if scopes else
                   "start a review in a checked repository")
    if notice and missing:
        return f"Independent review is off. {notice} To turn it on, {instruction}."
    if missing:
        return (f"Independent review needs the person's one-time yes for {provider} in this repository: {instruction}. "
                "One dialog covers this repository's files, each task's text (including future tasks), and the model "
                "inputs G6 builds for reviews of this repository's changes. "
                "Only the person answers; no terminal prompt or agent answer grants sharing.")
    return f"Independent review uses {provider} when installed, within the person's repository review grant."


def repair_evidence(assessment: dict) -> str:
    """Only the review's authoritative reproduced-check bucket can hold a Stop."""
    found = ((assessment.get("completion") or {}).get("defects_reproduced") or {}).get(
        "stated_and_repository_checks", [])
    lines = []
    omitted = []
    for one in found:
        from g6.harness import authority

        if (assessment.get("outcome") == "defect_detected" and one.get("code") in authority.DEFECT_CODES
                and one.get("provenance") == "investigator"):
            from g6.harness.completion_loop import _displayable_reproductions, _reproduction_omission_text
            from g6.harness.patch_report import _pytest_argument

            kept, _ = _displayable_reproductions([one.get("reproduction") or {}])
            if not kept:
                omitted.append(one.get("reproduction") or {})
                continue
            probe = (one.get("reproduction") or {}).get("probe") or {}
            if probe.get("path"):
                lines.append(f"{one['code']}: {probe.get('id', '')}\n"
                             f"Reproduce: python -m pytest {_pytest_argument(probe['path'])}")
            continue
        if one.get("code") not in ("check_failed", "derived_test_regressed", "confirmed_expectation_failed"):
            continue
        reproduction = one.get("reproduction") or {}
        node = reproduction.get("command") or reproduction.get("node") or one.get("check")
        if node:
            lines.append(f"{one['code']}: {one.get('check', node)}\nReproduce: {node}")
    if omitted:
        lines.append(_reproduction_omission_text(omitted) + ".")
    return "\n\n".join(lines)


def stop_policy(run: Path, step, *, said: str):
    """A final model-free finding uses the same repair budget as the model loop."""
    from g6.harness import completion_loop as loop

    if not blocking_enabled():
        return loop.Step(loop.STOP, (step.text or step.note) +
                         f"\n\nBlocking is off ({BLOCK_LINE}=off in {keys.path()}).",
                         code=step.code, note=step.note, ending=step.ending,
                         completion_digest=step.completion_digest)
    if step.action != loop.STOP or step.note == loop.ALREADY_ENDED:
        return step
    state = loop._load(run)
    evidence = repair_evidence(state.get("final_assessment") or {})
    if not evidence:
        return step
    used = state.get("check_repairs", 0) + sum(one.get("tree") is not None for one in state.get("rounds", []))
    if used >= loop.MAX_REPAIRS:
        report = (step.text or step.note) + "\n\nThe repair limit was reached; the defect remains open."
        return loop._finish(run, state, report, step.code, "open", patch=state.get("ended_patch", ""))
    if loop.asks(said):
        return step
    state["check_repairs"] = state.get("check_repairs", 0) + 1
    # A repair of a model-free finding must get a new review, even after a clean critic.
    for key in ("done", "reviewed", "started"):
        state.pop(key, None)
    reply = loop.Step(loop.CONTINUE, f"G6 reproduced a defect. Repair it and review again.\n\n{evidence}")
    loop._revise_finish(run, state, reply)
    return reply


def prompt_notice(session: Path, repo: str, task: str, client: str) -> str:
    try:
        if (keys.get("G6_HINTS") or "").strip().lower() == "off" or not _enabled():
            return ""
        marker = session / ".review_consent_hint"
        if marker.exists():
            return ""
        provider = {"claude": "anthropic:claude_code", "codex": "openai:codex"}.get(client, "cloud:unknown")
        with client_scope(provider, repo, task):
            text = consent_notice()
        from g6.harness import completion_record

        completion_record.replace_bytes(marker, b"")
        return text
    except Exception:  # noqa: BLE001 - an optional hint must never hold the prompt
        return ""
