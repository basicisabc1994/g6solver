# SPDX-License-Identifier: Apache-2.0
"""Host-code source contracts for producers that can send to a model.

Contracts describe possible inputs, including retained inputs. They never infer
permission from a returned value. Source scopes are deliberately conservative:
for example component_data includes indexes, corpora and arbitrary component IO.
The inventory challenges additions independently of runtime result rendering.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import re

from g6.core import cloud_consent as cloud


@dataclass(frozen=True)
class Declaration:
    classes: tuple[str, ...]

    def __post_init__(self):
        if not self.classes or any(c not in ('client_request', 'client_repository', 'client_workflow', 'client_workflow_feedback',
                                             'g6_operational')
                and not re.fullmatch(r'source:[A-Za-z0-9_.:-]+', c) for c in self.classes):
            raise ValueError('unknown producer source class')

    def sources(self, arguments=None, *, payload=''):
        arguments = arguments or {}
        capture = cloud.current_capture()
        # Wire arguments exist even when the request has no recognised client.
        # A child may find its request's snapshot, but never cross a new client.
        while capture is not None and capture.client_arguments is None and capture.client is None:
            capture = capture.parent
        refs = []
        for kind in self.classes:
            if kind == 'g6_operational':
                continue
            if kind == 'client_request':
                actual = capture.client_arguments if capture is not None else None
                text = json.dumps(actual if actual is not None else arguments, sort_keys=True, default=str)
                source = cloud.input_source(text)
                if actual is not None:
                    capture.supplied.add(source)
            elif kind == 'client_repository':
                repo = arguments.get('repo')
                try:
                    source = cloud.repository_source(repo) if repo else 'repositories'
                    if repo:
                        cloud.client_repository(repo)
                except (ValueError, OSError):
                    # Validation belongs to the tool. An invalid client path
                    # must not replace its earlier refusal with a consent error.
                    source = cloud.input_source(str(repo))
            elif kind == 'client_workflow_feedback':
                # What the person told G6 about its usefulness in the named repository: a third source,
                # workflow-feedback:<the repository's hash>, covered by no other grant.
                repo = arguments.get('repo')
                try:
                    source = 'workflow-feedback:' + cloud.repository_source(repo).split(':', 1)[1] if repo else 'workflows'
                except (ValueError, OSError):
                    source = cloud.input_source(str(repo))
            elif kind == 'client_workflow':
                # What G6 recorded about its own work in the named repository (design 17.3): a source of its
                # own, workflow:<the repository's hash>, which a grant for the repository does not cover.
                repo = arguments.get('repo')
                try:
                    source = 'workflow:' + cloud.repository_source(repo).split(':', 1)[1] if repo else 'workflows'
                except (ValueError, OSError):
                    source = cloud.input_source(str(repo))
            else:
                source = kind.removeprefix('source:')
            refs.append(cloud.Source.text(source, 'producer-declaration', text if kind == 'client_request' else payload))
        return tuple(refs)


def declares(*classes):
    declaration = Declaration(tuple(classes))
    def decorate(fn):
        fn._g6_declaration = declaration
        return fn
    return decorate


def contract(*classes):
    return Declaration(tuple(classes))


TOOLS = {
    'g6_help': contract('g6_operational'),
    'g6_components': contract('g6_operational'),
    **{name: contract('client_request', 'g6_operational') for name in ('g6_find', 'g6_describe')},
    **{name: contract('client_request', 'source:component_data') for name in ('g6_invoke', 'g6_compose')},
    'g6_agentic_run': contract('client_request', 'source:component_data'),
    'g6_review_patch': contract('client_request', 'client_repository', 'source:host_configuration'),
    'g6_review_until_clean': contract('client_request', 'client_repository', 'source:host_configuration',
                                     'source:completion_history'),
    'g6_premortem': contract('client_request', 'client_repository'),
    'g6_learning_history': contract('client_request', 'client_repository', 'source:completion_history'),
    'g6_select': contract('client_request', 'g6_operational'),
    'g6_mission_create': contract('client_request', 'client_repository', 'source:missions'),
    'g6_mission_submit': contract('client_request', 'client_repository', 'source:missions', 'source:host_configuration'),
    **{name: contract('client_request', 'source:missions') for name in (
        'g6_mission_clarify', 'g6_mission_confirm', 'g6_mission_status', 'g6_mission_certificate')},
    **{name: contract('client_request', 'source:improvement') for name in (
        'g6_improve_start', 'g6_improve_stop', 'g6_improve_status', 'g6_improve_enrol', 'g6_improve_resume',
        'g6_improve_demote')},
    # Both providers' quota windows, read from the person's own sign-ins: account data of this host.
    'g6_allowances': contract('client_request', 'source:host_configuration'),
    # Repository evidence, a retained review job's differences and the retained behaviour questions of the task.
    'g6_confirm_behaviour': contract('client_request', 'client_repository', 'source:jobs', 'source:completion_history'),
    **{name: contract('client_request', 'source:workflows') for name in (
        'metaharness_start', 'metaharness_confirm', 'metaharness_propose_code', 'metaharness_evaluate_start',
        'metaharness_run', 'metaharness_inspect', 'metaharness_propose', 'metaharness_evaluate',
        'metaharness_decide', 'metaharness_diagnose', 'metaharness_approve', 'metaharness_rollback')},
    # A retained job can contain any of the asynchronous producers' output.
    'metaharness_job': contract('client_request', 'source:jobs'),
    **{name: contract('g6_operational') for name in (
        'g6_cloud_grant', 'g6_cloud_revoke')},
    **{name: contract('source:consent_metadata') for name in ('g6_cloud_grants', 'g6_disclosures')},
    # The Context Engine binds each reply to the source registrations whose content it carries (knowledge:<id>).
    **{name: contract('client_request') for name in (
        'g6_knowledge_add', 'g6_knowledge_context', 'g6_knowledge_count', 'g6_knowledge_delete', 'g6_knowledge_job',
        'g6_knowledge_passage', 'g6_knowledge_paths', 'g6_knowledge_refresh',
        'g6_knowledge_revoke', 'g6_knowledge_search', 'g6_knowledge_sources')},
    'g6_feedback': contract('client_request', 'client_workflow_feedback'),
    **{name: contract('client_request', 'client_workflow') for name in (
        'g6_suggestion_decide', 'g6_workflow_correct', 'g6_workflow_delete', 'g6_workflow_export')},
    'g6_record': contract('client_request', 'client_workflow'),
    'g6_failure_record': contract('client_request'),
    'g6_distill_start': contract('client_request', 'source:component_data', 'source:host_configuration'),
    'g6_distill_job': contract('client_request', 'source:jobs'),
    'g6_library': contract('client_request', 'source:component_data'),
    'g6_library_decide': contract('client_request'),
    'g6_self_model': contract('g6_operational'),
    'g6_simulate': contract('client_request', 'g6_operational'),
    'g6_extend': contract('client_request', 'client_repository'),
    'g6_research_start': contract('client_request', 'source:improvement'),
    'g6_research_stop': contract('client_request', 'source:improvement'),
    'g6_research_status': contract('client_request', 'source:improvement'),
    'g6_research_digest': contract('client_request', 'source:improvement'),
}

def _arguments(content='', pointer=''):
    return {**dict.fromkeys(content.split(), 'content'), **dict.fromkeys(pointer.split(), 'pointer')}


# Resolving a pointer reads a separate declared source. JSON envelopes can
# contain pointers too; their producers declare component/workflow sources.
# The inventory checks this closed table against the actual MCP schemas.
TOOL_ARGUMENTS = {
    'g6_help': {}, 'g6_components': {}, 'g6_cloud_grants': {}, 'g6_disclosures': {},
    'g6_cloud_grant': _arguments('provider', 'source'),
    'g6_cloud_revoke': _arguments('provider', 'source'),
    'g6_find': _arguments('query limit'),
    'g6_describe': _arguments(pointer='component'),
    'g6_invoke': _arguments('op', 'component params_json'),
    'g6_agentic_run': _arguments('op part mode reason', 'component params_json'),
    'g6_compose': _arguments(pointer='composition_json'),
    'g6_review_patch': _arguments('task requirements claim intent timeout_s expected_artifact_digest',
                                 'repo tests sources base search import_roots proposed_checks template_instances'),
    'g6_review_until_clean': _arguments('task reason', 'repo session base'),
    'g6_premortem': _arguments('task intent', 'repo'),
    'g6_learning_history': _arguments('action', 'repo'),
    'g6_select': _arguments('task phase last_outcome considering limit rerank'),
    'g6_mission_create': _arguments('objective function budget_cents risk', 'repo module helpers'),
    'g6_mission_clarify': _arguments('replay_semantics', 'mission_id'),
    'g6_mission_confirm': _arguments(pointer='mission_id'),
    'g6_mission_submit': _arguments('claim timeout_s', 'mission_id repo'),
    'g6_mission_status': _arguments('detail', 'mission_id'),
    'g6_mission_certificate': _arguments(pointer='mission_id'),
    'g6_improve_start': _arguments(pointer='folder'),
    'g6_improve_stop': _arguments('reason', 'folder'),
    'g6_improve_status': _arguments(pointer='folder'),
    'g6_improve_enrol': _arguments(pointer='folder'),
    'g6_improve_resume': _arguments(pointer='folder'),
    'g6_improve_demote': _arguments('generation', 'folder'),
    'g6_allowances': _arguments('useful_parallel_work'),
    'g6_confirm_behaviour': _arguments('task candidates template_instances', 'repo review_job'),
    'metaharness_start': _arguments(pointer='specification_json'),
    'metaharness_confirm': _arguments('workflow_digest', 'workflow'),
    'metaharness_propose_code': _arguments('hypothesis files_json', 'workflow'),
    'metaharness_evaluate_start': _arguments('proposal_digest', 'workflow'),
    'metaharness_job': _arguments('detail', 'job_id'),
    'metaharness_run': _arguments('task_input', 'workflow'),
    'metaharness_inspect': _arguments(pointer='workflow'),
    'metaharness_propose': _arguments('profile_json proposer', 'workflow'),
    'metaharness_evaluate': _arguments('proposal_digest', 'workflow'),
    'metaharness_decide': _arguments('report_digest proposal_digest', 'workflow'),
    'metaharness_diagnose': _arguments(pointer='workflow'),
    'metaharness_approve': _arguments('decision_digest', 'workflow'),
    'metaharness_rollback': _arguments('version', 'workflow'),
    'g6_knowledge_add': _arguments('share expires_days retention backends', 'path'),
    'g6_knowledge_context': _arguments('task budget_tokens', 'sources'),
    'g6_knowledge_count': _arguments('query', 'sources'),
    'g6_knowledge_delete': _arguments('complete', 'source'),
    'g6_knowledge_job': _arguments(pointer='job_id'),
    'g6_knowledge_passage': _arguments('raw', 'passage_id'),
    'g6_knowledge_paths': _arguments('relation max_hops', 'start'),
    'g6_knowledge_refresh': _arguments(pointer='source'),
    'g6_knowledge_revoke': _arguments(pointer='source'),
    'g6_knowledge_search': _arguments('query top_k routes plan needs', 'sources'),
    'g6_knowledge_sources': {},
    'g6_feedback': _arguments('task volunteered', 'repo'),
    'g6_suggestion_decide': _arguments('task intervention_id', 'repo'),
    'g6_workflow_correct': _arguments(pointer='repo'),
    'g6_workflow_delete': _arguments('scope task', 'repo run'),
    'g6_workflow_export': _arguments(pointer='repo'),
    'g6_record': _arguments('days write', 'repo'),
    'g6_failure_record': {'kind': 'content', 'family': 'content', 'case_json': 'content', 'note': 'content'},
    'g6_distill_start': {'family': 'content', 'failure_ids': 'pointer'},
    'g6_distill_job': {'job_id': 'pointer', 'detail': 'content'},
    'g6_library': {'op': 'content', 'entry_id': 'pointer'},
    'g6_library_decide': {'entry_id': 'pointer', 'action': 'content', 'reason': 'content'},
    'g6_self_model': {'section': 'content', 'detail': 'content'},
    'g6_simulate': {'action_json': 'content'},
    'g6_extend': {'request': 'content', 'repo': 'pointer'},
    'g6_research_start': {'folder': 'pointer'},
    'g6_research_stop': {'folder': 'pointer', 'reason': 'content'},
    'g6_research_status': {'folder': 'pointer'},
    'g6_research_digest': {'folder': 'pointer'},
}


AGENTS = {
    'g6.agents.agent_claude.adapter.ClaudeCodeRuntime': contract('client_request', 'client_repository',
                                                             'source:agent_environment'),
    'g6.agents.agent_codex.adapter.CodexRuntime': contract('client_request', 'client_repository',
                                                       'source:agent_environment'),
    'g6.agents._runtime.cli.CliAgentRunner': contract('client_request', 'client_repository', 'source:agent_environment'),
    'g6.agents.agent_autogen.adapter.AutoGenRuntime': contract('client_request', 'source:model_inputs'),
    'g6.agents.agent_smolagents.adapter.SmolagentsRuntime': contract('client_request', 'source:model_inputs'),
    'g6.agents.agent_langgraph.adapter.LangGraphRuntime': contract('client_request', 'source:model_inputs'),
}

CLI_COMPONENTS = {'agent_claude', 'agent_codex'}

# Every generic model input may contain earlier model replies or retained data.
# Specialised callers add their carried origins through request construction.
MODEL_INPUTS = contract('source:model_inputs')

SDK_SENDS = {'g6.harness.verification_proposer._RecordedMessages.create': MODEL_INPUTS}

# Identity declarations are separate from recipient classification. Adding a
# caller to classification alone cannot silently add a source declaration.
MODELS = {name: MODEL_INPUTS for name in (
    'g6.core.llm.LLMCaller', 'g6.core.llm.EmptyRetry', 'g6.core.llm.TimingLLMCaller',
    'g6.core.llm.FallbackCaller', 'g6.core.llm.FakeLLM', 'g6.core.llm.NoModel',
    'g6.core.llm.UnusableModel', 'g6.core.llm._NoKey', 'g6.core.llm.OllamaCaller',
    'g6.core.llm.OpenAICompatibleCaller', 'g6.core.llm.AnthropicCaller',
    'g6.core.host_models._HostCaller', 'g6.core.host_models.ClaudeCodeCaller', 'g6.core.host_models.CodexCaller',
    'g6.core.consent_callers._Consent', 'g6.core.consent_callers._Unknown',
    'g6.core.consent_callers.CallerWrapper', 'g6.core.consent_callers.ConsentClaude',
    'g6.core.consent_callers.ConsentCodex', 'g6.reasoning.budget.MeteredCaller',
    'g6.metaharness.measurement.TraceCaller', 'g6.metaharness.loop._Counted',
    'g6.harness.verification_proposer._Limits', 'g6.harness.verification_proposer.StudyCaller',
    'g6.harness.completion_loop.ToolSession', 'g6.self_maintenance.usage.WatchedClaude',
    'g6.self_maintenance.usage._Watched', 'g6.self_maintenance.usage.WatchedCodex',
    'g6.grounding.judges.nli.LocalNLICaller', 'g6.metaharness.lora.AdapterCaller',
    'g6.harness.improvement._Silent', 'g6.harness.improvement._Prompted', 'g6.grounding.model_reading._Caller',
)}


def model_sources():
    # Every guarded send retains the generic scope beside its constructed origins.
    return cloud.boundary_sources(MODEL_INPUTS.sources(), carried=cloud.prompt_sources())


def tool_declaration(fn):
    explicit = getattr(fn, '_g6_declaration', None)
    if explicit is not None:
        return explicit
    if fn.__module__ in ('g6.mcp', 'g6.mcp.cloud_consent'):
        return TOOLS.get(fn.__name__)
    return None
