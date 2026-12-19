# SPDX-License-Identifier: Apache-2.0
"""The meta-harness behind the MCP surface (META_HARNESS_PLAN.md Phase 6; owner rulings Q10, Q16).

MCP calls cannot carry Python (checks, oracles, executors), so workflows are declared once in a Python file the user
owns, named by ``G6_METAHARNESS``: it defines ``WORKFLOWS = {name: {"workflow": Workflow, "factory": ..., "theories":
..., "space": {...}}}``. No tool input ever names a file to run. Every reply is the same envelope the Python API returns
(same fields, same ``G6_E_*`` codes), made JSON: objects appear as their digests and their recorded fields.

Approval is client-mediated consent, including in the proposing session. The name comes from MCP elicitation,
never from the tool's arguments. G6 records it as given, not as authenticated human identity. The question names the
decision and candidate digests and the measured consequences; activation revalidates the recorded decision.
This assumes a trusted client and host. Python callers and a same-user shell are outside that boundary.
"""
from __future__ import annotations

import json
import inspect
import importlib.util
import os
import sys
import threading
import time
from contextvars import ContextVar
from functools import wraps
from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any, get_type_hints

from g6.core.ledger import LedgerError
from g6.metaharness.api import MetaHarness, _blocked as _api_blocked, adapt
from g6.metaharness.gate import GateDecision
from g6.metaharness import level2
from g6.metaharness.propose import RecoveryStrategy, SearchStrategy
from g6.metaharness.store import RetainedRecordTooLarge
from g6.metaharness.schema import (
    APPROVAL_REQUIRED, CONSENT_DIALOG_ONLY, PROTECTED, SCHEMA, WORKFLOW_CHANGED, WORKFLOW_INVALID, Workflow,
    DATA_CAP_BYTES, canonical_bytes_size,
    workflow_configuration_problem, workflow_data_problem, workflow_strategy_problem,
)

ENV = "G6_METAHARNESS"
NOT_CONFIGURED = "G6_E_META_NOT_CONFIGURED"
#: The run-ledger rows that name the MCP session that proposed a change.
PROPOSED_BY = "proposed_by"

# Set only by the MCP middleware, before framework validation/default expansion.
# Direct Python calls still measure their bound arguments in wire_tool.
_wire_caller: ContextVar[tuple[str, dict] | None] = ContextVar("g6_wire_caller", default=None)


def _blocked(code: str, message: str, next_action: str = "", **extra: Any) -> dict[str, Any]:
    # Only this host factory supplies the code and ids preserved if consent
    # withholds the reply. Never derive controls from arbitrary handler data.
    from g6.mcp.consent_controls import refused_send

    return refused_send(_api_blocked(code, message, next_action, **extra), code=code)


def wire_boundary(value: Any) -> dict[str, Any] | None:
    """Check an entire inbound argument set or outbound JSON reply before using it.

    Refusals contain counts and a stable code, never any of the supplied value.
    This function is also used before validating discovered workflow data.
    """
    try:
        # Check depth before canonical JSON or the MCP serializer can recurse.
        # Keep the byte measure canonical; this walk only limits traversal.
        pending = [(value, 0)]
        nodes = 0
        while pending:
            item, depth = pending.pop()
            nodes += 1
            if depth > 64 or nodes > 100_000:
                raise ValueError("wire depth or item limit")
            if isinstance(item, dict):
                if nodes + len(pending) + 2 * len(item) > 100_000:
                    raise ValueError("wire item limit")
                pending.extend((child, depth + 1) for pair in item.items() for child in pair)
            elif isinstance(item, (list, tuple)):
                if nodes + len(pending) + len(item) > 100_000:
                    raise ValueError("wire item limit")
                pending.extend((child, depth + 1) for child in item)
        measured = canonical_bytes_size(value)
    except (TypeError, ValueError, OverflowError, RecursionError, MemoryError):
        return _blocked(WORKFLOW_INVALID, "wire data is not bounded JSON; content withheld")
    if measured > DATA_CAP_BYTES:
        return _blocked(WORKFLOW_INVALID, f"wire data: {measured} bytes exceeds cap {DATA_CAP_BYTES}",
                        measured_bytes=measured, cap_bytes=DATA_CAP_BYTES)
    return None


def raw_wire_boundary(value: bytes) -> dict[str, Any] | None:
    """Measure retained UTF-8 bytes before decoding, including whitespace."""
    measured = len(value)
    if measured > DATA_CAP_BYTES:
        return _blocked(WORKFLOW_INVALID, f"wire data: {measured} bytes exceeds cap {DATA_CAP_BYTES}",
                        measured_bytes=measured, cap_bytes=DATA_CAP_BYTES)
    return None


class WireRefused(ValueError):
    """Carry only the boundary's safe envelope through workflow discovery."""

    def __init__(self, reply: dict[str, Any]) -> None:
        super().__init__(reply["code"])
        self.reply = reply


def wire_tool(handler):
    """Wrap a registered MCP handler before decoding, lookup, consent or job creation.

    Context is host-injected, not an MCP argument. Preserve the handler's signature
    and async nature for MCP's schema and Context injection.
    """
    if getattr(handler, "_g6_wire_boundary", False):
        return handler
    signature = inspect.signature(handler)
    # Wrappers live in this module, while a tool's annotation names belong to
    # its defining module. Resolve them there before FastMCP inspects the wrapper.
    hints = get_type_hints(handler)

    def boundary_reply(refused):
        from g6.mcp.cloud_consent import CATALOGUE_TOOLS
        from g6.mcp.consent_controls import public_instructions

        # Only the guard's fresh, content-free refusal is public. Never promote
        # a producer's envelope or its source receipts by inspecting its code.
        if handler.__name__ in CATALOGUE_TOOLS:
            return public_instructions(dict(refused))
        return refused

    def inbound(args, kwargs):
        bound = signature.bind(*args, **kwargs)
        caller = _wire_caller.get()
        if caller is not None and caller[0] == handler.__name__:
            return wire_boundary(caller[1])
        return wire_boundary({key: value for key, value in bound.arguments.items() if key != "ctx"})

    def handler_refusal(exc):
        message = ("the workflow ledger refused the operation; exception detail withheld"
                   if isinstance(exc, LedgerError) else "the workflow handler failed; exception detail withheld")
        limits = ({"measured_bytes": exc.measured_bytes, "cap_bytes": exc.cap_bytes}
                  if isinstance(exc, RetainedRecordTooLarge) else {})
        return _blocked(WORKFLOW_INVALID, message,
                        "Inspect the workflow's recorded decisions, consent and versions before retrying; "
                        "restore valid workflow state.", **limits)

    if inspect.iscoroutinefunction(handler):
        @wraps(handler)
        async def invoke(*args, **kwargs):
            refused = inbound(args, kwargs)
            if refused is not None:
                return boundary_reply(refused)
            try:
                result = await handler(*args, **kwargs)
            except Exception as exc:  # BaseException interrupts and cancellation must propagate.
                result = boundary_reply(handler_refusal(exc))
            refused = wire_boundary(result)
            return boundary_reply(refused) if refused is not None else result
    else:
        @wraps(handler)
        def invoke(*args, **kwargs):
            refused = inbound(args, kwargs)
            if refused is not None:
                return boundary_reply(refused)
            try:
                result = handler(*args, **kwargs)
            except Exception as exc:  # Same envelope rule for synchronous MCP handlers.
                result = boundary_reply(handler_refusal(exc))
            refused = wire_boundary(result)
            return boundary_reply(refused) if refused is not None else result
    invoke.__signature__ = signature.replace(parameters=[
        parameter.replace(annotation=hints.get(parameter.name, parameter.annotation))
        for parameter in signature.parameters.values()],
        return_annotation=hints.get("return", signature.return_annotation))
    invoke.__annotations__ = hints
    invoke._g6_wire_boundary = True
    return invoke


def _surface_boundary(method):
    @wraps(method)
    def invoke(self, *args, **kwargs):
        def refusal_shape(reply):
            if method.__name__ == "approval_check":
                return reply, ""
            if method.__name__ == "rollback_check":
                return reply, "", {}
            return reply

        refused = wire_boundary({"args": args, "kwargs": kwargs})
        if refused is not None:
            return refusal_shape(refused)
        result = method(self, *args, **kwargs)
        # harness() retains its MetaHarness return type; only its refusals are wire data.
        if isinstance(result, (dict, tuple)):
            refused = wire_boundary(result)
            if refused is not None:
                return refusal_shape(refused)
        return result
    return invoke


def _lookup_serialized(method):
    @wraps(method)
    def invoke(self, *args, **kwargs):
        if not self._surface_lock.acquire(blocking=False):
            return _blocked("G6_E_META_BUSY", "another workflow operation is running; poll its job and retry")
        try:
            return method(self, *args, **kwargs)
        finally:
            self._surface_lock.release()
    return _surface_boundary(invoke)


def _surface_operation(method):
    @wraps(method)
    def invoke(self, workflow, *args, **kwargs):
        from g6.workspace._envelope import WorkspaceRefused

        def refused():
            result = _blocked("G6_E_META_BUSY", "another workflow operation is running; poll its job and retry")
            if method.__name__ == "approval_check":
                return result, ""
            if method.__name__ == "rollback_check":
                return result, "", {}
            return result

        if not self._surface_lock.acquire(blocking=False):
            return refused()
        try:
            mh = self.harness(workflow)
            if isinstance(mh, dict):
                # The method preserves its own return shape for missing or invalid workflows.
                return method(self, workflow, *args, **kwargs)
            if mh._problems:
                if method.__name__ == "approval_check":
                    return as_json(mh.envelope), ""
                if method.__name__ == "rollback_check":
                    return as_json(mh.envelope), "", {}
                return as_json(mh.envelope)
            with mh._operation():
                # The method's lookup shares this operation's validated handle.
                # Saved workflow bytes are decoded once, under the same lock.
                previous = self._operation_harness
                self._operation_harness = (workflow, mh)
                try:
                    return method(self, workflow, *args, **kwargs)
                finally:
                    self._operation_harness = previous
        except WorkspaceRefused:
            return refused()
        finally:
            self._surface_lock.release()
    return _surface_boundary(invoke)


def _json(value: Any) -> Any:
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    if hasattr(value, "to_dict"):
        return value.to_dict()
    if is_dataclass(value) and not isinstance(value, type):
        return {k: _json(v) for k, v in asdict(value).items()}
    if isinstance(value, dict):
        return {str(k): _json(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json(v) for v in value]
    return value if isinstance(value, (str, int, float, bool)) or value is None else repr(value)


def as_json(envelope: dict[str, Any]) -> dict[str, Any]:
    """The envelope with every object replaced by its JSON form (proposals, reports and decisions by digest too)."""
    out = {}
    for key, value in envelope.items():
        if key in ("proposal", "report", "decision") and hasattr(value, "digest"):
            out[f"{key}_digest"] = value.digest()
        if key == "proposals":
            out["proposal_digests"] = [p.digest() for p in value]
        out[key] = _json(value)
    return wire_boundary(out) or out


def in_the_dialog(tool: str) -> str:
    """Where a person's confirmation, approval or rollback is given: the client's dialog, and nowhere else."""
    return (f"Call {tool} from a client session that shows the dialog (MCP elicitation), including the proposing "
            "session: the person answers there, and there is no other way.")


def workflow_changed(when: str = "") -> dict[str, Any]:
    """A digest the person read is not the workflow's now: its own code, and nothing applied."""
    return _blocked(WORKFLOW_CHANGED, f"the workflow changed{when}: its digest is not the one the person read",
                    "No consent was applied. Inspect the workflow (metaharness_inspect), then ask about the digest that "
                    "stands.", consent_status="workflow_changed")


def dialog_only(operation: str) -> dict[str, Any]:
    """The command line's answer to ``g6 workflow confirm`` or ``approve``: it records nothing (frozen surface)."""
    return _blocked(CONSENT_DIALOG_ONLY, f"g6 workflow {operation} records nothing: a person's {operation} is given only "
                    "in an MCP client's dialog", in_the_dialog(f"metaharness_{operation}"))


class Surface:
    """One process's meta-harnesses, by workflow name. Who proposed what (by MCP session) is in each run ledger."""

    def __init__(self, workflows: dict[str, dict[str, Any]] | None = None, *, workflow_root: Path | None = None) -> None:
        self._config = workflows
        self._surface_lock = threading.RLock()
        self._harnesses: dict[str, MetaHarness] = {}
        self._operation_harness: tuple[str, MetaHarness] | None = None
        self.workflow_root = Path(workflow_root) if workflow_root is not None else Path.cwd() / ".g6" / "workflows"

    def _load(self) -> dict[str, dict[str, Any]] | None:
        if self._config is None:
            path = os.environ.get(ENV, "")
            if path and Path(path).is_file():
                spec = importlib.util.spec_from_file_location("g6_metaharness_workflows", path)
                module = importlib.util.module_from_spec(spec)
                sys.modules[spec.name] = module
                spec.loader.exec_module(module)
                declared = getattr(module, "WORKFLOWS", {})
                if (not isinstance(declared, dict) or callable(declared)
                        or not all(isinstance(key, str) for key in declared)):
                    raise TypeError("WORKFLOWS must be a mapping of names to workflow entries")
                self._config = dict(declared)
        from g6.metaharness.declarative import discover
        from g6.core.storage import g6_home
        if self._config is not None and (not isinstance(self._config, dict) or callable(self._config)
                                        or not all(isinstance(key, str) for key in self._config)):
            raise TypeError("WORKFLOWS must be a mapping of names to workflow entries")
        discovered = {}
        # The explicit root may be the host's own workflow directory. Visit
        # each physical root once so one saved record is never decoded twice.
        roots = dict.fromkeys(root.resolve() for root in (g6_home() / "workflows", self.workflow_root))
        for root in roots:
            discovered.update(discover(root))
        return {**discovered, **(self._config or {})} or None

    @_lookup_serialized
    def harness(self, name: str) -> MetaHarness | dict[str, Any]:
        if self._operation_harness is not None and self._operation_harness[0] == name:
            return self._operation_harness[1]
        try:
            config = self._load()
        except WireRefused as exc:
            return exc.reply
        except TypeError:
            return _blocked(WORKFLOW_INVALID, "WORKFLOWS must be a mapping of names to workflow entries")
        except (ValueError, OSError) as exc:
            return _blocked(SCHEMA, f"workflow data could not be loaded: {exc}")
        if config is None:
            return _blocked(NOT_CONFIGURED, "no workflows are declared",
                            f"Use metaharness_start, or set {ENV} to a Python file defining WORKFLOWS.")
        problem = workflow_configuration_problem(config)
        if problem:
            return _blocked(WORKFLOW_INVALID, problem, withheld_count=len(config))
        strategy_problem = workflow_strategy_problem(config)
        if name not in config:
            if strategy_problem:
                return _blocked(WORKFLOW_INVALID, strategy_problem, withheld_count=len(config))
            return _blocked(NOT_CONFIGURED, f"no workflow {name!r}; declared: {sorted(config)}")
        entry = config[name]
        if not isinstance(entry, dict) or not isinstance(entry.get("workflow"), Workflow):
            return _blocked(WORKFLOW_INVALID, "the workflow entry must declare a Workflow")
        held = self._harnesses.get(name)
        try:
            if strategy_problem:
                from g6.core.storage import state_path

                # An invalid strategy must not replace the harness handle with a dict, nor initialize state.
                # Do not cache this refusal: a repaired declaration can use the existing valid harness again.
                folder = (Path(entry["workspace"]) if entry.get("workspace") is not None
                          else state_path("metaharness", entry["workflow"].name)).resolve()
                mh = MetaHarness(entry["workflow"], entry.get("factory"), folder,
                                 theories=entry.get("theories"), clock=entry.get("clock", time.monotonic),
                                 problems=[(WORKFLOW_INVALID, strategy_problem)])
                mh.envelope = _blocked(WORKFLOW_INVALID, strategy_problem, withheld_count=len(config))
                return mh
            if held is None or held._moved() or held.workflow.digest() != entry["workflow"].digest():
                extra = {"clock": entry["clock"]} if "clock" in entry else {}
                self._harnesses[name] = adapt(entry["workflow"], entry.get("factory"), workspace=entry.get("workspace"),
                                              theories=entry.get("theories"), **extra)
        except (RecursionError, MemoryError):
            return _blocked(WORKFLOW_INVALID, "workflow data exceeds processing limits; content withheld")
        except RetainedRecordTooLarge as exc:
            return _blocked(WORKFLOW_INVALID, str(exc), measured_bytes=exc.measured_bytes, cap_bytes=exc.cap_bytes)
        except (AttributeError, TypeError, ValueError) as exc:
            return _blocked(WORKFLOW_INVALID, f"workflow data could not be adapted: {exc}")
        return self._harnesses[name]

    @staticmethod
    def _proposers(mh: MetaHarness, proposal_digest: str) -> set[str]:
        return {r["session"] for r in mh.ledger.rows(PROPOSED_BY) if r.get("proposal_digest") == proposal_digest}

    def _approvable(self, workflow: str, decision_digest: str,
                    session: str) -> tuple[MetaHarness | None, GateDecision | None, dict[str, Any] | None]:
        """The harness and the decision this session may ask a person to approve, or the refusal."""
        mh = self.harness(workflow)
        if isinstance(mh, dict) or mh._problems:
            return None, None, mh if isinstance(mh, dict) else mh.envelope
        refused = mh._refusal()   # stopped, unconfirmed or changed: say so before deciding anything again
        if refused:
            return None, None, refused
        # Check before replay (including cached decisions) and before eliciting consent.
        from g6.metaharness.api import judging_sha256

        confirmed_judging = mh.store.confirmed().get("judging_sha256")
        current_judging = judging_sha256()
        if confirmed_judging != current_judging:
            return None, None, _blocked(
                PROTECTED, "the judging code changed since workflow confirmation; approval is blocked",
                "Review the installed G6 changes before choosing whether to reconfirm the workflow. "
                "Reconfirmation does not approve this candidate; obtain a current decision before requesting approval.",
                confirmed_judging_sha256=confirmed_judging, current_judging_sha256=current_judging)
        decision, why = mh._recorded("decision", decision_digest)
        if decision is None:
            return None, None, _blocked(SCHEMA, why, "Pass the decision_digest that metaharness_decide returned.")
        if decision.verdict != "recommend":
            return None, None, _blocked(APPROVAL_REQUIRED, "only a 'recommend' decision can be approved",
                                        "Nothing changes; see the decision's recovery.")
        return mh, decision, None

    # --- the tools ---------------------------------------------------------------------------------------------
    @_surface_boundary
    def start(self, specification: dict) -> dict[str, Any]:
        from g6.metaharness.declarative import create
        from g6.metaharness.api import _envelope
        problem = workflow_data_problem(specification)
        if problem:
            return _blocked(WORKFLOW_INVALID, problem, withheld_count=1)
        try:
            entry = create(specification, self.workflow_root)
            wf = entry["workflow"]
            return _envelope("qualified-draft", "G6_E_META_CREATED", "Workflow created; client consent is required",
                             workflow=wf.name, workflow_digest=wf.digest(), held_out_cases=len(wf.suite.held_out),
                             mode="explore" if len(wf.suite.held_out) < 30 else "evaluation",
                             next_action="metaharness_confirm with this workflow and digest")
        except (ValueError, OSError) as exc:
            return _blocked(SCHEMA, str(exc))

    @_surface_operation
    def confirm(self, workflow: str, workflow_digest: str, *, answer: str | None) -> dict[str, Any]:
        """``workflow_digest``: the digest the person agreed to, which the harness checks again holding the workspace's
        lock, immediately before it records, and records."""
        mh = self.harness(workflow)
        if isinstance(mh, dict):
            return mh
        if mh.workflow.digest() != workflow_digest:
            return workflow_changed()
        if not answer or not answer.strip():
            return _blocked(APPROVAL_REQUIRED, "no person confirmed: a name comes only from the client's dialog",
                            in_the_dialog("metaharness_confirm"))
        return as_json(mh.confirm(answer.strip(), workflow_digest=workflow_digest))

    @_surface_operation
    def propose_code(self, workflow: str, files: dict[str, str], *, hypothesis: str, session: str) -> dict[str, Any]:
        from g6.metaharness.declarative import valid_files
        mh = self.harness(workflow)
        if isinstance(mh, dict):
            return mh
        if not hypothesis.strip() or not valid_files(files):
            return _blocked(SCHEMA, "supply a hypothesis and flat application Python files")
        got = mh.code_candidate(files, proposer=f"mcp:{session}", claim={"hypothesis": hypothesis})
        if "proposal" in got:
            proposal = got["proposal"]
            key = f"{proposal.digest()}:{session}"
            if not mh.ledger.has(PROPOSED_BY, key):
                try:
                    mh.ledger.append(PROPOSED_BY, key, {"proposal_digest": proposal.digest(), "session": session})
                except (RecursionError, MemoryError):
                    raise json.JSONDecodeError("a JSON record exceeds decoder limits", "", 0) from None
        return as_json(got)

    @_surface_operation
    def run(self, workflow: str, task_input: str) -> dict[str, Any]:
        mh = self.harness(workflow)
        return mh if isinstance(mh, dict) else as_json(mh.run(task_input))

    @_surface_operation
    def inspect(self, workflow: str) -> dict[str, Any]:
        mh = self.harness(workflow)
        return mh if isinstance(mh, dict) else as_json(mh.inspect())

    @_surface_operation
    def propose(self, workflow: str, *, session: str, profile: dict[str, Any] | None = None,
                proposer: str = "") -> dict[str, Any]:
        """A profile the agent wrote, or (with no profile) the declared search space's proposals."""
        mh = self.harness(workflow)
        if isinstance(mh, dict):
            return mh
        if mh._problems:
            return as_json(mh.envelope)
        choice = None
        if profile is not None:
            got = mh.candidate(profile, proposer=proposer or f"mcp:{session}", strategy="mcp")
            made = [got["proposal"]] if "proposal" in got else []
        else:
            entry = (self._load() or {}).get(workflow, {})
            space, strategy = entry.get("space"), entry.get("strategy")
            declared = entry.get("strategies")
            if declared is not None and not isinstance(declared, (list, tuple)):
                return _blocked(WORKFLOW_INVALID, "strategies must be a sequence of proposer strategies")
            arms = list(declared or ())
            if not arms and (strategy is not None or space):
                # the declared proposer first, so a first call is what it was; recovery beside it, as tuning has it
                arms = [strategy if strategy is not None else SearchStrategy(space), RecoveryStrategy(mh.workflow)]
            if not arms:
                return _blocked(SCHEMA, "no search space or strategy is declared for this workflow: pass a profile")
            if any(not isinstance(getattr(a, "name", None), str) or not a.name
                   or not callable(getattr(a, "propose", None)) for a in arms):
                return _blocked(WORKFLOW_INVALID, "each strategy needs a non-empty name and a callable propose")
            arms = [a for i, a in enumerate(arms) if all(b.name != a.name for b in arms[:i])]
            # Level 2 (level2.choose): untried first, then the best bound on the share a person approved
            chosen = level2.choose(arms, mh)
            credit = level2.credit(mh)
            choice = {"chosen": chosen.name, "rule": "level2: untried first, then UCB1 on changes a person approved",
                      "credit": {a.name: credit.get(a.name, {"proposed": 0, "approved": 0}) for a in arms}}
            got = mh.propose(chosen)
            made = list(got.get("proposals", []))
        for proposal in made:
            key = f"{proposal.digest()}:{session}"
            if not mh.ledger.has(PROPOSED_BY, key):
                try:
                    mh.ledger.append(PROPOSED_BY, key, {"proposal_digest": proposal.digest(), "session": session})
                except (RecursionError, MemoryError):
                    raise json.JSONDecodeError("a JSON record exceeds decoder limits", "", 0) from None
        if choice is not None:
            got = {**got, "strategy_choice": choice}
        return as_json(got)

    @_surface_operation
    def evaluate(self, workflow: str, proposal_digest: str) -> dict[str, Any]:
        mh = self.harness(workflow)
        if isinstance(mh, dict):
            return mh
        proposal, why = mh._recorded("proposal", proposal_digest)
        if proposal is None:
            return _blocked(SCHEMA, why)
        return as_json(mh.evaluate(proposal))

    @_surface_operation
    def decide(self, workflow: str, report_digest: str, proposal_digest: str) -> dict[str, Any]:
        mh = self.harness(workflow)
        if isinstance(mh, dict):
            return mh
        (report, why), (proposal, why_not) = mh._recorded("report", report_digest), mh._recorded("proposal",
                                                                                                 proposal_digest)
        if report is None or proposal is None:
            return _blocked(SCHEMA, why or why_not)
        return as_json(mh.decide(report, proposal))

    @_surface_operation
    def diagnose(self, workflow: str) -> dict[str, Any]:
        """Recovery and root cause: why the active version fails on dev, and what can be done next."""
        mh = self.harness(workflow)
        if isinstance(mh, dict):
            return mh
        out = mh.diagnose()
        if out.get("completion_state") != "blocked-escalated" and mh.ledger is not None:
            out = {**out, "method_diagnosis": method_diagnosis(mh.ledger.rows("tuning_run"))}
        return as_json(out)

    @_surface_operation
    def approval_check(self, workflow: str, decision_digest: str, *, session: str) -> tuple[dict[str, Any] | None, str]:
        """Before anyone is asked: the refusal (no such decision or not ``recommend``), or
        None and the question to put to the person, which shows the change and its held-out result (review B2-I1)."""
        mh, decision, refused = self._approvable(workflow, decision_digest, session)
        if refused is not None:
            return refused, ""
        report, _ = mh._recorded("report", decision.report_digest)
        proposal, _ = mh._recorded("proposal", decision.proposal_digest)
        card = {**mh._card(decision, report), "candidate_digest": decision.candidate_digest,
                "diff": dict(proposal.diff)}
        return None, f"Decision {decision_digest}. " + approval_question(decision.to_dict(), card)

    @_surface_operation
    def approve(self, workflow: str, decision_digest: str, *, session: str, answer: str | None) -> dict[str, Any]:
        """``answer``: the name the person typed when the client asked them (None: they declined, or the client cannot
        ask). Identity is recorded as given; a trusted client must mediate this consent."""
        mh, decision, refused = self._approvable(workflow, decision_digest, session)
        if refused is not None:
            return refused
        if not answer or not answer.strip():
            return _blocked(APPROVAL_REQUIRED, "no person approved: a name comes only from the client's dialog",
                            in_the_dialog("metaharness_approve"))
        consent = {"method": "mcp-elicitation", "identity_authenticated": False,
                       "decision_digest": decision_digest, "candidate_digest": decision.candidate_digest,
                       "proposal_digest": decision.proposal_digest, "session": session,
                       "accepted_by": answer.strip()}
        # Receipt of consent is recorded before activation: it is not itself an activation record.
        from g6.core.ledger import digest
        consent_id = digest(consent)
        if not mh.ledger.has("client_consent", consent_id):
            try:
                mh.ledger.append("client_consent", consent_id, consent)
            except (RecursionError, MemoryError):
                raise json.JSONDecodeError("a JSON record exceeds decoder limits", "", 0) from None
        result = mh.activate(decision_digest, accepted_by=answer.strip(),
                             candidate_digest=decision.candidate_digest)
        if result.get("warning_card", {}).get("code") == "G6_E_META_ACTIVATED":
            result = {**result, "consent": consent}
        return as_json(result)

    @_surface_operation
    def rollback_check(self, workflow: str, version: int) -> tuple[dict | None, str, dict]:
        mh = self.harness(workflow)
        if isinstance(mh, dict):
            return mh, "", {}
        refused = mh._refusal(allow_stopped=True)
        if refused:
            return refused, "", {}
        versions = mh.store.versions()
        if not mh._approved_here(version):
            return _blocked(APPROVAL_REQUIRED, "target is not a version a person approved here"), "", {}
        binding = {"workflow_digest": mh.workflow.digest(), "store_head": mh.store.head_hash(),
                   "profile_digest": versions[version]["profile_digest"], "version": version}
        question = (f"Roll back workflow {workflow} ({binding['workflow_digest']}) to approved version {version}, "
                    f"profile {binding['profile_digest']}? Future runs use that profile; prior external actions are "
                    "not undone. Type your name; identity is recorded as given.")
        return None, question, binding

    @_surface_operation
    def rollback(self, workflow: str, version: int, *, answer: str | None, binding: dict | None = None) -> dict[str, Any]:
        mh = self.harness(workflow)
        if isinstance(mh, dict):
            return mh
        if not answer or not answer.strip():
            return _blocked(APPROVAL_REQUIRED, "no person asked for the rollback (the client did not ask you)")
        if binding is not None:
            refused, _, current = self.rollback_check(workflow, version)
            if refused is not None or current != binding:
                return refused or workflow_changed(" after the rollback prompt")
        return as_json(mh.rollback(version, accepted_by=answer.strip()))


def method_diagnosis(runs: list[dict[str, Any]]) -> dict[str, Any]:
    """Level 2 (``method_rca``): causes in the meta-harness's own method, read from its recorded tuning runs, each with
    the method edits that answer it, measured against the default method. Proposals only: nothing here applies one, and
    a method has no field for what judges a change."""
    from g6.metaharness.method import Method
    from g6.metaharness.method_rca import diagnose_method, edits_for

    rows = [{k: v for k, v in row.items() if not k.startswith("_")} for row in runs]
    found = diagnose_method(rows)
    base = Method()
    causes = []
    for cause in found.causes:
        edits = [{"method_digest": edited.digest(),
                  "change": {k: v for k, v in edited.model_dump().items() if getattr(base, k) != v}}
                 for edited in edits_for(cause.code, base)]
        causes.append({"code": cause.code, "summary": cause.summary, "evidence": dict(cause.evidence), "edits": edits})
    return {"runs": found.runs, "causes": causes, "base_method_digest": base.digest(), "applied": False,
            "next_action": ("A method edit is a proposal: compare it with the current method over paired tuning runs "
                            "(method_rca.compare_methods), and a person decides; nothing was changed.")}


def approval_question(decision: dict[str, Any], card: dict[str, Any] | None = None) -> str:
    shown = ""
    if card:   # which change, and what it did on the held-out split, so the person knows what they approve
        shown = (f" The change (candidate {card.get('candidate_digest')}): {card.get('diff')}. On "
                 f"{card.get('held_out_cases')} held-out cases: {card.get('success')}.")
    return ("G6 asks a person to approve a change to how it runs. Recorded evidence: "
            f"{decision.get('reasons')}.{shown} Type your name to approve it, or decline.")
