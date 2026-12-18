# SPDX-License-Identifier: Apache-2.0
"""g6-mcp — a stdio MCP server exposing G6's progressive discovery surface.

72 tools: six discovery tools, ``g6_help``, ``g6_find``, ``g6_describe``, ``g6_invoke``, ``g6_components`` and ``g6_compose``;
``g6_select``, the staged selector: checked next calls for the agent's situation, and a reroute after a refusal
(``g6.mcp.selector``);
``g6_allowances`` for both providers' quota windows and advisory pacing (``g6.allowance``);
``g6_review_patch``, which assesses a Python patch against stated requirements in confined test runs, as a job;
``g6_review_until_clean``, one step of the completion loop for a client the plugin's hook cannot reach (``g6.mcp.review_loop``),
as a job; ``g6_agentic_run``, which runs a confined model substitute after a declared limit or computation failure,
or replaces a successful answer when the caller names a part. Remote admission records provider consent; local
admission records local model; process callers record allowed in code; refusal records refused by the consent check.
The original answer stays beside the substitute (``g6.mcp.agentic``);
``g6_premortem`` and six ``g6_mission_*`` tools (``_create``, ``_clarify``, ``_confirm``, ``_submit``, ``_status``,
``_certificate``) for a coding mission (``g6.mcp.mission``), where what a person allows and confirms goes through the
client's own dialog and nowhere else, and the check step is the patch review; ``g6_confirm_behaviour``, one behaviour
question about a task shown in the client's own dialog, whose confirmed answer each later ``g6_review_patch`` of the
task enforces (``g6.mcp.behaviour``); six ``g6_improve_*`` tools (``_start``,
``_stop``, ``_status``, ``_enrol``, ``_resume``, ``_demote``) for the self-improvement loop (``g6.mcp.improve``), whose
start, enrolment, resumption and take-back ask the person the same way and whose stop asks nobody; and
thirteen meta-harness tools (``metaharness_start``, ``_confirm``, ``_propose_code``, ``_evaluate_start``, ``_job``, ``_run``,
``_inspect``, ``_propose``, ``_evaluate``, ``_decide``, ``_diagnose``, ``_approve``, ``_rollback``) for the workflows
declared in the file ``G6_METAHARNESS`` names, where confirmation, approval and rollback ask the person through the
client, including in the proposing session, and a failed attempt carries its recovery (``g6.metaharness.surface``).
Four sharing tools (``g6_cloud_grant``, ``g6_cloud_revoke``, ``g6_cloud_grants``, ``g6_disclosures``)
use client-dialog grants and a source/provider disclosure ledger (``g6.mcp.cloud_consent``).
Eleven Context Engine tools (``g6_knowledge_add``, ``g6_knowledge_sources``, ``g6_knowledge_search``,
``g6_knowledge_context``, ``g6_knowledge_passage``, ``g6_knowledge_count``, ``g6_knowledge_refresh``,
``g6_knowledge_job``, ``g6_knowledge_revoke``, ``g6_knowledge_delete``, ``g6_knowledge_paths``) index folders the person accepts in the client's
dialog, on their machine, and return cited, re-read passages only from sources shared with the client's provider
(``g6.mcp.knowledge``).
Three workflow-record tools (``g6_workflow_export``, ``g6_workflow_correct``, ``g6_workflow_delete``) let the person look at,
correct and delete what G6 recorded about its own review work, through files they open and the client's own dialog;
``g6_suggestion_decide`` asks the person to adopt, dismiss or reopen one suggestion G6 showed, and takes no decision
itself; ``g6_record`` reads back the record's counts, findings and events by the event ids the card at done cites;
``g6_feedback`` keeps feedback the person volunteers and, only if they opted in, may ask them one question a
week in the client's dialog (``g6.mcp.workflow``).
``g6_learning_history`` reads local check-result metadata and offers forgetting through the client's dialog.
Twelve distillation routes (``g6.mcp.distill``): ``g6_failure_record`` records field failures;
``g6_distill_start`` and ``g6_distill_job`` manage training-only synthesis jobs; ``g6_library`` and
``g6_library_decide`` inspect methods and request library decisions; ``g6_self_model`` and ``g6_simulate``
read measured state and predict without granting authority; ``g6_extend`` records capability requests;
``g6_research_start``, ``g6_research_stop``, ``g6_research_status`` and ``g6_research_digest`` control
bounded host research. Research needs owner authority and trusted host capabilities.
A client lists each tool with a short description; the server's instructions name the tool families, and
``g6_describe`` of a family gives its members with call templates, of a tool its full description
(``g6.mcp.families``).
Install
with ``pip install "g6[mcp] @ git+https://github.com/basicisabc1994/g6solver"`` and register with ``claude mcp add g6 -- g6-mcp`` (or, for Codex,
``codex mcp add g6 -- g6-mcp``). There is no account, key or network service.

G6 uses the calling Claude Code / Codex sign-in by default when installed, then the other installed host, then
plain code. A key-file ``G6_LLM_PROVIDER=none`` opts out; a different provider asks first.
``g6_invoke`` resolves the model per call and gives it only to a component that declares ``__g6_model__``.
With neither host installed, a model step says so; the agent can do that step and call its check.

Ops a component marks sensitive (they run a program on your machine, reach the network or change it) are refused on
this surface unless the person who runs the server lists them in ``G6_MCP_SENSITIVE``, a comma-separated list of
component names (``lean``) or single ops (``lean.check_proof``), set where the server is registered, for example
``claude mcp add g6 -e G6_MCP_SENSITIVE=lean -- g6-mcp``. There is no wildcard, and the agent cannot set it: the
server reads it from its own environment. The meta-harness tools that run a workflow's code are sensitive too:
``metaharness.run``, ``metaharness.evaluate_start`` and ``metaharness.evaluate`` (``metaharness`` for all three); and
a workflow runs only once a person confirmed it, which G6 records under its state folder, so a confirmation a
project's files carry does not count. The mission tools that run a repository's code ask for ``workforce.mission``
(``workforce`` for all), and ``g6_improve_start`` for ``metaharness.improve`` (``metaharness`` covers it too).
``g6_describe`` says which sensitive ops this server allows once the person shares host_configuration. Before you list
one, know this (the refusal says it too): Where no operating-system boundary can confine it (macOS, Linux without
bubblewrap, and Windows before the one-time access grant), G6 refuses to run untrusted code for you (a patch, a
generated script, a repository's tests) unless you allow it once with g6 setup. Code you allow then has your own
rights: it can read your key file ~/.g6/.env and your other files, and its network guard works inside Python only. You
are responsible for what you run.

Every ``g6_invoke`` reply carries the library envelope (``completion_state``, ``warning_card``,
``evidence``, ``request_id``, ``run_id``) beside ``ok`` and ``result`` / ``error`` (``g6.core.door``). The door
never raises a state: a failure is ``blocked-escalated`` with its ``G6_E_*`` code; a result is the state its
component reported, ``qualified-draft`` when it reported none, and ``verified`` only when G6's own code re-runs a
check at the door and reproduces it. Any other ``verified`` is held at ``qualified-draft`` with a
``G6_E_PROMOTION_LAW`` card and ``claimed_completion_state``, and the ``result`` copy says the same. ``ok`` is false
whenever the reply's state is ``blocked-escalated``: with no result, ``error`` says why; with a blocked result, its card
does. G6 re-checks artifacts with its own code; it does not defend against malicious code in its own process.
"""
from __future__ import annotations

from g6.core.decoder_limits import json_value as _decode_json

import asyncio
import json
import os
import uuid
from typing import Any

from g6.core.decoder_limits import decode, is_undecodable_record
from g6.mcp._stdio import capture_stdout

_DENIED = "[G6_E_SENSITIVE_COMPONENT_DENIED]"

# Keep the public surface from before the door/consent imports became lazy.
__all__ = [
    "annotations", "asyncio", "json", "os", "uuid", "Any", "capture_stdout",
    "SENSITIVE_ENV", "allowed_sensitive", "public_instructions",
    "describe_reply", "invoke_reply", "QUIET", "build_server", "main",
]
_LAZY_NAMES = ("SENSITIVE_ENV", "allowed_sensitive", "_allowed", "public_instructions")


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(_LAZY_NAMES))


def __getattr__(name: str) -> Any:
    # Preserve existing exports without importing Pydantic before the owned
    # server entry can install its warning policy. Library imports set no policy.
    if name in ("SENSITIVE_ENV", "allowed_sensitive", "_allowed"):
        from g6.core import door

        return getattr(door, "is_allowed" if name == "_allowed" else name)
    if name == "public_instructions":
        from g6.mcp.consent_controls import public_instructions

        return public_instructions
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def _denial_for_agent(reply: dict[str, Any]) -> None:
    """Compatibility entry point; every reply uses the same agent filter."""
    from g6.core.agent_guidance import reply_for_agent

    filtered = reply_for_agent(reply)
    reply.clear()
    reply.update(filtered)


def describe_reply(component: str, *, allow_sensitive: frozenset[str] | None = None) -> dict[str, Any]:
    """The ``g6_describe`` reply: the component's description and, where it has sensitive ops, which of them this
    server allows."""
    from g6.core import discovery
    from g6.core.door import allowed_sensitive, is_allowed as _allowed

    info = discovery.describe(component)
    sensitive = info.get("sensitive_ops") or []
    if sensitive:
        allow = allowed_sensitive() if allow_sensitive is None else allow_sensitive
        info["sensitive_ops_allowed_here"] = [op for op in sensitive if _allowed(component, op, allow)]
    from g6.core.agent_guidance import reply_for_agent
    return reply_for_agent(info)


def _semantic_reply(function):
    # Keep Pydantic lazy until the owned entry installs its warning policy.
    from functools import wraps

    @wraps(function)
    def observed(*args, **kwargs):
        from g6.core.semantic import reply_scope
        return reply_scope(function)(*args, **kwargs)
    return observed


@capture_stdout
@_semantic_reply
def invoke_reply(component: str, op: str, params_json: str = "{}", *, registry: Any = None,
                 allow_sensitive: frozenset[str] | None = None) -> dict[str, Any]:
    """The ``g6_invoke`` reply: the component's answer (or why there is none) inside the library envelope, through the
    checked call ``g6 invoke`` and ``g6.invoke`` share (``g6.core.door.invoke_checked``). A sensitive op runs only when
    ``allow_sensitive`` (by default ``G6_MCP_SENSITIVE``) lists it or its component. A component whose block takes a
    model (``__g6_model__``) is given the calling host by default, resolved for this call; with no model available,
    nothing is passed."""
    from g6.core.door import allowed_sensitive, is_allowed as _allowed
    from g6.core.guidance_builders import blocked_reply, invoke_checked
    from g6.core.agent_guidance import reply_for_agent

    request_id = uuid.uuid4().hex[:12]
    try:
        params = decode(params_json or "{}")
    except json.JSONDecodeError as exc:   # guidance_builders.blocked_reply already filters the reply for the agent
        return blocked_reply(f"[G6_E_INPUT_VALIDATION] params_json is not JSON: {exc}", request_id=request_id)
    except ValueError as exc:
        if not is_undecodable_record(exc):   # a decoder limit: too deep, too large, an integer too long
            raise
        return blocked_reply("[G6_E_INPUT_VALIDATION] params_json: a JSON record exceeds decoder limits",
                             request_id=request_id)
    if not isinstance(params, dict):
        return reply_for_agent(blocked_reply("[G6_E_INPUT_VALIDATION] params_json must be a JSON object", request_id=request_id))
    allow = allowed_sensitive() if allow_sensitive is None else allow_sensitive
    from g6.core.registry import ComponentRegistry, get_registry
    target = registry if registry is not None else get_registry()
    # Keep the certificate-bound registry and block intact. Only the built-in
    # grounding producer gets the advisory reply adapter; custom registries do not.
    from contextlib import nullcontext
    from g6.core import semantic
    from g6.grounding.grounding_block import GroundingBlock
    grounding = (type(target) is ComponentRegistry and component == "grounding" and
                 component in target.names() and target.refs[component].module == "g6.grounding" and
                 target.get_class(component) is GroundingBlock)
    from copy import deepcopy
    original_params = deepcopy(params) if grounding else None
    with semantic.request(llm=None) if grounding else nullcontext():
        reply = invoke_checked(component, op, params, allow=allow, registry=target, request_id=request_id,
                              how_to_allow="This op is sensitive. The person must allow it themselves. "
                                           "Tell the person and stop.")
    if (grounding and isinstance(reply.get("result"), dict) and reply["result"].get("op") == op and
            op in ("check_claim", "check_claims", "coverage")):
        from g6.grounding.advisory import GroundingInput, add_model_readings

        # Only a host-supplied reading caller may spend. Reuse its budget and
        # consent scope; an implicit request remains lexical even when the
        # person configured a default provider for other components.
        data = GroundingInput.model_validate({**original_params, "op": op})
        with semantic.use_request():
            add_model_readings(reply["result"], data)
    if op == "help" and reply.get("ok"):
        from g6.core.agent_guidance import help_for_agent

        result = reply.get("result")
        if isinstance(result, dict):
            result["help"] = help_for_agent(component, result.get("help"), allow_sensitive=allow)
    _denial_for_agent(reply)
    # The host's permission refusal runs no component code. Operations, including
    # a component's own "ops" implementation, retain the component source scope.
    if type(target) is ComponentRegistry and component in target.names():
        module = target.get_module(component)
        sensitive = getattr(module, '__g6_sensitive_ops__', ())
        if op in sensitive and not _allowed(component, op, allow):
            from g6.mcp.consent_controls import public_instructions
            return public_instructions(reply)
    return reply


#: FastMCP's settings G6 gives its own server unless the person set them in the environment (worked examples, W5).
#: FastMCP asks PyPI for its latest version each time a server starts and shows its banner, unless its update check
#: is off; and it reads its settings from a ``.env`` file in the folder the server starts in, which is the project's,
#: where ``FASTMCP_SERVER_AUTH`` names a class it imports and builds while the server is created. ``FASTMCP_ENV_FILE``
#: is read once, when FastMCP is first imported, so it is set before that; the update check is also set on
#: FastMCP's own settings after the import, which holds even where FastMCP was imported first.
QUIET = {"FASTMCP_CHECK_FOR_UPDATES": "off", "FASTMCP_ENV_FILE": os.devnull}


def _quiet() -> None:
    """No network request at start: FastMCP's update check off and no project ``.env``, the person's own choice
    kept."""
    chose = "FASTMCP_CHECK_FOR_UPDATES" in os.environ
    for name, value in QUIET.items():
        os.environ.setdefault(name, value)
    import fastmcp

    if not chose:
        fastmcp.settings.check_for_updates = "off"


def build_server(surface: Any = None) -> Any:
    try:
        _quiet()
        from fastmcp import Context, FastMCP
    except ImportError as exc:  # pragma: no cover - exercised only without the extra
        raise SystemExit("g6-mcp needs the MCP extra: pip install 'g6[mcp] @ git+https://github.com/basicisabc1994/g6solver'") from exc

    from g6.core import discovery
    from g6.core.door import allowed_sensitive
    from g6.mcp.instructions import TEXT

    server = FastMCP("g6", instructions=TEXT)     # when to call G6, before any skill is read
    from g6.mcp.cloud_consent import install, public_tool, register
    install(server)
    from g6.mcp.wire import install as install_wire_tools
    install_wire_tools(server)
    register(server, Context)
    from g6.mcp import knowledge
    knowledge.register(server, Context)   # the Context Engine: the person's own folders, searched locally
    from g6.mcp import learning_history
    learning_history.register(server, Context)

    @server.tool()
    @public_tool
    def g6_help() -> str | dict:
        """How to use G6 from an agent. Call this first."""
        # The wire guard can return a refusal envelope before MCP serialization.
        # Admit that reply alongside the ordinary, unchanged help text.
        from g6.mcp.workflow import HELP as workflow_help
        return discovery.HELP + " " + workflow_help

    @server.tool()
    def g6_allowances(useful_parallel_work: bool = False) -> dict:
        """Read both providers' quota windows and advisory pacing before optional fan-out.

        No model call, launch admission, provider switch or disclosure grant. Codex
        refresh is bounded and asynchronous; hooks/renderers use only cached state.
        Unknown, stale or unbound readings never recommend increased optional use.
        useful_parallel_work is the caller's assertion of useful independent work.
        Claude Code support is not established until a real sanitised capture is checked.
        """
        from g6.allowance import report

        return report(useful_parallel_work=useful_parallel_work)

    from g6.mcp.catalogue import catalogue_reply, host_facts, shown_components, unloadable, unshipped_reply

    @server.tool()
    def g6_components() -> list[str] | dict:
        """Every installed G6 component (an installed extension only once the person shares component_catalogue)."""
        return catalogue_reply(shown_components())

    @server.tool()
    def g6_find(query: str, limit: int = 5) -> list[dict] | dict:
        """Rank components for a task description; empty list means nothing matched."""
        return catalogue_reply(discovery.find(query, limit, names=shown_components()))

    registered: dict[str, Any] = {}      # this server's tools as registered, filled once the last one is

    @server.tool()
    def g6_describe(component: str) -> dict:
        """Maturity, ops and declared dependencies of one component, and, once the person shares host_configuration,
        this computer's facts about it: which of its sensitive ops this server allows, which extras are installed.
        A family name (the server's instructions list them) gives its members, one line each with a call template;
        a tool name gives that tool's full description, which the tool listing shortens."""
        from g6.mcp.families import describe
        guidance = describe(component, registered)   # G6's own built-in text only, before the catalogue gate
        if guidance is not None:
            return guidance
        hidden = unshipped_reply(component)     # a name G6 did not ship, before the person shares component_catalogue
        if hidden is not None:
            return hidden
        try:
            info = describe_reply(component)
        except Exception as exc:    # a built-in that fails to load: G6's words, not the error's text (paths)
            return unloadable(component, exc)
        return host_facts(info)    # this computer's facts only with host_configuration shared

    @server.tool()
    def g6_invoke(component: str, op: str, params_json: str = "{}") -> dict:
        """Run one op of a component. ``params_json`` is a JSON object of the op's parameters. The reply carries
        ``completion_state`` (verified / qualified-draft / blocked-escalated) and a ``warning_card``: read them."""
        return invoke_reply(component, op, params_json)

    @server.tool()
    def g6_compose(composition_json: str) -> dict:
        """Run explicit stages with input mappings (caller.field or 0.field). Strict contracts and honest evidence.
        JSON contains stages [{component, op, inputs?, params?}] and inputs {field: value}. No Python code."""
        from g6.mcp.composition import compose_reply
        from g6.core.guidance_builders import blocked_reply
        try:
            payload = decode(composition_json)
        except json.JSONDecodeError:
            return blocked_reply("[G6_E_INPUT_VALIDATION] composition_json must be JSON")
        except ValueError as exc:
            if not is_undecodable_record(exc):   # a decoder limit: too deep, too large, an integer too long
                raise
            return blocked_reply("[G6_E_INPUT_VALIDATION] composition_json: a JSON record exceeds decoder limits")
        return compose_reply(payload, allow_sensitive=allowed_sensitive())

    _metaharness_tools(server, surface, Context)
    from g6.mcp import selector
    selector.register(server)            # g6_select: the staged selector over G6's own corpus; reads no repository
    from g6.mcp import workflow
    workflow.register(server, Context)   # after the consent egress above: it stays the last thing to touch a reply
    from g6.mcp import families
    families.install(server, registered)  # the listing's short descriptions; touches no reply
    return server


def _metaharness_tools(server: Any, surface: Any, context_type: Any) -> None:
    """The meta-harness tools (META_HARNESS_PLAN.md Phase 6): additive, the Python API's envelopes as JSON. Approval
    and rollback ask the person through the client (MCP elicitation); the agent never supplies the approver."""
    from g6.core.door import allowed_sensitive, is_allowed as _allowed
    from g6.mcp.consent_controls import public_instructions
    from g6.metaharness.surface import Surface, wire_tool

    from g6.mcp.wire import install as install_wire_tools
    install_wire_tools(server)
    mh = surface or Surface()
    from g6.metaharness.jobs import Jobs
    jobs = Jobs()

    @server.tool()
    def g6_review_patch(repo: str, task: str, requirements: list[dict] | None = None, tests: list[str] | None = None,
                        claim: str = "", sources: dict[str, str] | None = None, base: str = "HEAD",
                        expected_artifact_digest: str = "", timeout_s: int = 300, intent: dict | None = None,
                        proposed_checks: list[dict] | None = None, template_instances: list[dict] | None = None,
                        search: dict | None = None, import_roots: list[str] | None = None) -> dict:
        """Assess the working tree's Python patch against base on stated requirements [{id, text, checks: [pytest
        node ids]}] plus extra tests, in confined runs. With requirements omitted and no intent, G6 reads candidate
        behaviours as g6_premortem does and runs their checks as proposals only, shown in assessment.standard; none
        passes or states a requirement (an explicit [] skips this). import_roots (at most 8 folders inside the repository, such as
        "lib") go first on the import path of every run. Optional intent, an intent contract {goal, success_criteria,
        non_goals, failure_criteria, assumptions}: each success criterion becomes a stated requirement, and each
        non-goal or failure criterion a stated obligation to keep behaviour, not established until a requirement
        with the same text states its checks; each assumption is listed with its source (explicit, inferred or
        fallback) and decides nothing. An invalid intent is refused. Optional proposed_checks, at most 20 test files
        you propose, [{id, requirement_id, intent: preserve|change, file: a relative path named test_*.py, source: its
        text, at most 64 kilobytes, test: an optional node identifier in it}]: each runs confined, with no network, in a
        copy of the patch and one of the base commit's code, and is classified (counterexample, fails_on_base_too,
        not_refuted, unconfirmed_failure for a change check that fails on the patch whatever the base gives,
        behaviour_changed or check_error). A check may add explanations, 2 to 4 competing {id, said, predicts}, each
        predicting a different one of those results (never check_error). assessment.explanations reads the result
        against them: consistent with, never the cause, and changes no outcome or requirement.
        A proposed check never passes a requirement: a counterexample or a failure
        of the change gives at most insufficient_evidence, with a reproduction in next_actions: the command G6's run
        amounted to (PYTHONPATH=src where G6 put src on the path, the import roots before the top folder as G6's run
        had them, an empty configuration where the repository has none). Anything else, a conftest or a pytest configuration say, is refused. Optional template_instances,
        counted with proposed_checks within the 20, [{id, template, requirement_id, intent, bindings}], fill G6's
        reviewed templates: example.v1 (a stated input gives a stated result, error or effect), relation.v1 (a round
        trip, idempotence, invariance or monotonicity over at most 32 inputs), access_rule.v1 (allowed and refused
        cases of an operation), differential.v1 (the base and the patch agree on stated calls; a difference is a
        counterexample when intent is preserve, a question when it is change) and forbidden_dependency.v1 (the patch
        adds no import that breaks the repository's own import-linter contract, as the base commit declares it, or
        one the bindings state; read from the files, no code runs). state_invariant.v1 takes an abstract state model
        you state in the model checker's closed grammar, its actions bound to the code's operations, and how each
        variable the invariants read is observed on the real state: G6 checks the invariants (a vacuous or
        conflicting one is never searched), searches the model, and replays each trace on the real code; only a
        trace that breaks the invariants there is a finding (unconfirmed_counterexample), a trace the code keeps is
        model_only and accuses nobody, and a proof about the model leaves the requirement as it was. access_rule.v1
        also takes steps (grant, share, revoke, each with its effect) through that path. For a relation.v1 or
        differential.v1 function of whole numbers and booleans, Z3 looks for an input your list misses, re-run on the
        real code before it is reported. Each such result comes in three parts: specification, model,
        correspondence. Bindings are data: names are dotted names
        (module.attribute) G6 finds in the files, literals are JSON; anything else refuses the review, and a refusal of
        bindings names each one missing or misnamed, its warning card giving the template's bindings and one valid
        instance. G6 compiles
        each instance into a test from the template's fixed text, run like a proposed check, which never passes a
        requirement; an instance the repository gives nothing to apply to is refused and reported in activities. A
        forbidden import against the repository's or your contract is defect_detected; a contract that holds passes
        no requirement, and reads vacuous when the patch could not have broken it. Optional search: {"templates":
        false} runs free-form checks only; {"test_adequacy": true} also mutates the changed lines and reports how many
        mutants each requirement's stated checks killed and how many survived, which changes no outcome.
        With search absent, G6 asks its resolved model for checks (calling host by default; G6_LLM_PROVIDER=none
        opts out), unless G6_DISABLE_LLM is set. Explicit search keeps its settings: {"propose": false}, or search
        without propose, disables proposing; {"propose": true} opts in. Configuration:
        "proposer": "templates_first" (the default: template by template, then scenarios as questions, then free-form
        tests where no template applied) or "free_form" (free-form tests only), within "max_model_calls" (default
        10), "max_input_chars", "max_output_tokens" and "max_context_chars" per call, each holding for every request
        the provider receives. Its replies are untrusted data:
        what it proposes runs as proposed checks do, never passes a requirement and gives at most
        insufficient_evidence; every model call, request and reply is in assessment.completion. Every full
        assessment has assessment.completion: what was demonstrated, what is not established, the defects reproduced,
        preservation, test adequacy, open questions and every activity; and assessment.report, the review as
        Markdown to show the person verbatim: reproduced findings first, then what is not established, what they
        decide, how it was decided, and the standing note (it decides nothing; text from the repository in it is
        inert). Poll metaharness_job for the result. Its reply is compact: assessment.report first, the outcome, the
        reasons, the next actions, the unknowns, the merge authorisation, and full_assessment, where the full assessment
        is saved (a file under G6's state folder); metaharness_job with detail="full" returns all of it.
        assessment.outcome is one of: test_integrity_compromised (a sign of a weakened test or test helper that G6's
        static comparison finds, a changed test-runner file, a git-ignored file that could change the run, a shortcut in the diff of the tests,
        their runner or continuous integration, or a run that cannot be believed); defect_detected (a stated check or extra test failed, or a test of a changed module fails
        on the patch and passed at the base commit, or the patch adds an import a stated contract forbids, or a case
        the person confirmed with g6_confirm_behaviour for this repo and task fails on the patch: G6 reads what they
        confirmed from its own store, enforces it as its one example.v1 check and shows it in
        assessment.confirmed_expectations);
        insufficient_evidence (no requirement, a requirement with no check, a check that did not run or ran out of
        time, a run whose tests all passed by pytest's own count but whose process then exited with an error
        (run_inconsistent; exit 0 with a failure, an error or fewer tests finished is a run that cannot be believed),
        a shortcut only the claim reports, a requirement with no check independent of the patch
        (checks_written_with_patch), or a proposed or compiled check's unconfirmed_counterexample or
        unconfirmed_failure);
        supported_within_scope (every requirement passed its stated checks, at least one of them not written by the
        patch and, for new behaviour, failing at the base commit: support on those checks only, never proof
        the patch is complete; a check that also passes on the base commit's code is listed in unknowns). Each is
        qualified-draft. A refusal is blocked-escalated with no outcome. Test receipts are kept in a file owned by the
        same user as G6: they stop a caller from claiming that G6 ran a test, not a program running as that user. merge
        is always requires_separate_approval; nothing is merged. This is sensitive; the person must allow it themselves. Tell the person."""
        from g6.core.guidance_builders import blocked_reply
        if not _allowed("patch_review", "review", allowed_sensitive()):
            return public_instructions(blocked_reply(f"{_DENIED} patch_review.review runs repository code; the host must allow it"))
        from g6.harness.question_store import StoreUnreadable
        from g6.mcp import behaviour, workflow
        from g6.mcp.review_reply import finish, review

        try:   # a store G6 cannot read refuses the review at once; what it holds is read again when the review runs
            behaviour.enforced(repo, task)
        except StoreUnreadable as exc:
            return blocked_reply(str(exc))
        # what the person confirmed for this task (g6_confirm_behaviour), read from G6's store, never an argument, and
        # read when the review executes, so an answer given while it waits is the one enforced
        return jobs.start(lambda: behaviour.reviewed(
            review, repo, task, requirements=requirements, tests=tests or [], claim=claim, sources=sources,
            base=base, expected_artifact_digest=expected_artifact_digest, timeout_s=timeout_s, intent=intent,
            proposed_checks=proposed_checks, template_instances=template_instances, search=search,
            import_roots=import_roots or []), compact=workflow.finishing(finish, repo, task, intent))

    @server.tool()
    def g6_review_until_clean(repo: str, task: str, session: str, base: str = "HEAD", reason: str = "") -> dict:
        """One step of G6's completion loop, for an agent the plugin's Stop hook cannot reach: call it when you finish a
        Python task, in repo, the repository's folder. With G6_LOOP_CRITIC=codex in the person's key file, Codex reads
        your patch without your reasoning (another model family only when you are not Codex), and must state a rule,
        reasons and a test. G6 runs that test, confined, with no network, at the parent and on the patch: only a case that
        fails at both is a finding; one that fails only on the patch is a note. With no loop approved, the step runs G6's
        model-free patch review and stops with its report, ending untested, and no model is asked. Returns a job: poll
        metaharness_job. Its result has action "continue" and text, the reviewer's words: a finding you may reject. Check
        it against the task, then repair the cause and call again, or leave the code as it was and call again with reason,
        one line saying why. Only a reason rejects a finding: a call with the code unchanged and no reason gets the same
        finding back and spends nothing, so a retry is safe. A fresh review reads each repair, at most 3 repairs and so 4
        reviews. Earlier reviewers' tests stay and keep running. Or action "stop" and report: show it to the person as it
        is, with ending, one of clean, fixed, contested, open or untested. The loop stops when a review reproduces nothing,
        when you leave the code as it was, when the repairs run out, or when a review fails. A stop
        with no clean review, or one that tested nothing, is blocked-escalated with its code and any other is
        qualified-draft: a review that reproduces nothing is not evidence the work is right, only that this reviewer found
        no failure it could show. This loop has been measured on seven training bugs only. Action "wait" means this call
        did nothing: another step of this session is running, so wait for that step's result before you call again, or your
        reason was a question, which rejects nothing, so ask the person, then repair or give your reason.

        Cloud review needs source/provider grants from the client dialog, including the repository and task
        input. Without them the review is not sent, the run ends untested, and the reply says how to grant them.
        g6_cloud_revoke stops later sharing. Data already sent cannot be recalled.

        Use one session name for one task, and repeat that task as it was on each call: the first call fixes the session's
        repository, task and base commit, and a call for another repository or task is refused. A later call's base is not
        read, so a commit you make does not move it. Needs a boundary (g6 doctor says what this computer needs); the
        reviewer loop also needs that key-file line, which approves the person's Codex sign-in. The line
        G6_LOOP_MODE=scouts, or no critic and G6_LLM_PROVIDER=claude_code, runs the scouts' loop here instead. This is sensitive; the person must allow it themselves. Tell the person."""
        from g6.core.guidance_builders import blocked_reply
        if not _allowed("patch_review", "review", allowed_sensitive()):
            return public_instructions(blocked_reply(f"{_DENIED} g6_review_until_clean runs repository code and tests a model wrote; the host "
                                 "must allow it, with patch_review.review"))
        from g6.mcp.review_loop import step

        from g6.mcp import workflow
        return jobs.start(lambda: workflow.stepped(step, repo, task, session, base, reason))

    def session(ctx: Any) -> str:
        return str(getattr(ctx, "session_id", None) or id(getattr(ctx, "session", ctx)))

    from g6.mcp.consent import request_consent, refusal as consent_refusal

    @wire_tool
    def metaharness_start(specification_json: str) -> dict:
        """Create a data-only Python application workflow: name, task with {input}, cases [{input, expected}],
        baseline_code {main.py: source defining solve(task)}, check (exact/contains/number), tolerance, seed.
        Does not confirm or execute it. Below 30 held-out cases is exploration only."""
        from g6.core.guidance_builders import blocked_reply
        try:
            specification = decode(specification_json)
        except json.JSONDecodeError:
            return blocked_reply("[G6_E_INPUT_VALIDATION] specification_json must be JSON")
        except ValueError as exc:
            if not is_undecodable_record(exc):   # a decoder limit: too deep, too large, an integer too long
                raise
            return blocked_reply("[G6_E_INPUT_VALIDATION] specification_json: a JSON record exceeds decoder limits")
        return mh.start(specification)

    @wire_tool
    async def metaharness_confirm(workflow: str, workflow_digest: str, ctx: Any) -> dict:
        """Confirm the frozen task, checks, split and baseline: the person answers in the client's dialog, bound to the
        digest they read. No dialog, a decline, a cancel, no name or a changed digest confirms nothing, each with its own
        code, and there is no other way to confirm: no terminal, no command and no argument."""
        from g6.mcp.consent import question
        from g6.metaharness.surface import workflow_changed

        held = mh.harness(workflow)
        if isinstance(held, dict):
            return held
        if held.workflow.digest() != workflow_digest:
            return workflow_changed()
        # The binding: the digest, which covers every other field shown, and what it covers that the person reads.
        bound = {"Workflow": workflow, "Workflow digest": workflow_digest, "Task": held.workflow.task,
                 "Development cases": len(held.workflow.suite.dev), "Held-out cases": len(held.workflow.suite.held_out)}
        asked = question(f"Confirm workflow {workflow}?", bound,
                         ["The baseline and generated candidates execute Python inside the configured boundary. Future "
                          "activation requires separate consent."], close="Type your name; identity is recorded as given.")
        consent = await request_consent(ctx, asked)
        if consent.status != "accepted":
            return consent_refusal(consent)
        # checked again holding the workspace's lock, immediately before it is recorded, and the digest recorded
        return mh.confirm(workflow, bound["Workflow digest"], answer=consent.answer)

    @wire_tool
    def metaharness_propose_code(workflow: str, files_json: str, hypothesis: str, ctx: Any) -> dict:
        """Propose generated application code as {filename.py: source}, with a falsifiable hypothesis.
        Stores content by digest; does not edit the evaluator or activate the candidate."""
        from g6.core.guidance_builders import blocked_reply
        try:
            files = _decode_json(files_json)
            if not isinstance(files, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in files.items()):
                raise ValueError("files must map filenames to source strings")
            return mh.propose_code(workflow, files, hypothesis=hypothesis, session=session(ctx))
        except (ValueError, TypeError, RecursionError, MemoryError) as exc:
            if isinstance(exc, (RecursionError, MemoryError)):
                exc = ValueError("a JSON record exceeds decoder limits")
            return blocked_reply(f"[G6_E_INPUT_VALIDATION] {exc}")

    def runs_code(op: str) -> dict | None:
        """The refusal of a tool that runs a workflow's code, unless the host lists ``metaharness.<op>`` (or
        ``metaharness``) in G6_MCP_SENSITIVE (the security review of W1-W5, F2)."""
        if _allowed("metaharness", op, allowed_sensitive()):
            return None
        from g6.core.guidance_builders import blocked_reply
        return public_instructions(blocked_reply(f"{_DENIED} metaharness.{op} runs the workflow's code. "
                             "The person must allow it themselves. Tell the person and stop."))

    @wire_tool
    def metaharness_evaluate_start(workflow: str, proposal_digest: str) -> dict:
        """Start a bounded evaluation job. Poll metaharness_job for its result; no approval is implied. It runs the
        workflow's code: this is sensitive; the person must allow it themselves. Tell the person."""
        return runs_code("evaluate_start") or jobs.start(lambda: mh.evaluate(workflow, proposal_digest))

    @wire_tool
    def metaharness_job(job_id: str, detail: str = "compact") -> dict:
        """Read a process-local job's pending/running/completed/failed status and retained result. A finished
        g6_review_patch or g6_mission_submit job replies compactly by default: assessment.report first, then the outcome, the reasons, the
        next actions, the unknowns, the merge authorisation, and in full_assessment where the full assessment is (a
        file under G6's state folder); detail="full" returns the full assessment instead. Other jobs reply in full."""
        return jobs.status(job_id, detail)

    @wire_tool
    def metaharness_run(workflow: str, task_input: str) -> dict:
        """Run the currently approved application version on new input as a job. It runs the workflow's code:
        this is sensitive; the person must allow it themselves. Tell the person."""
        return runs_code("run") or jobs.start(lambda: mh.run(workflow, task_input))

    @wire_tool
    def metaharness_inspect(workflow: str) -> dict:
        """A declared workflow's versions, confirmations, evaluations and decisions."""
        return mh.inspect(workflow)

    @wire_tool
    def metaharness_propose(workflow: str, ctx: Any, profile_json: str = "", proposer: str = "") -> dict:
        """A candidate profile (``profile_json``: acting fields only), or with none, the declared search space's
        candidates. A candidate changes nothing until it is evaluated, decided and approved by a person."""
        try:
            profile = decode(profile_json) if profile_json else None
        except json.JSONDecodeError as exc:
            from g6.metaharness.api import _blocked

            return _blocked("G6_E_META_SCHEMA", f"profile_json is not JSON: {exc}")
        except ValueError as exc:
            if not is_undecodable_record(exc):   # a decoder limit: too deep, too large, an integer too long
                raise
            from g6.metaharness.api import _blocked

            return _blocked("G6_E_META_SCHEMA", "profile_json: a JSON record exceeds decoder limits")
        return mh.propose(workflow, session=session(ctx), profile=profile, proposer=proposer)

    @wire_tool
    def metaharness_evaluate(workflow: str, proposal_digest: str) -> dict:
        """Measure a candidate against the active version on the held-out split (paired, compute-matched). It runs the
        workflow's code: this is sensitive; the person must allow it themselves. Tell the person."""
        return runs_code("evaluate") or mh.evaluate(workflow, proposal_digest)

    @wire_tool
    def metaharness_decide(workflow: str, report_digest: str, proposal_digest: str) -> dict:
        """The meta-gate's decision: recommend (qualified-draft at best), refuse or block, with a G6_E_META_* code.
        A decision that is not recommend carries ``recovery``: why, and what can be done next. Tell your user."""
        return mh.decide(workflow, report_digest, proposal_digest)

    @wire_tool
    def metaharness_diagnose(workflow: str) -> dict:
        """Recovery and root cause: why the active version fails on the dev split, and what can be done next (G6
        components to try as candidates, and what only your user can unblock). Changes nothing."""
        return mh.diagnose(workflow)

    @wire_tool
    async def metaharness_approve(workflow: str, decision_digest: str, ctx: Any) -> dict:
        """Present digest-bound client-mediated consent, including in the proposing session.
        G6 records the supplied name; it does not authenticate human identity."""
        who = session(ctx)
        refused, question = mh.approval_check(workflow, decision_digest, session=who)
        if refused is not None:
            return refused
        consent = await request_consent(ctx, question)
        if consent.status != "accepted":
            return consent_refusal(consent)
        return mh.approve(workflow, decision_digest, session=who, answer=consent.answer)

    @wire_tool
    async def metaharness_rollback(workflow: str, version: int, ctx: Any) -> dict:
        """Ask the person, through the client, to move back to a version they approved."""
        refused, question, binding = mh.rollback_check(workflow, version)
        if refused is not None:
            return refused
        consent = await request_consent(ctx, question)
        if consent.status != "accepted":
            return consent_refusal(consent)
        return mh.rollback(workflow, version, answer=consent.answer, binding=binding)

    def g6_premortem(repo: str, task: str, intent: dict | None = None) -> dict:
        """Before the work: what done would mean and how the task can fail, with nothing run, from the task, an
        optional intent contract ({goal, success_criteria, non_goals, failure_criteria, assumptions}) and the
        repository's files read as text. It returns the intent contract; a proposed standard, each requirement with the
        test file it names as its stated check, or marked not_established, then candidate behaviours (status
        candidate, each with its origin: task_text, repository_test or model_proposal; its mapped tests or missing;
        and a cheapest_check call) from the task's own Python, the repository's tests read statically and, only where
        the person shared this input with that provider, G6's default model (model_calls counts what was sent); the
        competing failure hypotheses, each with what would test it, ranked by nothing; question, one input with
        competing outcomes to put to the person through g6_confirm_behaviour (its candidate field is that tool's
        candidates entry); and the open questions it found, three at the most. It is a proposal: nothing is frozen or
        confirmed here, and only the person's answer turns a candidate into a stated case."""
        from g6.mcp import mission
        return mission.premortem(repo, task, intent)

    async def g6_confirm_behaviour(repo: str, task: str, ctx: Any, candidates: list[dict] | None = None,
                                   review_job: str = "", template_instances: list[dict] | None = None) -> dict:
        """Ask the person one behaviour question about a task, in the client's own dialog, where the task may not decide
        the behaviour; what they confirm is enforced on each later g6_review_patch of the same repo and task, as its
        one example.v1 check. repo: the repository's folder; task: the task's text, exactly as you pass it to
        g6_review_patch. Candidates come from you, candidates [{requirement_id, function (a dotted name), args, kwargs,
        outcomes {A: {returns|raises|effect}, B: {...}}, cited (a verbatim quote of the task), evidence (lines of
        repository evidence), optional settled [{outcome, by: a quote of the task}], scope, rule (a stated rule the
        person may confirm instead of the one case)}], taken first; and from a finished g6_review_patch job
        (review_job) of the same repo, task and working tree, whose differential.v1 instances with intent change,
        given again as template_instances, G6 saw the base commit and the patch disagree on. A candidate's two
        outcomes must compete. G6 picks one by a fixed priority and says why; coverage and whether
        the task decides the behaviour stay unknown. One question per task by default, kept across calls: a question
        not yet answered is shown again first; with no candidate the question is held. The person may choose A or B,
        neither, the premise is wrong, the task already says, or skip, add text, confirm the case or the rule shown,
        and allow one more question. Only the person answers: no argument answers, you never answer for them, and there
        is no terminal fallback; a decline, a cancel, a skip or a client without a dialog leaves it unconfirmed, and
        the reply shows the question so they can answer later. The name they give is recorded as given and is not
        authenticated. Runs no code."""
        from g6.mcp import behaviour
        return await behaviour.confirm(ctx, repo, task, candidates=candidates, review_job=review_job,
                                       template_instances=template_instances, origin=jobs.origin_inputs)

    async def g6_mission_create(repo: str, objective: str, ctx: Any, module: str = "", function: str = "",
                                helpers: list[str] | None = None, risk: str = "R2", budget_cents: int = 0) -> dict:
        """Start a coding mission on a clean git repository (repo: its full path): G6 freezes what counts as done
        before any change exists, from the commit it stands at: the tests that must pass, the one file a patch may
        change (module, with function; without them G6 derives them from the failing tests), the risk tier (at least
        R2) and three attempts. The person is first asked, in the client's own dialog, to allow G6 to run this
        revision's code; a new commit asks again. Decline, cancel or a client without a dialog creates nothing, and
        offer no other way to agree. The name the person gives is recorded as given and is not authenticated. It runs
        the repository's tests in a copy: this is sensitive; the person must allow it themselves. Tell the person. Returns a job:
        poll metaharness_job. Then call g6_mission_confirm; an objective about retries or duplicates first asks a
        question (clarification): answer it with g6_mission_clarify. Every create starts a new mission; a dirty tree
        is refused before the dialog. This tool never grants execution of an existing mission's patch."""
        from g6.mcp import mission
        from g6.mcp.consent import refusal, request_consent

        denied = mission.refused()
        if denied is not None:
            return denied
        found = mission.execution(repo)
        if "name" not in found:
            return found
        lines, who = found.get("lines"), ""
        if lines is not None:
            consent = await request_consent(ctx, found["question"])
            if consent.status != "accepted":
                return refusal(consent, nothing="Nothing was recorded.")
            who = consent.answer
        return jobs.start(lambda: mission.create(found["name"], objective, lines=lines, who=who, module=module,
                                                 function=function, helpers=helpers, risk=risk,
                                                 budget_cents=budget_cents))

    def g6_mission_clarify(mission_id: str, replay_semantics: str) -> dict:
        """Answer the one question a mission on retries or duplicates asks before its standard is frozen, from
        clarification.permitted_answer. This is your answer, not the person's confirmation: they still confirm the
        resulting standard with g6_mission_confirm. It runs the repository's tests in a copy. This is sensitive;
        the person must allow it themselves. Tell the person. Returns a job: poll metaharness_job."""
        from g6.mcp import mission

        return mission.refused() or jobs.start(lambda: mission.clarify(mission_id, replay_semantics))

    async def g6_mission_confirm(mission_id: str, ctx: Any) -> dict:
        """Ask the person, in the client's own dialog, to confirm the frozen standard of what counts as done. Only the
        person can: no argument confirms, you never answer for them, and there is no terminal fallback. A decline, a
        cancel or a client without a dialog leaves the mission unconfirmed, and an unconfirmed mission takes no patch;
        ask the person, and offer no other way to confirm. The name the person gives is recorded as given and is not
        authenticated. Once confirmed, G6 reproduces the failure on the frozen commit and starts the mission. It runs
        the repository's tests in a copy: this is sensitive; the person must allow it themselves. Tell the person. Returns a job:
        poll metaharness_job."""
        from g6.mcp import mission
        from g6.mcp.consent import refusal, request_consent

        denied = mission.refused()
        if denied is not None:
            return denied
        found = mission.asked(mission_id)
        if isinstance(found, dict):
            return found
        lines, sha, question = found
        consent = await request_consent(ctx, question)
        if consent.status != "accepted":
            return refusal(consent, nothing="Nothing was recorded.")
        return jobs.start(lambda: mission.confirm(mission_id, lines, sha, consent.answer))

    async def g6_mission_submit(mission_id: str, repo: str, ctx: Any, claim: str = "", timeout_s: int = 300) -> dict:
        """Check your change in repo, the repository's folder, against the frozen standard. G6 never writes code: you
        change the one permitted file in the working tree, and G6 runs g6_review_patch's assessment there with the
        frozen tests as the stated checks, then the mission judges the same text on its frozen copy (so a patch that
        gets that far runs the tests twice). A change to any other file, a test above all, is refused and uses no
        attempt. A confirmed mission only. A reproduced defect (defect_detected) or a sign the tests cannot be believed
        (test_integrity_compromised) holds the patch back: it uses an attempt, the mission's checks never judge it, and
        the mission cannot close on it. insufficient_evidence blocks nothing: the mission goes on, and its reply, status
        and certificate say so in review. The mission's repair ladder decides what comes next: three attempts; a
        repeated patch or one that does not improve moves to a focused brief, then to the person. Fix what the reply
        shows and submit again; never rewrite a test. Returns a job: poll metaharness_job. Its reply is the review's
        compact reply, with assessment.report to show the person as it is, and mission, the mission's state. Every
        outcome is qualified-draft at best, or blocked-escalated. merge is always requires_separate_approval: merging is
        the person's own decision. This is sensitive; the person must allow it themselves. Tell the person."""
        from g6.mcp import mission
        from g6.mcp.consent import refusal, request_consent

        denied = mission.refused()
        if denied is not None:
            return denied
        found = mission.submission_execution(mission_id, repo)
        if "mission_id" not in found:
            return found
        lines, who = found.get("lines", []), ""
        if lines:
            consent = await request_consent(ctx, found["question"])
            if consent.status != "accepted":
                return refusal(consent, nothing="Nothing was recorded.")
            who = consent.answer
        return jobs.start(lambda: mission.submit(mission_id, repo, claim=claim, timeout_s=timeout_s,
                                                lines=lines, who=who), compact=mission.finish)

    def g6_mission_status(mission_id: str, detail: str = "summary") -> dict:
        """A mission's state, what it waits for and its result; detail="full" adds every step, check and receipt.
        completion_state is the closed mission's, and qualified-draft while it is open. Reads only."""
        from g6.mcp import mission
        return mission.status(mission_id, detail)

    def g6_mission_certificate(mission_id: str) -> dict:
        """The certificate the mission's close kept, or one issued now on the latest patch: what the evidence supports,
        test by test, with every gap named. Refused before there is a patch. Reads only."""
        from g6.mcp import mission
        return mission.certificate(mission_id)

    async def g6_improve_start(ctx: Any, folder: str = "") -> dict:
        """Start G6's self-improvement loop on a folder (empty: the one beside G6's state folder), as a process of its own
        that outlives this session and runs until a stop, within the pacing rule. It adopts changes in its own workspace
        only, pushes nothing and starts no engineer. The person is asked in the client's own dialog: you never answer for
        them, and a decline, a cancel or a client without a dialog starts nothing; ask the person, and offer no other way
        to agree. The name they give is recorded as given and is not authenticated. If what they read changes while the
        dialog is open, nothing starts: call this again and they read what stands. The runner runs only the enrolment the
        dialog showed: an enrolment made after it ends the start, and g6_improve_status shows that stop. Refused, with what
        to do, while a runner is alive or when no person has enrolled a domain in the folder, which only a person does, in
        the client's dialog (g6_improve_enrol). This is sensitive; the person must allow it themselves. Tell the person."""
        from g6.mcp import improve
        from g6.mcp.consent import refusal, request_consent

        denied = improve.refused()
        if denied is not None:
            return denied
        found = improve.asked(folder)
        if isinstance(found, dict):
            return found
        root, question, shown = found
        consent = await request_consent(ctx, question)
        if consent.status != "accepted":
            return refusal(consent, nothing="Nothing started.")
        return await asyncio.to_thread(improve.start, root, consent.answer, shown)

    def g6_improve_stop(folder: str = "", reason: str = "") -> dict:
        """Stop the self-improvement loop: writes the folder's local STOP file, with no dialog and no permission. Safe to
        repeat, and it works when the runner is already dead. It kills nothing and touches no container: the runner ends
        itself once it sees the file, at its next model call or within a minute while it waits, so running and stopped say
        whether it has gone yet."""
        from g6.mcp import improve
        return improve.stop(folder, reason)

    def g6_improve_status(folder: str = "") -> dict:
        """Where the self-improvement loop stands. Reads only: running or not, the last heartbeat, this week's use against
        target and ceiling for each provider with estimates marked (as of that heartbeat), the current constraint, the
        last cycle, any pause and its reason, the current generation and the recent lineage with what was measured, and
        the path and text of the latest daily digest."""
        from g6.mcp import improve
        return improve.status(folder)

    async def person_act(ctx: Any, act: str, folder: str, generation: int | None = None) -> dict:
        """A person's act on the loop's folder: asked in the client's dialog, bound to what it showed, and nowhere else."""
        from g6.mcp import improve
        from g6.mcp.consent import refusal, request_consent

        denied = improve.refused()
        if denied is not None:
            return denied
        found = improve.asked_act(act, folder, generation)
        if isinstance(found, dict):
            return found
        root, question, shown = found
        consent = await request_consent(ctx, question)
        if consent.status != "accepted":
            return refusal(consent, nothing="Nothing was recorded.")
        return await asyncio.to_thread(improve.act, act, root, consent.answer, shown, generation)

    async def g6_improve_enrol(ctx: Any, folder: str = "") -> dict:
        """Enrol the domain a loop's folder declares (empty: the one beside G6's state folder): freeze what judges it, its
        judge, its cases and its held-out split, as its Python file declares them now. Only a person enrols, in the
        client's own dialog, which names the folder and the file by digest: you never answer for them, and a decline, a
        cancel or a client without a dialog records nothing; ask the person, and offer no other way to agree. The name they
        give is recorded as given and is not authenticated. If what they read changes while the dialog is open, nothing is
        recorded. The file then runs, as the person, on the Python the runner uses. It starts nothing: g6_improve_start
        does. This is sensitive; the person must allow it themselves. Tell the person."""
        return await person_act(ctx, "enrol", folder)

    async def g6_improve_resume(ctx: Any, folder: str = "") -> dict:
        """Lift the pause that holds the loop's ticks, once a person has read why: they are asked in the client's own
        dialog, which says why it is paused, and agree there or nowhere, as for g6_improve_enrol. A stop in place stays.
        Refused with nothing asked when nothing is paused, nothing is enrolled, or the Python file is not the one enrolled.
        This is sensitive; the person must allow it themselves. Tell the person."""
        return await person_act(ctx, "resume", folder)

    async def g6_improve_demote(ctx: Any, generation: int, folder: str = "") -> dict:
        """Take back the generation at the head of the loop's chain (as g6_improve_status shows it), so the loop goes on
        from the version before it: a person agrees in the client's own dialog, which names the generation, what it
        changed, and the generation and profile (by digest) it goes back to, and nowhere else, as for g6_improve_enrol. A
        head that is not that generation, or one with nothing adopted left to take back, is refused with nothing asked, and
        one that moves while the dialog is open is not taken back. This is sensitive; the person must allow it themselves. Tell the person."""
        return await person_act(ctx, "demote", folder, generation)

    for tool in (metaharness_inspect, metaharness_propose, metaharness_evaluate, metaharness_decide,
                 metaharness_diagnose, metaharness_approve, metaharness_rollback, metaharness_start,
                 metaharness_confirm, metaharness_propose_code, metaharness_evaluate_start, metaharness_job,
                 metaharness_run, g6_premortem, g6_confirm_behaviour, g6_mission_create, g6_mission_clarify,
                 g6_mission_confirm,
                 g6_mission_submit, g6_mission_status, g6_mission_certificate, g6_improve_start, g6_improve_stop,
                 g6_improve_status, g6_improve_enrol, g6_improve_resume, g6_improve_demote):
        if "ctx" in tool.__annotations__:  # the real Context type, so the server injects it (annotations are strings)
            tool.__annotations__["ctx"] = context_type
        server.tool()(tool)
    from g6.mcp import agentic
    agentic.register(server, context_type, jobs)   # the override kernel's jobs are polled through metaharness_job
    from g6.mcp import distill
    distill.register(server, context_type, jobs)


def main() -> None:
    """Serve over stdio through G6's own writer, so each reply is counted once written (``g6.mcp.stdio.serve``),
    on the private protocol descriptor ``g6.mcp._stdio.run_stdio`` keeps from children and stray writes."""
    from g6.mcp._stdio import run_stdio

    run_stdio(build_server)
