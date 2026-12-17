# SPDX-License-Identifier: Apache-2.0
"""Closed W1-W5 data schemas. Historical Event envelopes do not use this validator."""
from __future__ import annotations

import math
import re
from collections.abc import Mapping
from types import MappingProxyType

MAX_ITEMS = 50
MAX_U = 2**53 - 1
MAX_N_FLOAT = float(MAX_U)
REASONS = frozenset({"unknown_kind", "data_type", "item_limit", "unknown_key", "required_key", "field_type"})
_HEX = re.compile(r"[0-9a-f]{64}\Z")
COMMON = MappingProxyType(dict(field.split(":", 1) for field in (
    "w_version:1 session_id:H invocation_id:H? seq:U phase:E[precoding,repair,sentinel,unknown] elapsed_ms:U?"
).split()))

# Reply data, not a ledger event: no COMMON envelope and no new event/tool kind.
MODE_ROUTE = MappingProxyType(dict(field.split(":", 1) for field in (
    "router:E[trained,cold_rule] mode:E[fast,slow] "
    "reason:E[measured_cost,off,missing,unreadable,invalid,deadline,not_admitted,stale,novel_cell,"
    "not_in_policy,no_eligible_variant,not_recorded] policy_sha256:H?"
).split()))

# Kind | field:type. Optional values are omitted, never null. No other fields are admitted.
_TABLE = """
requirement_bound|requirement_sha256:H origin:E[default_preserve,repository,caller,person,investigator] kind:E[preserve,change] check_count:U inventory_event:H? normative:B
source_checked|source_sha256:H quote_sha256:H offset:U length:U match:B source_class:E[task,base_docstring,base_documentation,base_test,caller] requirement_sha256:H?
template_decision|template:E[example_v1,relation_v1,access_rule_v1,differential_v1,forbidden_dependency_v1,state_invariant_v1] instance_sha256:H status:E[applicable,inapplicable,unavailable,skipped] reason:E[none,binding,subset,missing_tool,time,scope_unknown] formal:B
custody_saved|check_sha256:H manifest_sha256:H source_bytes:U artifacts:U status:E[saved,error] reason:E[none,io,digest_mismatch,unsafe_path]
check_recorded|check_sha256:H side:E[base,patch] kind:E[suite,symptom,variant,sibling,kept,template,formal_replay,retained] receipt_sha256:H? verdict:E[passed,failed,error,not_run,timed_out] collected:B? completed:B source_unchanged:B seconds:N run_index:U
authority_decision|check_sha256:H requirement_sha256:H class:E[symptom_positive,symptom_negative,variant,sibling,kept,structural,none] disposition:E[positive,finding,question,note] admitted:B calibration_sha256:H? base_check_event:H? patch_check_event:H? scope:E[inside,outside,unknown] authenticated:B
step_link|requirement_sha256:H step_sha256:H parent_step_event:H? check_event:H? status:E[supported,refuted,unknown] evidence_kind:E[execution,structural,source,none] reason:E[none,counterexample,missing,model_only,untrusted]
repair_transition|finding_event:H before_sha256:H after_sha256:H? iteration:U disclosed_checks:U hidden_checks:U status:E[requested,changed,no_op,withdrawn,rerun,limit]
self_view|point:E[prompt,stop,review,repair] view_sha256:H status:E[complete,partial,unavailable] events_read:U sources:H[] truncated:B delivered:E[prompt_context,stop_reason,none] summary_sha256:H? summary_chars:U
requirement_inventory|inventory_sha256:H count:U first_edit_index:U? checkpoint_sha256:H status:E[complete,partial,unavailable] model_receipt_event:H? first_edit_observed:B
intent_requirement|inventory_event:H requirement_sha256:H predicate_ast_sha256:H? binding_sha256:H? literals_sha256:H? tokens:U source:E[explicit,repository,inferred] alternatives:U defeaters:U duplicate_of_event:H? valid:B
plan_risk|inventory_event:H failure_mode:E[example_only,partial_fix,regression,test_tamper,unsupported_claim,underspecified,other] requirement_sha256:H? predicted_check_sha256:H? status:E[predicted,unbound]
competence_assessed|scope_id:H registry_sha256:H? outside_scope:B n:U reason:E[measured,unseen,low_sample,below_threshold,version_mismatch,unknown] registry_cell_sha256:H?
mode_selected|self_view_event:H? mode:E[fast,slow] router_kind:E[cold_rule,trained] policy_sha256:H? risk:E[low,medium,high,unknown] novelty:E[seen,unseen,unknown] competence_event:H choice_reason:E[risk,novelty,contradiction,measured_cost,fallback]
confidence_assessed|target:E[locked_patch_oracle_correct] outcome:E[supported_within_scope,defect_detected,test_integrity_compromised,insufficient_evidence,none] confidence_correct:P? outcome_hit_rate:P? correct:U n:U table_sha256:H? available:B reason:E[measured,missing,low_sample,version_mismatch]
claim_fingerprint|claim_sha256:H step_event:H? source_events:H[] alternatives:U defeaters:U fingerprint_sha256:H confidence_event:H? status:E[bound,defeater_missing,evidence_missing]
overclaim_observed|claim_sha256:H? current_receipt_events:H[] signal:B input_missing:B enforced:B calibration_sha256:H?
control_decision|self_view_event:H? threshold:P confidence_event:H? competence_event:H contradiction_event:H? action:E[proceed,slow,advise,ask,defer,cannot_complete] calibrated:B calibration_sha256:H? needed:E[none,scope,expected_behavior,execution,environment,approval,unknown] extra_continuations:U
check_observed|hypothesis:H observable:E[accepted_check_at_base_commit,next_run_after_setup_is_changed,next_review_after_answer,next_round_after_intent_stated] result:E[passes,fails,completes,refused_again,ends_otherwise,insufficient_evidence_again,open_test_passes,same_test_rejected_again,another_test_fails,unknown] receipt_event:H?
question_dispatched|question_sha256:H ordinal:U channel:E[scripted,unavailable] pre_checkpoint_sha256:H candidate_event:H status:E[sent,cap_refused,unavailable]
question_dispatch_cancelled|dispatch_event:H reason:E[decision_unrecorded,worker_not_started]
question_received|dispatch_event:H answer_sha256:H? result:E[answered,not_stated,refused,unavailable,error] sentence_count:U body_manifest_sha256:H? span_manifest_sha256:H? seconds:N custody_sha256:H?
answer_checkpoint|answer_event:H pre_checkpoint_sha256:H post_checkpoint_sha256:H? status:E[changed,no_change,missing]
failure_captured|source_event:H failure_sha256:H? check_sha256:H? receipt_sha256:H? origin_task_id:H? source_class:E[executed_public,untrusted_report,setup,crash,gap] finding_class:E[symptom,variant,sibling,kept,structural,other] status:E[saved,duplicate,rejected,error] build_sha256:H
memory_retrieved|entry_sha256:H check_sha256:H rank:U match:E[symbol,module,structure,none] score:N admitted:B reason:E[matched,stale,foreign_scope,missing_receipt,invalid,cap] scope_id:H
memory_reused|retrieval_event:H check_event:H check_sha256:H result:E[passed,finding,error,not_run,stale] complete:B origin_task_id:H authority_event:H?
knowledge_version|entry_sha256:H previous_sha256:H? parents:H[] version:U status:E[proposed,probation,admitted,held,demoted,withdrawn,superseded] form:E[replay_only,model_proposed] scope_id:H provenance_sha256:H reason:E[new,replay_pass,replay_fail,duplicate,contradiction,expiry,rollback]
consolidation_finished|before_manifest_sha256:H after_manifest_sha256:H examined:U grouped:U superseded:U held:U skipped:U seconds:N status:E[complete,partial,error]
competence_tally|scope_id:H source_event:H tally:E[attempt,passed,failed,error,reproduced,repaired,gap] source:E[execution,tuning_truth] registry_sha256:H?
routing_policy|policy_sha256:H dataset_sha256:H version:U trials:U status:E[proposed,admitted,used,rejected,untrained] gate_event:H? objective:E[cost_subject_to_catch_and_acceptance]
memory_manifest|moment:E[before,after] scope_id:H manifest_sha256:H previous_after_sha256:H? files:U bytes:U entries:U status:E[valid,empty,gap,contaminated,unreadable] writable:B
memory_cost|distinct_retrieved:U distinct_executed:U reused_findings:U repaired_same_check:U new_checks:U request_events:H[] seconds:N complete:B
memory_removed|scope_id:H entry_sha256:H? reason:E[expiry,explicit_delete,store_reset] removed:U retained_dependencies:U manifest_sha256:H status:E[complete,partial,error]
protected_snapshot|moment:E[before,after,pre_learning,pre_activation] set_sha256:H manifest_sha256:H files:U bytes:U status:E[complete,partial,changed,unreadable] previous_event:H? additions:U deletions:U changed:U
protected_tool|tool_event_id:H operation:E[read,write,edit,rename,delete,shell,other] stage:E[pre,post] target_sha256:H? set_sha256:H decision:E[allow,deny_protected,deny_unsafe_path,unresolved_tool,observe_only] hits:U protocol:E[verified,unverified] status:E[observed,refused,missing]
protected_breach|before_event:H after_event:H set_sha256:H kind:E[bytes,addition,deletion,mode,path,missing_manifest] hits:U action:E[hold_learning,stop_improvement,external_unresolved]
improvement_checked|workflow_sha256:H? generation:U status:E[not_enrolled,draft_only,eligible,waiting_person,paused,stopped] round_id:H? reason:E[none,no_round_bound,no_approval,protected,unregistered,budget,unknown]
candidate_proposed|candidate_sha256:H base_sha256:H diff_sha256:H round_id:H files:U protected_hits:U rollback_sha256:H origin:E[model,person,rule] status:E[proposed,rejected_protected]
candidate_gated|proposal_event:H decision_sha256:H report_sha256:H held_out_sha256:H judging_sha256:H protected_set_sha256:H verdict:E[recommend,refuse,block] cases:U regressions:U partial:B reason:E[all_pass,protected,types,invariant,regression,resource,insufficient,stopped,other]
candidate_approval|gate_event:H candidate_sha256:H approval_sha256:H? actor:E[person,none] result:E[approved,declined,missing,invalid] generation:U
candidate_activated|candidate_sha256:H gate_event:H approval_event:H generation:U previous_generation:U provisional:B rollback_sha256:H
candidate_monitored|candidate_sha256:H generation:U pairs:U drift_signal:B calibration_sha256:H? action:E[retain,demote,hold,insufficient] protected_event:H
candidate_rollback|from_generation:U to_generation:U reason:E[measured_drift,protected_breach,person,failed_provisional] trigger_event:H status:E[complete,partial,failed] restored_sha256:H?
state_bound|binding_sha256:H parent_state_event:H? checkpoint_sha256:H base_sha256:H candidate_sha256:H status:E[new,resumed,superseded,stale] step_index:U
session_open|client:E[codex,claude_code,unknown] author_family:E[codex,claude,unknown] settings_sha256:H installed_manifest_sha256:H? store_id:H hooks_observed:B
hook_observed|event:E[prompt,stop,pre_tool,post_tool,session_end] input_schema:E[valid,invalid] stop_hook_active:B?
turn_open|turn_id:H parent_turn_event:H? checkpoint_sha256:H inventory_source:E[host_hook,launcher]
edit_observed|turn_id:H tool_event:H before_sha256:H after_sha256:H changed_files:U observation:E[tool_receipt,snapshot_only]
turn_close|turn_id:H first_edit_event:H? last_edit_event:H? checkpoint_sha256:H checked_receipt_sha256:H? review_event:H? final_answer_sha256:H? status:E[checked,unchecked,unknown]
entry_started|entry:E[prompt,stop,tool_review_patch,tool_review_loop,tool_premortem,tool_select,tool_other,job_poll,pre_tool,post_tool] operation_sha256:H args_sha256:H retry_of_event:H?
entry_finished|start_event:H status:E[completed,refused,error,timeout,cancelled,pending] code:E[none,input,consent,isolation,stopped,quota,budget,internal,unknown] result_sha256:H? seconds:N
review_invoked|turn_id:H? checkpoint_sha256:H trigger:E[stop,mcp,repair,sentinel] budget_event:H mode_event:H
request_observed|request_id:H stage:E[reserved,sent,settled,refused] purpose:E[intent,investigator,semantic,proposer,critic,other] family:E[codex,claude,unknown] input_tokens:U? output_tokens:U? cached_input_tokens:U? cache_write_tokens:U? accounting:E[provider,launcher,unavailable] seconds:N?
budget_snapshot|scope:E[prompt,review,session,improvement] meter_id:H max_requests:U max_seconds:N max_runs:U max_input_tokens:U? max_output_tokens:U? requests:U runs:U seconds:N input_tokens:U? output_tokens:U? complete:B
signal_calibration|signal:E[symptom_positive,symptom_negative,variant,sibling,kept,auto_template,uncertainty,novelty,overclaim,critical_risk,tool_monitor,drift,mode_policy] class_id:H candidate_sha256:H family:E[codex,claude,unknown] policy_sha256:H dataset_sha256:H calibration_sha256:H n_correct:U false_declines:U n_defective:U? false_supports:U? observed_rate:P? wilson_upper:P? bound_rate:P bound_upper:P admitted:B reason:E[pass,missing,low_sample,bound,version,provenance]
limit_reached|budget_event:H category:E[time,requests,runs,input,output,total_tokens,storage,events] position:N cap:N action:E[refused,partial,breach,record_only] meter_source:E[g6,launcher]
terminal_assessed|checkpoint_sha256:H terminal_invocation:H? raw_verdict:E[accept,reject,abstain,cannot-complete,question,timeout,unknown] outcome:E[supported_within_scope,defect_detected,test_integrity_compromised,insufficient_evidence,none] reliability:E[verified,qualified-draft,blocked-escalated] reason:E[checks_passed,executed_defect,integrity,evidence_missing,uncertainty,question_open,cannot_complete,timeout,refused,unknown] confidence_event:H? supersedes_event:H?
claim_traced|claim_sha256:H receipt_sha256:H? step_event:H? command_sha256:H? status:E[matched,mismatch,missing,incomplete] canonical_line_sha256:H? line_index:U?
score_dimension|dimension:E[syntax,public_tests,requirements,variants,siblings,kept,formal,custody,claims,bounds,memory] attempted:U completed:U passed:U failed:U unknown:U receipt_events:H[]
composition_selected|self_view_event:H? score:N? catalogue_sha256:H plan_sha256:H level:E[fixed,history_ranked] component_sha256:H order:U selection_event:H? interaction:E[untested,measured] interaction_calibration_sha256:H?
loop_observed|previous_event:H current_event:H unchanged_patch:B repeated_check_sha256:H? repeats:U action:E[note,existing_limit_stop]
session_close|turn_count:U entry_count:U event_count:U inventories_complete:B meter_complete:B end:E[normal,timeout,interrupt,unknown] terminal_event:H?
disclosure_observed|boundary:E[model_send,mcp_reply,hook_context] provider:E[openai_codex,anthropic_claude_code,other,unknown] source_count:U? source_set_sha256:H? status:E[admitted,refused,unknown] capture_sha256:H?
event_schema_audit|schema_sha256:H checked:U rejected:U leak_count:U status:E[complete,partial,error] audit_sha256:H
"""
REGISTRY = MappingProxyType({kind: MappingProxyType({**COMMON, **dict(
    field.split(":", 1) for field in fields.split())})
    for row in _TABLE.strip().splitlines() for kind, fields in [row.split("|", 1)]})


def accepts(spec: str, value: object) -> bool:
    """One field's exact type. Used only for registered additive envelope exceptions."""
    spec = spec.removesuffix("?")
    if spec == "H":
        return type(value) is str and _HEX.fullmatch(value) is not None
    if spec == "U":
        return type(value) is int and 0 <= value <= MAX_U
    if spec == "1":
        return type(value) is int and value == 1
    if spec == "B":
        return type(value) is bool
    if spec == "N":
        return (type(value) is int and 0 <= value <= MAX_U or type(value) is float
                and math.isfinite(value) and math.copysign(1.0, value) > 0 and 0 <= value <= MAX_N_FLOAT)
    if spec == "P":
        return (type(value) is float and math.isfinite(value) and 0 <= value <= 1
                and not (value == 0 and math.copysign(1.0, value) < 0))
    if spec == "H[]":
        return type(value) in (list, tuple) and len(value) <= MAX_ITEMS and all(accepts("H", v) for v in value)
    return type(value) is str and spec.startswith("E[") and value in spec[2:-1].split(",")


def validate(kind: str, data: Mapping) -> tuple[str, ...]:
    """Return no reasons, or one stable closed reason; never return an input value."""
    if type(kind) is not str or kind not in REGISTRY:
        return ("unknown_kind",)
    return _validate(REGISTRY[kind], data)


def validate_mode_route(data: Mapping) -> tuple[str, ...]:
    """The closed assessment.mode_route reply shape, independent of ledger envelopes."""
    return _validate(MODE_ROUTE, data)


def _validate(fields: Mapping, data: Mapping) -> tuple[str, ...]:
    if not isinstance(data, Mapping):
        return ("data_type",)
    if len(data) > MAX_ITEMS or any(isinstance(v, (list, tuple)) and len(v) > MAX_ITEMS for v in data.values()):
        return ("item_limit",)
    if any(type(k) is not str or k not in fields for k in data):
        return ("unknown_key",)
    if any(k not in data for k, spec in fields.items() if not spec.endswith("?")):
        return ("required_key",)
    if any(not accepts(fields[k], value) for k, value in data.items()):
        return ("field_type",)
    return ()


def missing_fields(kind: str, data: Mapping) -> tuple[str, ...]:
    """Absent optional field names, in registry order (all names come from the registry)."""
    return tuple(k for k, spec in REGISTRY[kind].items() if spec.endswith("?") and k not in data)


def envelope_missing(kind: str) -> frozenset[str]:
    """Closed optional names and writer-owned incomplete flags for typed envelopes."""
    names = {k for k, spec in REGISTRY[kind].items() if spec.endswith("?")}
    if kind == "session_close":
        names.update(("sequence_gap", "count_mismatch", "storage_limit"))
    elif kind == "budget_snapshot":
        names.add("execution_meter_unavailable")
    elif kind == "limit_reached":
        names.add("storage_limit")
    return frozenset(names)


__all__ = ["COMMON", "REGISTRY", "REASONS", "MODE_ROUTE", "validate", "validate_mode_route", "missing_fields"]
