# SPDX-License-Identifier: Apache-2.0
"""Repair-one roots: inventories are discovered from product Python, not line numbers."""
import ast
import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastmcp import Client
from mcp.types import Implementation

from g6.core import cloud_consent as cloud, consent_declarations as declarations
from g6.core.llm import LLMError
from g6.mcp import build_server
from g6.mcp.cloud_consent import request_grant
from g6.workforce import repo_tests
from tests.host_stand_in import stand_in_hosts

ROOT = Path(__file__).resolve().parents[2]


def source_sites(extra=()):
    """Resolve cloud-source aliases, then list each enclosing builder/normaliser."""
    found = set()
    for path in [*(ROOT / 'src/g6').rglob('*.py'), *extra]:
        module = ('.'.join(path.relative_to(ROOT / 'src').with_suffix('').parts)
                  if ROOT / 'src' in path.parents else 'new')
        tree = ast.parse(path.read_text(encoding='utf-8'))
        aliases = ({name: module + '.' + name for name in (
            'Source', 'boundary_sources', 'request_sources', 'bind_output', 'admission',
            'current_sources', 'output_sources', 'record_sources', 'freeze_output', 'read_retained', 'write_retained')}
                   if module == 'g6.core.cloud_consent' else {})
        if module == 'g6.harness.completion_loop':
            aliases.update({name: module + '.' + name for name in ('_scouts', '_scout')})
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                aliases.update({a.asname or a.name: a.name for a in node.names})
            if isinstance(node, ast.ImportFrom) and node.module:
                aliases.update({a.asname or a.name: node.module + '.' + a.name for a in node.names})

        def qualified(node):
            if isinstance(node, ast.Name):
                return aliases.get(node.id, node.id)
            if isinstance(node, ast.Attribute):
                return qualified(node.value) + '.' + node.attr
            return ''

        for _ in range(len(aliases) + 1):
            previous = dict(aliases)
            for node in ast.walk(tree):
                if isinstance(node, ast.Assign) and isinstance(node.value, (ast.Name, ast.Attribute)):
                    for target in node.targets:
                        if isinstance(target, ast.Name) and not any(
                                isinstance(n, ast.Name) and n.id == target.id for n in ast.walk(node.value)):
                            aliases[target.id] = qualified(node.value)
            if aliases == previous:
                break

        def visit(node, owners=()):
            if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                owners = (*owners, node.name)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and any(
                    arg.arg in ('carried', 'directories', 'sources') for arg in (*node.args.args, *node.args.kwonlyargs)):
                # Scope this structural check to consent types, not other G6
                # document Source classes with independent contracts.
                if any(value.startswith('g6.core.cloud_consent.') or value == 'g6.core.cloud_consent'
                       for value in aliases.values()):
                    found.add(module + ('.' + '.'.join(owners) if owners else ''))
            if isinstance(node, ast.Call):
                name = qualified(node.func)
                if name in {'g6.core.consent_declarations.model_sources',
                            'g6.core.semantic.directory_sources',
                            'g6.core.semantic.file_sources', 'g6.core.semantic.read_text',
                            'g6.harness.completion_loop._scouts', 'g6.harness.completion_loop._scout'} or (
                    name.startswith('g6.core.cloud_consent.') and name.rsplit('.', 1)[-1] in {
                    'Source', 'text', 'boundary_sources', 'request_sources', 'bind_output',
                    'admission', 'current_sources', 'output_sources', 'record_sources',
                    'freeze_output', 'read_retained', 'write_retained',
                }):
                    found.add(module + ('.' + '.'.join(owners) if owners else ''))
            for child in ast.iter_child_nodes(node):
                visit(child, owners)
        visit(tree)
    return found


# A new source builder must get a planted case and an explicit review here.
SOURCE_SITES = {
    # W2b: derive forwards the task's explicit sources; at_prompt records that origin before saving
    # its proposal. Proposer.intent constructs the guarded, metered request, and its nested ask
    # installs those sources around complete_structured. No repository context is sent by intent.
    # Prompt integration and one-send reservation: tests/harness/test_precoding.py.
    'g6.harness.precoding.derive',
    'g6.harness.precoding.at_prompt',
    'g6.harness.verification_proposer.Proposer.intent',
    'g6.harness.verification_proposer.Proposer.intent.ask',
    # 0.5.0 selection by meaning: g6_select's rerank="model" declares client_request for its one guarded send
    # (model_json) and reads, before sending, the admission that send and the reply carrying it would get
    # (_admitted: the same model_sources and carried origins admission computes; it records nothing).
    # Planted in tests/core/test_select_by_meaning.py: the calling host's model with and without the person's
    # model_inputs grant over MCP, and a client whose provider is not the model's (no source, no refused provider).
    'g6.core.semantic_proposals.model_json',
    'g6.core.semantic_proposals._admitted',
    'g6.harness.completion_hook._again',
    'g6.harness.completion_hook._task',
    # lim-stop merge Repair 2: a damaged prompt-join journal records UNKNOWN before
    # refusing; a checked journal grants nothing. Planted: test_damaged_join_journal_records_unknown.
    'g6.harness.completion_hook._join_read',
    # lim-stop merge Repair 3: 5a94e567 adds the exact-task retry receipt reader;
    # damaged bytes record UNKNOWN and refuse, never treating damage as a fresh prompt.
    # Planted: test_damaged_prompt_retry_receipt_records_unknown.
    'g6.harness.completion_hook._same_prompt',
    # 8c1faf9b extracts checked ordered handoff reads; damage records UNKNOWN and refuses.
    # Planted: test_damaged_prompt_handoffs_record_unknown.
    'g6.harness.completion_hook._prompt_handoffs',
    # 984f01f4 moves _record and _prompt_dispatch's direct cloud.write_retained calls
    # to this alias-safe successor. Both callers still exist; their retained-write
    # duty now lives here. No origin or grant is added by writing bytes and a receipt.
    # Planted: test_retained_writer_and_state_reader_preserve_sources.
    'g6.harness.completion_record.write_retained',
    'g6.agents._runtime.consent.process_admission',
    'g6.core.consent_callers._Consent.complete',
    'g6.core.consent_callers._Consent.complete_with_images',
    'g6.core.consent_callers._Unknown.complete',
    'g6.core.consent_callers._Unknown.complete_with_images',
    'g6.core.consent_declarations.Declaration.sources',
    'g6.core.consent_declarations.model_sources',
    # Semantic seam: the one interpreting send joins its question and carried sources before guard.
    # Planted case: test_semantic_more_sites.test_cloud_consent_is_checked_without_poisoning_reply.
    'g6.core.semantic._send',
    # Repair 2: repository, workspace and folder-text roots are declared by one seam helper, only for an explicit
    # caller; a refused root is UNKNOWN. Planted cases: tests/_review_lanec1/test_lc1_consent_repository_content.py,
    # test_semantic_repair1.test_s2_folder_text_needs_its_own_grant,
    # test_semantic_repair2.test_device_named_root_with_explicit_cloud_caller_keeps_fixed_result.
    'g6.core.semantic.directory_sources',
    # Repair 3: file-origin refusals and each directory helper caller remain visible to this inventory.
    # Planted cases: test_semantic_repair2.test_read_outside_root_is_unknown_even_if_root_changes_before_declaration,
    # test_every_root_of_a_two_root_retriever_is_declared, test_workspace_note_lists_the_reading, and
    # test_semantic_repair1.test_s2_folder_text_needs_its_own_grant.
    'g6.core.semantic.file_sources',
    'g6.core.semantic.read_text',
    'g6.context.retrieve.Retriever.retrieve',
    'g6.context.workspace.Workspace._notes',
    'g6.grounding.retrieval.TextRetriever.search',
    # Read-bound folder origins: test_semantic_read_origins (offline, identity mismatch, cached source retention).
    'g6.grounding.retrieval.TextRetriever.from_folder',
    # Planted knowledge passages: test_lc1_knowledge_search.py (local search, no folder grant).
    'g6._context_engine._engine._fused',
    'g6.harness.completion_loop.ToolSession.run',
    # the consent merge into the 0.3 line: each owned host launch takes the check (planted in
    # tests/metaharness/test_consent_watched_hosts.py)
    'g6.harness.completion_loop.ToolSession._launch',
    'g6.self_maintenance.usage._complete_host',
    'g6.self_maintenance.usage.WatchedClaude._launch',
    'g6.core.consent_callers.host_admission',
    'g6.harness.completion_loop._advance',
    'g6.harness.completion_loop._advance_inner',
    'g6.harness.completion_loop._advance_inner.check',
    'g6.harness.completion_loop._read',
    'g6.harness.completion_loop._load',
    'g6.harness.completion_loop._save',
    # lim-stop merge Repair 2: a repeated completion report carries the saved state's
    # origins, including UNKNOWN, after its task binding matches. Planted:
    # test_ended_reply_keeps_the_retained_reports_sources (revoked and unknown origins).
    'g6.harness.completion_loop._ended_reply',
    # lim-stop merge Repair 3: 984f01f4 adds the checked completion reader; corrupt
    # records yield no completion and record UNKNOWN. Planted:
    # test_damaged_finish_record_records_unknown.
    'g6.harness.completion_loop._finish_record',
    # 19da4fd1 extracts the receipt-checked state reader. Typed reads retain serialized
    # origins but grant nothing. Planted: test_retained_writer_and_state_reader_preserve_sources
    # and test_retained_state_refuses_damaged_bytes_or_shape.
    'g6.harness.completion_loop._retained_state',
    'g6.harness.completion_loop._snapshot_probe',
    'g6.harness.completion_loop.read_report',
    'g6.harness.completion_loop._scout',
    'g6.harness.completion_loop.harness',
    'g6.harness.completion_loop.prepare',
    'g6.harness.completion_loop.run_critic',
    'g6.harness.completion_loop.source_refs',
    'g6.harness.completion_loop.review_round.run',
    'g6.harness.completion_loop._scouts',
    'g6.harness.verification_proposer.Proposer._ask',
    'g6.harness.verification_proposer.context',
    'g6.mcp.cloud_consent._source_function.invoke',
    'g6.mcp.cloud_consent.protect_reply',
    'g6.mcp.consent_controls.host_controls',
    'g6.mcp.consent_controls.public_instructions',
    'g6.mcp.consent_transport._Stream.send',
    'g6.mcp.consent_transport._Stream.send.handoff',
    # 0b400900 (rc-030): the one guarded freeze of a reply moved into core (external_data.freeze_output, which detached
    # calls); mcp.mission.reply now takes its sources through detached and calls no consent builder itself, so it left
    # the list. Planted case: tests/core/test_repair_external_guidance.py,
    # test_default_filter_preserves_existing_source_custody (a bound source survives the freeze).
    'g6.core.external_data.freeze_output',
    # 2026-11-16 (repair 1): g6_confirm_behaviour's read of a saved review carries that review's recorded sources
    # (planted in tests/s16r3/test_review_binding_reaches_confirm.py)
    'g6.mcp.behaviour._carried',
    # Repair 2: asked entries retain the capture's sources and exact input ids; pending_sources restores them only
    # for the original provider/session, and _shared runs the common pre-dialog refusal check. Planted cases:
    # tests/s16r3/test_question_source_store.py (lost identity, other session/provider, legacy and revokes), and
    # tests/s16r3/test_pending_question_sources.py (MCP retries, restart, and no dialog on refusal).
    # Reply follow-up: the sources an asked entry retains are built by asking_sources, which _provenance records and
    # g6_confirm_behaviour checks before it spends anything (tests/_review_reply4, tests/s16r3/test_reply_followup.py).
    'g6.harness.question_store.asking_sources',
    'g6.harness.question_store.pending_sources',
    'g6.mcp.behaviour._shared',
    'g6.mcp.review_reply.finish',
    # 2026-11-16: a saved review's sources, recorded beside it and read back by finish; a record that does not read
    # back is the storage folder's source (planted in tests/s16r3/test_review_reaches_asker.py)
    'g6.mcp.review_reply.record',
    'g6.mcp.review_reply.carried',
    'g6.metaharness.jobs.Jobs._run',
    # 2026-11-16 (repair 1): the submitting call's inputs as the sources of a reply derived from its job, for the same
    # session and provider only (planted in tests/s16r3/test_review_reaches_asker.py)
    'g6.metaharness.jobs.Jobs.origin_inputs',
    'g6.metaharness.jobs.Jobs._status_reply',
    'g6.metaharness.jobs.Jobs.start',
    'g6.metaharness.jobs.Jobs.status',
    'g6.mcp.review_loop.step',
    'g6.mcp.review_loop._asked',
    'g6.mcp.review_loop._step',
    'g6.self_maintenance.digest.read',
    'g6.self_maintenance.digest.write',
    'g6.core.consent_callers.sdk_send',
    'g6.core.consent_callers._sdk_call',
    'g6.core.cloud_consent',
    # _basis builds only the empty review-purpose lookup used by the existing grant rule;
    # it creates no content source and grants nothing. tests/e2e/test_stop_hook_investigator.py
    # challenges the review-purpose scope and a missing or declined review grant.
    'g6.core.cloud_consent._basis',
    'g6.core.cloud_consent.boundary_sources',
    'g6.core.cloud_consent.bind_output',
    'g6.core.cloud_consent.output_sources',
    'g6.core.cloud_consent.prompt_sources',
    'g6.core.cloud_consent.prompt_state',
    'g6.core.cloud_consent.freeze_output',
    'g6.core.cloud_consent.collect_sources',
    'g6.core.cloud_consent.request_sources',
    'g6.core.cloud_consent.admission',
    # admission's own rule, decided before an owned host launch looks for its program. Planted cases:
    # tests/metaharness/test_consent_watched_hosts.py (a watched Claude or Codex, or a session, with no grant is refused
    # for consent and its program is never looked for).
    'g6.core.cloud_consent.refuse_unshared',
    'g6.core.cloud_consent.record_sources',
    'g6.core.cloud_consent.withheld_message',
    'g6.mcp.cloud_consent.withheld_reply',
    'g6.mcp.consent_transport.prepare',
    # The Context Engine (section 12). Planted cases: tests/core/test_mcp_knowledge.py (an ungranted source, an
    # unknown client, a revoked grant, mixed sources) and tests/knowledge/test_engine_scope.py. _scope.access is here
    # for its `sources` argument, which narrows source registrations and builds no consent source.
    'g6._context_engine._engine._source',
    'g6._context_engine._graph.traverse',
    # G6's own model calls over indexed passages run under the sources of what they send. Planted cases:
    # tests/knowledge/test_relations.py (an extraction without a grant sends nothing) and tests/knowledge/test_planner.py
    # (a reformulation by a model the sources are not shared with is refused).
    'g6._context_engine._planner.run',
    'g6._context_engine._relations.extract',
    # CER-1/CER-3 repair: importing consent for the write lock and late-use grant check brings usable's existing
    # sources parameter under this inventory. It only narrows registration ids; it builds no consent source.
    # Planted cases: tests/knowledge/test_engine_scope.py::test_caller_can_only_narrow and
    # tests/knowledge/test_engine_context.py::test_withheld_sources_are_absent_from_the_pack.
    'g6._context_engine._registry.ProjectStore.usable',
    'g6._context_engine._scope.access',
    'g6._context_engine._support.support_for',
    'g6.mcp.knowledge._declined',
    'g6.mcp.knowledge._ok',
    'g6.mcp.knowledge._refused',
    'g6.mcp.knowledge._summary_source',
    'g6.mcp.knowledge.register.g6_knowledge_context',
    'g6.mcp.knowledge.register.g6_knowledge_count',
    'g6.mcp.knowledge.register.g6_knowledge_search',
    # Section 14 S5: each arm's prompt is its consent source, and the agent's call and the judge's both run under it.
    # Planted cases: tests/learning/test_paired_receipts.py (a cloud agent with no grant: both arms refused, nothing
    # sent; both sends inside request_sources).
    'g6.learning.paired_eval.PairedEvaluator._arm',
    # design section 17: the workflow tools' one reply maker, the feedback reply maker, and the two places a review
    # reply gains the workflow field or note (planted cases: tests/core/test_mcp_workflow_consent.py,
    # test_mcp_workflow_view.py, test_mcp_feedback.py)
    'g6.mcp.workflow._feedback_reply',
    'g6.mcp.workflow._noted',
    'g6.mcp.workflow._reply',
    'g6.mcp.workflow.attach',
    # The owner's decision 1 (2026-11-16): G6's built-in catalogue is public, and an installed extension's text carries
    # component_catalogue. Planted cases: tests/core/test_catalogue_exemption.py (without the grant an extension is
    # left out of g6_components and g6_find and g6_describe of it is withheld; with it, shown and disclosed).
    'g6.mcp.catalogue.carry',
    # b62cfd80: a withheld extension catalogue keeps only shipped entries, even
    # if an earlier result included extensions. Planted:
    # test_catalogue_refusal_keeps_only_shipped_results.
    'g6.mcp.catalogue.catalogue_reply',
    # 3d45b793: a withheld reply's repair block reads its sources' ids to keep a sharing dialog the person declined
    # closed in that session; it builds no source and sends nothing. Planted cases: tests/core/test_mcp_repair.py (a
    # withheld reply carries the person's dialog) and tests/core/test_repair_boundaries_review1.py.
    'g6.mcp.repair.consent_block',
    # rc030-card (end-of-task card, from wire-evidence-fu2): each cited task event set is bound to the project's
    # workflow source ("card-events", "certificate-task-events"), and evidence.read cites nothing when the asking
    # client lacks that grant. Planted cases: tests/_review_evid_1/test_evidence_boundaries.py (unshared is withheld),
    # tests/_review_evid_3/test_review3_boundaries.py (withheld cites nothing), tests/workflow/test_evidence_routes.py
    # (refresh keeps the producer's own sources). evidence.outcome_sources builds no source: it is listed only because
    # it takes a parameter named sources (check-file digests) in a module that imports cloud_consent's sha256.
    'g6.mcp.workflow.finishing.refresh',
    'g6.harness.completion_loop._record_report',
    'g6.workforce.coding_certificate.workflow_justification',
    'g6.harness.workflow.evidence.outcome_sources',
    # W1a (R-X1, D-12): probe custody's one publication writes each retained file through
    # cloud_consent.write_retained; it builds no consent source and sends nothing.
    'g6.harness.probe_custody._publish',
    # Retained hook task text keeps review-task:<repository>; ordinary MCP text keeps
    # its exact input digest. No grant is inferred here. Planted: test_stop_hook_investigator.py.
    'g6.harness.completion_defaults.task_source',
    # Tool-less investigation declares repository, task and constructed model inputs,
    # retaining enclosing origins. Planted: tests/harness/test_investigator.py and
    # test_investigator_repair1.py::test_f02_claude_declares_repository_origin_and_keeps_enclosing_sources.
    'g6.harness.investigator.CompletionSession.run',
    # The exact-task proposal store retains the writer's sources, verifies the saved
    # bytes before recording them, and records UNKNOWN on damage; it confers no grant.
    # Planted: tests/harness/test_premortem_wiring.py::test_store_is_exact_task_and_damaged_bytes_are_not_admitted.
    # Optional review input is selected against its recipient's existing rule before
    # recording its sources; tests/core/test_premortem_consent.py challenges omission,
    # inclusion, enclosing custody and revocation at the eventual send.
    'g6.harness.premortem_store.load',
    'g6.harness.premortem_store.save',
    # Metadata (including store location and counts) has completion_history custody;
    # registration also applies the issued request/repository declaration.
    # Planted: tests/core/test_learning_history_consent.py (granted and revoked repository).
    'g6.mcp.learning_history._reply',
}


def test_every_source_builder_is_inventoried():
    assert source_sites() == SOURCE_SITES


def test_inventory_detects_a_new_alias_builder(tmp_path):
    path = tmp_path / 'fresh.py'
    path.write_text('from g6.core import cloud_consent as c\nselect = c.current_sources\n'
                    'def shrink():\n    return select()[:1]\n')
    assert source_sites((path,)) - SOURCE_SITES == {'new.shrink'}


def test_inventory_detects_a_scout_entry_without_source_annotations(tmp_path):
    path = tmp_path / 'fresh.py'
    path.write_text('from g6.harness.completion_loop import _scouts as enter\n'
                    'def unrecorded_entry():\n    return enter(private_context)\n')
    assert source_sites((path,)) - SOURCE_SITES == {'new.unrecorded_entry'}


@pytest.mark.parametrize('unknown', [False, True])
def test_ended_reply_keeps_the_retained_reports_sources(tmp_path, monkeypatch, unknown):
    from dataclasses import asdict
    from g6.harness import completion_loop as loop

    marker = 'PRIVATE_RETAINED_COMPLETION_REPORT'
    source = cloud.UNKNOWN if unknown else cloud.Source.text('document:completion-report', 'report', marker)
    cloud.revoke(source.source_id, 'openai:codex')
    binding = {'repo': str(tmp_path), 'task': 'synthetic task', 'base': 'base'}
    record = {'state': {'consent_sources': [asdict(source)]},
              'completion': {'binding': binding, 'report': marker, 'patch': ''}}
    monkeypatch.setattr(loop, '_finish_record', lambda session: record)
    with cloud.collect_sources() as capture:
        reply = loop._ended_reply(tmp_path, {'task_binding': binding}, '', 'clean')
        assert reply.text == marker and reply.note == loop.ALREADY_ENDED
        assert source in capture.sources
        with pytest.raises(LLMError, match=cloud.REQUIRED):
            with cloud.admission('openai:codex', capture.sources, cloud.sha256(marker)):
                pytest.fail('a repeated report lost its revoked or unknown origin')


@pytest.mark.parametrize('damage', ['checksum', 'json'])
def test_damaged_join_journal_records_unknown(tmp_path, damage):
    from g6.harness import completion_hook as hook

    path = tmp_path / 'prompt_join_task.json'
    body = ('{"payload": {"task": "PRIVATE_JOIN_TASK"}, "sha256": "wrong"}'
            if damage == 'checksum' else '{')
    path.write_text(body, encoding='utf-8')
    with cloud.collect_sources() as capture:
        with pytest.raises(ValueError, match=cloud.REQUIRED):
            hook._join_read(path, None)
        assert cloud.UNKNOWN in capture.sources


@pytest.mark.parametrize('damage', ['checksum', 'json'])
def test_damaged_prompt_retry_receipt_records_unknown(tmp_path, damage):
    from g6.harness import completion_hook as hook, completion_record

    asked = {'repo': str(tmp_path), 'task': 'PRIVATE_PRIOR_TASK', 'base': 'base'}
    prompt = 'PRIVATE_RETRY_PROMPT'
    body = (completion_record.canonical(dict(binding=asked, prompt=prompt))
            if damage == 'checksum' else b'{')
    (tmp_path / 'prompt_input.json').write_bytes(body)
    (tmp_path / 'prompt_input.sha256').write_text(
        '0' * 64 if damage == 'checksum' else cloud.sha256(body), encoding='ascii')
    with cloud.collect_sources() as capture:
        with pytest.raises(ValueError, match=cloud.REQUIRED):
            hook._same_prompt(tmp_path, asked, prompt)
        assert cloud.UNKNOWN in capture.sources


@pytest.mark.parametrize('damage', ['checksum', 'json', 'shape'])
def test_damaged_prompt_handoffs_record_unknown(tmp_path, damage):
    from g6.harness import completion_hook as hook, completion_record

    payload = {'previous': 'PRIVATE_HANDOFF_TASK'}
    body = (b'{' if damage == 'json' else completion_record.canonical(dict(
        payload=payload, sha256='0' * 64 if damage == 'checksum' else cloud.sha256(
            completion_record.canonical(payload)))))
    (tmp_path / 'prompt_handoff.json').write_bytes(body)
    with cloud.collect_sources() as capture:
        with pytest.raises(ValueError, match=cloud.REQUIRED):
            hook._prompt_handoffs(tmp_path)
        assert cloud.UNKNOWN in capture.sources


@pytest.mark.parametrize('damage', ['checksum', 'json'])
def test_damaged_finish_record_records_unknown(tmp_path, damage):
    from g6.harness import completion_loop as loop, completion_record

    body = (b'{' if damage == 'json' else completion_record.canonical(dict(
        payload={'report': 'PRIVATE_DAMAGED_COMPLETION_REPORT'}, sha256='0' * 64)))
    (tmp_path / 'finish.json').write_bytes(body)
    with cloud.collect_sources() as capture:
        assert loop._finish_record(tmp_path) is None
        assert cloud.UNKNOWN in capture.sources
        with pytest.raises(LLMError, match=cloud.REQUIRED):
            with cloud.admission('openai:codex', capture.sources, cloud.sha256(body)):
                pytest.fail('a damaged completion was admitted without its unknown origin')


@pytest.mark.parametrize('unknown', [False, True])
def test_retained_writer_and_state_reader_preserve_sources(tmp_path, unknown):
    from dataclasses import asdict
    from g6.harness import completion_loop as loop, completion_record

    marker = 'PRIVATE_RETAINED_STATE'
    source = cloud.UNKNOWN if unknown else cloud.Source.text('document:retained-state', 'state', marker)
    cloud.revoke(source.source_id, 'openai:codex')
    state = {'stop': marker, 'consent_sources': [asdict(source)]}
    path = tmp_path / 'state.json'
    body = completion_record.canonical(state)
    completion_record.write_retained(path, body)
    assert path.read_bytes() == body
    assert path.with_suffix('.sha256').read_text(encoding='ascii') == cloud.sha256(body)
    restored = loop._retained_state(path)
    assert restored == state
    refs = loop.source_refs(restored)
    assert source in refs
    with pytest.raises(LLMError, match=cloud.REQUIRED):
        with cloud.admission('openai:codex', refs, cloud.sha256(marker)):
            pytest.fail('retained bytes lost their revoked or unknown origin')


@pytest.mark.parametrize('damage', ['checksum', 'json', 'shape'])
def test_retained_state_refuses_damaged_bytes_or_shape(tmp_path, damage):
    from g6.harness import completion_loop as loop, completion_record

    # Correct receipts do not make malformed JSON or typed state reusable.
    body = b'{' if damage == 'json' else completion_record.canonical(dict(
        stop='PRIVATE_DAMAGED_STATE', done='not a boolean'))
    path = tmp_path / 'state.json'
    path.write_bytes(body)
    path.with_suffix('.sha256').write_text(
        '0' * 64 if damage == 'checksum' else cloud.sha256(body), encoding='ascii')
    with pytest.raises(ValueError):
        loop._retained_state(path)


def file_access_sites(extra=()):
    """All workspace handoffs and explicit directory grants in coding-process code."""
    paths = [*(ROOT / 'src/g6/agents').rglob('*.py'), ROOT / 'src/g6/harness/completion_loop.py', *extra]
    rows = set()
    for path in paths:
        tree = ast.parse(path.read_text(encoding='utf-8'))
        def visit(node, owners=()):
            if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                owners = (*owners, node.name)
            if isinstance(node, ast.Call):
                for keyword in node.keywords:
                    if keyword.arg == 'cwd':
                        rows.add(('.'.join(owners), 'cwd', ast.unparse(keyword.value)))
            if isinstance(node, (ast.List, ast.Tuple)):
                for i, child in enumerate(node.elts[:-1]):
                    if isinstance(child, ast.Constant) and child.value in ('--add-dir', '--cd', '--directory', '-C'):
                        rows.add(('.'.join(owners), child.value, ast.unparse(node.elts[i + 1])))
            for child in ast.iter_child_nodes(node):
                visit(child, owners)
        visit(tree)
    return rows


FILE_ACCESS = {
    ('consent_run', 'cwd', 'cwd'),
    ('CliAgentRunner.require.version', 'cwd', 'scratch'),
    ('CliAgentRunner.run', 'cwd', 'cwd'),
    ('ClaudeCodeRuntime.run', 'cwd', 'workspace'),
    ('CodexRuntime.run', 'cwd', 'workspace'),
    ('ToolSession.run', '--add-dir', 'host_models._plain(where)'),
}


def test_process_file_access_arguments_have_an_admission_source(tmp_path):
    assert file_access_sites() == FILE_ACCESS
    fresh = tmp_path / 'extra.py'
    fresh.write_text("def widened():\n    return ['--add-dir', private_directory]\n")
    assert file_access_sites((fresh,)) - FILE_ACCESS == {('widened', '--add-dir', 'private_directory')}


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))


def grant(scope, provider='openai:codex'):
    class Dialog:
        async def elicit_form(self, **kwargs):
            return SimpleNamespace(action='accept', content={'value': 'Repair test person'})
    assert asyncio.run(request_grant(SimpleNamespace(session=Dialog(), request_id='grant'),
                                     scope, provider))['status'] == 'granted'


@pytest.mark.parametrize('unknown', [False, True])
def test_one_join_keeps_carried_sources_and_directory_access(tmp_path, unknown):
    join = getattr(cloud, 'boundary_sources', None)
    assert join is not None, 'boundaries have no common additive source builder'
    carried = cloud.UNKNOWN if unknown else cloud.Source.text('document:revoked', 'passage', 'PRIVATE')
    declared = cloud.Source.text('model_inputs', 'producer', '')
    grant('model_inputs')
    cloud.revoke(carried.source_id, 'openai:codex')
    with cloud.request_sources((carried,)):
        refs = join((declared,), directories=(tmp_path,))
    assert carried in refs and declared in refs
    assert cloud.repository_source(tmp_path) in {s.source_id for s in refs}
    with pytest.raises(LLMError, match=cloud.REQUIRED):
        with cloud.admission('openai:codex', refs, cloud.sha256('PRIVATE')):
            pytest.fail('revoked or unknown carried content was admitted')


@pytest.mark.parametrize('builder', ['model', 'request', 'bind', 'new-binding', 'controls', 'retained', 'checkpoint'])
def test_every_source_transform_preserves_explicit_unknown(builder):
    from dataclasses import asdict
    from g6.harness.completion_loop import source_refs
    from g6.mcp.consent_controls import host_controls
    from g6.metaharness.jobs import Jobs
    with cloud.collect_sources(), cloud.request_sources((cloud.UNKNOWN,)):
        if builder == 'model':
            refs = declarations.model_sources()
        elif builder == 'request':
            with cloud.request_sources((cloud.Source.text('model_inputs', 'x', ''),)):
                refs = cloud.current_sources()
        elif builder == 'bind':
            value = {}
            cloud.bind_output(value, (cloud.UNKNOWN,))
            cloud.bind_output(value, (cloud.Source.text('model_inputs', 'x', ''),))
            refs = cloud.output_sources(value)
        elif builder == 'new-binding':
            value = cloud.bind_output({}, (cloud.Source.text('model_inputs', 'x', ''),))
            refs = cloud.output_sources(value)
        elif builder == 'controls':
            value = cloud.bind_output({}, (cloud.UNKNOWN,))
            refs = cloud.output_sources(host_controls(value, {}, sources=()))
        elif builder == 'checkpoint':
            refs = source_refs({'consent_sources': [asdict(cloud.UNKNOWN)]})
        else:
            jobs = Jobs()
            try:
                started = jobs.start(lambda: cloud.bind_output({'text': 'PRIVATE'}, (cloud.UNKNOWN,)),
                                     compact=lambda value, ident: cloud.bind_output({'text': value['text']}, ()))
                jobs.close()
                refs = cloud.output_sources(jobs.status(started['job_id']))
            finally:
                jobs.close()
        assert cloud.UNKNOWN in refs, f'{builder} erased explicit unknown provenance'


@pytest.mark.parametrize('unknown', [False, True])
@pytest.mark.parametrize('boundary', ['model', 'images', 'sdk', 'process', 'scout', 'critic', 'proposer', 'mcp'])
def test_carried_source_is_planted_on_every_content_boundary(tmp_path, monkeypatch, boundary, unknown):
    import time
    from g6.agents._runtime.consent import consent_run
    from g6.agents._runtime.model import AgentRefusal
    from g6.core import consent_callers as callers, host_models
    from g6.harness import completion_loop as loop, verification_proposer as proposer
    marker = 'PRIVATE_CARRIED_BOUNDARY'
    carried = cloud.UNKNOWN if unknown else cloud.Source.text('document:revoked', 'passage', marker)
    sent = []
    for provider in ('openai:codex', 'anthropic:claude_code', 'anthropic:api'):
        for scope in ('model_inputs', 'agent_environment', 'declared', cloud.repository_source(tmp_path),
                      cloud.input_source('task')):
            grant(scope, provider)
        cloud.revoke(carried.source_id, provider)
    monkeypatch.setattr(host_models.CodexCaller, 'complete',
                        lambda self, system, user, **kwargs: sent.append(user) or 'fake reply')
    monkeypatch.setattr(host_models.CodexCaller, 'complete_with_images',
                        lambda self, system, user, images, **kwargs: sent.append(user) or 'fake reply', raising=False)
    with cloud.request_sources((carried,)):
        try:
            if boundary == 'model':
                callers.guard(host_models.CodexCaller()).complete('', marker)
            elif boundary == 'images':
                callers.guard(host_models.CodexCaller()).complete_with_images('', marker, [])
            elif boundary == 'sdk':
                class SDK(callers.SDKClient):
                    base_url = 'https://api.anthropic.com'
                with callers.sdk_send(SDK(), {'prompt': marker}):
                    sent.append(marker)
            elif boundary == 'process':
                consent_run(SimpleNamespace(run=lambda *args, **kw: sent.append(kw['prompt'])), ['fake'],
                            provider='openai:codex', prompt=marker, cwd=tmp_path)
            elif boundary == 'scout':
                from contextlib import contextmanager
                files = tmp_path / 'files'
                files.mkdir()
                @contextmanager
                def folders():
                    yield tmp_path, files
                monkeypatch.setattr(host_models, '_folders', folders)
                monkeypatch.setattr(host_models, '_environment', lambda *args: {})
                monkeypatch.setattr(loop.ToolSession, 'locate', lambda self: 'fake')
                monkeypatch.setattr(host_models, '_run', lambda argv, text, *args: sent.append(text) or (0, '{}', ''))
                # No host scratch allocation is needed when admission refuses.
                loop.ToolSession().run(marker, tmp_path, tmp_path, 1)
            elif boundary == 'critic':
                monkeypatch.setattr(loop, '_pack', lambda *args: marker)
                monkeypatch.setattr(loop, '_masked_pack', lambda *args: (marker, False))
                loop.run_critic(SimpleNamespace(repo=tmp_path, sources=('code.py',)), 'task',
                                host_models.CodexCaller(), '', tmp_path, patch=repo_tests.DiffRead('patch', ()),
                                system_sources=())
            elif boundary == 'proposer':
                obj = object.__new__(proposer.Proposer)
                obj.ready = obj.stopped = ''
                obj.deadline, obj.room, obj.stage = time.monotonic() + 100, 1, ['']
                obj.model, obj.found = 'fake', SimpleNamespace(activities=[])
                obj.context = proposer.RepositoryContext(marker, (), (), ())
                # LEAD NOTE 2026-12-01 (R-F2 point 3 / D-2): the stand-in gains admission(); _ask now asks it
                obj.limits = SimpleNamespace(calls=[], admission=lambda: (True, 100.0))
                def send(*args, **kwargs):
                    callers.guard(host_models.CodexCaller()).complete('', marker)
                    raise LLMError('synthetic end')
                monkeypatch.setattr(proposer, 'complete_structured', send)
                obj._ask('test', 'task', {}, object)
            else:
                server = build_server()
                @server.tool()
                @declarations.declares('source:declared')
                def retained() -> dict:
                    """Return a synthetic retained source for an egress check."""
                    return cloud.bind_output({'text': marker}, (carried,))
                async def read():
                    async with Client(server, client_info=Implementation(name='codex', version='repair')) as client:
                        return await client.call_tool('retained', {})
                reply = asyncio.run(read())
                if marker in str(reply):
                    sent.append(marker)
        except (LLMError, AgentRefusal):
            pass
    assert sent == [], (boundary, unknown)


@pytest.mark.parametrize('missing', ['cwd', 'where', 'model_inputs', 'agent_environment'])
def test_scout_same_run_without_each_grant_starts_no_process(tmp_path, monkeypatch, missing):
    from contextlib import contextmanager
    from g6.core import host_models
    from g6.harness.completion_loop import ToolSession
    cwd, where = tmp_path / 'repository', tmp_path / 'additional'
    cwd.mkdir()
    where.mkdir()
    scopes = {'cwd': cloud.repository_source(cwd), 'where': cloud.repository_source(where),
              'model_inputs': 'model_inputs', 'agent_environment': 'agent_environment'}
    for name, scope in scopes.items():
        if name != missing:
            grant(scope, 'anthropic:claude_code')
    sent = []
    files = tmp_path / 'files'
    files.mkdir()
    @contextmanager
    def folders():
        yield tmp_path, files
    monkeypatch.setattr(host_models, '_folders', folders)
    monkeypatch.setattr(host_models, '_environment', lambda *args: {})
    monkeypatch.setattr(ToolSession, 'locate', lambda self: 'fake')
    monkeypatch.setattr(host_models, '_run', lambda *args: sent.append('PRIVATE_SCOUT_READ') or (0, '{}', ''))
    with pytest.raises(LLMError, match=cloud.REQUIRED):
        ToolSession().run('synthetic scout request', cwd, where, 1)
    assert sent == []


def test_workspace_and_environment_do_not_attribute_an_unscoped_prompt(tmp_path, monkeypatch):
    # Session approval is separate from the source grants challenged below.
    from g6.core import keys as session_keys
    monkeypatch.setattr(session_keys, 'read', lambda: {'G6_LLM_PROVIDER': 'codex'})
    from g6.agents._runtime.consent import consent_run
    from g6.agents._runtime.model import AgentRefusal
    sent = []
    for scope in (cloud.repository_source(tmp_path), 'agent_environment'):
        grant(scope)
    runner = SimpleNamespace(run=lambda *args, **kwargs: sent.append(kwargs['prompt']))
    with pytest.raises(AgentRefusal, match=cloud.REQUIRED):
        consent_run(runner, ['fake'], provider='openai:codex', prompt='PRIVATE_UNSCOPED_PROMPT', cwd=tmp_path)
    assert sent == []
    grant('document:prompt')
    with cloud.request_sources((cloud.Source.text('document:prompt', 'passage', 'PRIVATE_UNSCOPED_PROMPT'),)):
        consent_run(runner, ['fake'], provider='openai:codex', prompt='PRIVATE_UNSCOPED_PROMPT', cwd=tmp_path)
    assert sent == ['PRIVATE_UNSCOPED_PROMPT']


@pytest.mark.parametrize('unknown', [False, True])
@pytest.mark.parametrize('job', [False, True])
def test_sources_recorded_at_entry_travel_through_declared_results(monkeypatch, unknown, job):
    import json
    marker = 'PRIVATE_ENTRY_SOURCE'
    source = cloud.UNKNOWN if unknown else cloud.Source.text('document:entry', 'file', marker)
    cloud.revoke(source.source_id, 'openai:codex')
    grant('declared')
    grant('workflows')
    grant('jobs')
    initial = {'workflow': 'fake', 'task_input': 'literal'}
    grant(cloud.input_source(json.dumps(initial, sort_keys=True)))
    monkeypatch.setenv('G6_MCP_SENSITIVE', 'metaharness.run')
    def read():
        cloud.record_sources((source,))
        return {'text': marker}
    class Surface:
        def run(self, *args):
            return read()
    server = build_server(Surface())
    @server.tool()
    @declarations.declares('source:declared')
    def entry() -> dict:
        """Return a synthetic source recorded at tool entry."""
        return read()
    async def request():
        async with Client(server, client_info=Implementation(name='codex', version='repair')) as client:
            if not job:
                return await client.call_tool('entry', {})
            started = await client.call_tool('metaharness_run', initial)
            for _ in range(200):
                reply = await client.call_tool('metaharness_job', {'job_id': started.data['job_id'], 'detail': 'full'})
                if reply.data['status'] not in ('pending', 'running'):
                    return reply
                await asyncio.sleep(.005)
        raise AssertionError('synthetic job did not finish')
    assert marker not in str(asyncio.run(request()))


def test_scout_retry_carries_unknown_child_diagnostics(tmp_path, monkeypatch):
    import time
    from contextlib import contextmanager
    from g6.core import host_models
    from g6.harness import completion_loop as loop
    cwd, where, files = (tmp_path / name for name in ('repository', 'scout', 'files'))
    for folder in (cwd, where, files):
        folder.mkdir()
    for scope in (cloud.repository_source(cwd), cloud.repository_source(where), 'model_inputs', 'agent_environment'):
        grant(scope, 'anthropic:claude_code')
    @contextmanager
    def base(*args, **kwargs):
        yield cwd
    @contextmanager
    def scratch():
        yield tmp_path, files
    marker, sent = 'PRIVATE_UNKNOWN_CHILD_DIAGNOSTIC', []
    monkeypatch.setattr(loop, '_base_copy', base)
    monkeypatch.setattr(loop, 'run_set', lambda *a, **kw: loop.ProbeRun(1, {'test_probe': 'failed'}, {'test_probe': marker}))
    monkeypatch.setattr(loop, '_gate', lambda *args: ['needs more cases'])
    monkeypatch.setattr(loop, '_checks', lambda *args: ([], {}, []))
    monkeypatch.setattr(host_models, '_folders', scratch)
    monkeypatch.setattr(host_models, '_environment', lambda *args: {})
    monkeypatch.setattr(loop.ToolSession, 'locate', lambda self: 'fake')
    stand_in_hosts(monkeypatch, lambda system, text: sent.append(text) or 'fake reply')
    # Approve the synthetic tool session; unknown retry diagnostics remain withheld.
    monkeypatch.setattr(host_models.key_file, 'read', lambda: {'G6_LLM_PROVIDER': 'claude_code'})
    loop._scout(SimpleNamespace(repo=cwd), 'task', '{title} {text}', where, loop.ToolSession().run,
                time.monotonic() + 10000)
    assert len(sent) == 1
    assert marker not in str(sent)


def tool_arguments():
    async def collect():
        return {name: set(tool.parameters.get('properties', {}))
                for name, tool in (await build_server().get_tools()).items()}
    return asyncio.run(collect())


def test_all_mcp_arguments_classified_from_schema():
    kinds = getattr(declarations, 'TOOL_ARGUMENTS', {})
    actual = tool_arguments()
    assert actual and actual.keys() == kinds.keys()
    for name, arguments in actual.items():
        assert arguments == kinds[name].keys(), name
        assert set(kinds[name].values()) <= {'content', 'pointer'}, name


def test_supplied_pointer_and_mismatched_input_bytes_cannot_grant(tmp_path):
    for source in (cloud.Source.text(cloud.repository_source(tmp_path), 'file', 'PRIVATE_NAME'),
                   cloud.Source.text(cloud.input_source('path'), 'file', 'PRIVATE_NAME')):
        with pytest.raises(LLMError, match=cloud.REQUIRED):
            with cloud.admission('openai:codex', (source,), cloud.sha256('PRIVATE_NAME'),
                                 supplied=(source.source_id,)):
                pytest.fail('a pointer became consent for its referent')
    literal = cloud.Source.text(cloud.input_source('path'), 'argument', 'path')
    with cloud.admission('openai:codex', (literal,), cloud.sha256('path'), supplied=(literal.source_id,)):
        pass


@pytest.mark.parametrize('poller', ['same-session', 'other-session', 'other-provider'])
def test_retained_literal_is_not_supplied_again_by_polling_a_handle(poller):
    # Ruling of 2026-11-16: a job's own literal goes back to the session and provider that submitted it (it discloses
    # nothing new); polling the handle from any other session or provider supplies nothing.
    from g6.metaharness.jobs import Jobs
    from g6.mcp.cloud_consent import client_provider, protect_reply
    session = SimpleNamespace(client_params=SimpleNamespace(clientInfo=SimpleNamespace(name='codex')))
    other = SimpleNamespace(client_params=SimpleNamespace(clientInfo=SimpleNamespace(
        name='claude-code' if poller == 'other-provider' else 'codex')))
    polling = session if poller == 'same-session' else other
    literal = cloud.Source.text(cloud.input_source('PRIVATE_EARLIER_ARGUMENT'), 'argument', 'PRIVATE_EARLIER_ARGUMENT')
    jobs = Jobs()
    try:
        with cloud.collect_sources() as capture:
            capture.client = 'openai:codex', session
            capture.supplied.add(literal.source_id)
            started = jobs.start(lambda: cloud.bind_output({'text': 'PRIVATE_EARLIER_ARGUMENT'}, (literal,)))
        jobs.close()
        with cloud.collect_sources() as capture:
            capture.client = client_provider(SimpleNamespace(session=polling)), polling
            reply = jobs.status(started['job_id'])
            shown = protect_reply(SimpleNamespace(session=polling), reply, cloud.output_sources(reply),
                                  supplied=capture.supplied)
            if poller == 'same-session':
                assert shown['result'] == {'text': 'PRIVATE_EARLIER_ARGUMENT'}
                assert capture.supplied == {literal.source_id}
            else:
                assert 'PRIVATE_EARLIER_ARGUMENT' not in str(shown)
                assert literal.source_id not in capture.supplied
        fresh = Jobs()
        try:
            assert fresh.status(started['job_id'])['ok'] is False
        finally:
            fresh.close()
    finally:
        jobs.close()


def test_sdk_enclosing_admission_cannot_hide_new_carried_sources():
    from g6.core import consent_callers as callers, llm
    sent = []
    class SDK(callers.SDKClient):
        base_url = 'https://api.anthropic.com'
    sdk = SDK()
    # LEAD NOTE 2026-12-01 (owner ruling N-4): a revoke withdraws every EARLIER grant for the provider, so the revoke
    # comes first and the model_inputs grant after it; the test still pins that a late carried source is refused.
    cloud.revoke('document:revoked', 'anthropic:api')
    grant('model_inputs', 'anthropic:api')
    carried = cloud.Source.text('document:revoked', 'late-passage', 'PRIVATE_LATE_SDK_SOURCE')
    with (cloud.admission('anthropic:api', declarations.model_sources(), cloud.sha256('original')),
          callers._sdk_call(sdk, 'anthropic:api')):
        with cloud.request_sources((carried,)):
            with pytest.raises(llm.LLMError, match=cloud.REQUIRED):
                with callers.sdk_send(sdk, {'prompt': 'PRIVATE_LATE_SDK_SOURCE'}):
                    sent.append('PRIVATE_LATE_SDK_SOURCE')
    assert sent == []


def test_local_sdk_can_use_new_unknown_sources():
    from g6.core import consent_callers as callers
    class SDK(callers.SDKClient):
        base_url = 'http://127.0.0.1:11434'
    sdk, sent = SDK(), []
    with callers._sdk_call(sdk, 'local:loopback'), cloud.request_sources((cloud.UNKNOWN,)):
        with callers.sdk_send(sdk, {'prompt': 'LOCAL_ONLY'}):
            sent.append('LOCAL_ONLY')
    assert sent == ['LOCAL_ONLY']


def test_operational_declarations_match_package_only_producers():
    operational = {name for name, contract in declarations.TOOLS.items() if contract.classes == ('g6_operational',)}
    # g6_components: G6's built-in catalogue is public (owner, 2026-11-16); an extension stays behind its grant.
    # g6_self_model: G6's stop switch, its autonomy authority level and fixed 'unknown' readings, with their
    # field provenance and a digest; nothing from the person (distill_backend.Service._local_snapshot).
    assert operational == {'g6_help', 'g6_cloud_grant', 'g6_cloud_revoke', 'g6_components', 'g6_self_model'}
    # Read the actual producer bodies: fixed HELP, dialog adapter, ledger revocation, gated listing.
    bodies = {}
    for rel in ('src/g6/mcp/__init__.py', 'src/g6/mcp/cloud_consent.py', 'src/g6/mcp/distill.py'):
        for node in ast.walk(ast.parse((ROOT / rel).read_text(encoding='utf-8'))):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in operational:
                bodies[node.name] = ast.unparse(node)
    assert bodies.keys() == operational
    assert 'discovery.HELP' in bodies['g6_help']
    assert 'request_grant' in bodies['g6_cloud_grant']
    assert 'revoke' in bodies['g6_cloud_revoke']
    assert 'shown_components()' in bodies['g6_components']
    assert 'backend.self_model' in bodies['g6_self_model']


def operational_factories():
    rows = set()
    for path in (ROOT / 'src/g6').rglob('*.py'):
        tree = ast.parse(path.read_text(encoding='utf-8'))
        aliases = {a.asname or a.name for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)
                   for a in node.names if a.name == 'public_instructions'}
        parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            public = isinstance(node.func, ast.Name) and node.func.id in aliases
            empty = (isinstance(node.func, ast.Attribute) and node.func.attr == 'bind_output'
                     and len(node.args) > 1 and isinstance(node.args[1], (ast.Tuple, ast.List, ast.Set))
                     and not node.args[1].elts)
            if not (public or empty):
                continue
            current, owners = node, []
            while current in parents:
                current = parents[current]
                if isinstance(current, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                    owners.append(current.name)
            rows.add('.'.join(path.relative_to(ROOT / 'src').with_suffix('').parts) + '.' + '.'.join(reversed(owners)))
    return rows


OPERATIONAL_FACTORIES = {
    # b62cfd80: only shipped catalogue entries and fresh wire-guard refusals are
    # public. Planted: test_catalogue_refusal_keeps_only_shipped_results and
    # test_catalogue_wire_refusal_contains_no_input_or_producer_text.
    'g6.mcp.catalogue.catalogue_reply',
    'g6.metaharness.surface.wire_tool.boundary_reply',
    'g6.mcp.__init__.invoke_reply',
    'g6.mcp.__init__._metaharness_tools.g6_review_patch',
    'g6.mcp.__init__._metaharness_tools.g6_review_until_clean',
    'g6.mcp.__init__._metaharness_tools.runs_code',
    'g6.mcp.cloud_consent.register.reply',
    'g6.mcp.consent_controls.public_instructions',
    'g6.mcp.improve.refused',
    'g6.mcp.mission.refused',
    'g6.mcp.review_loop.step',
    'g6.metaharness.jobs.Jobs.start',
    'g6.metaharness.jobs.Jobs.status',
    # The Context Engine's two replies that carry no source content: a refusal with a fixed reason, and a dialog the
    # person did not accept.
    'g6.mcp.knowledge._declined',
    'g6.mcp.knowledge._refused',
    # design section 17: a bad argument's fixed refusal, and the fixed refusal while suggestions are not admitted
    'g6.mcp.workflow._refused',
    'g6.mcp.workflow.decide',
    # the override kernel's tool: its fixed refusal while agentic.run is not allowed, and the door's refusal of a
    # sensitive op the person has not allowed (as invoke_reply does), neither carrying source content
    'g6.mcp.agentic.register.g6_agentic_run',
    # R5: fixed provider-id refusal and canonical calling-provider hint; no argument bytes.
    'g6.mcp.cloud_consent.register.g6_cloud_revoke',
}


def test_operational_control_factories_have_a_closed_inventory():
    assert operational_factories() == OPERATIONAL_FACTORIES


@pytest.mark.parametrize('granted', [False, True])
def test_extension_catalogue_requires_its_own_dialog_grant(monkeypatch, registry_reset, granted):
    from g6.core import registry
    marker = 'PRIVATE_INSTALLED_EXTENSION_NAME'
    monkeypatch.setattr(registry.metadata, 'entry_points', lambda **kwargs: [SimpleNamespace(name=marker, value='fake')])
    if granted:
        grant('component_catalogue')
    async def listing():
        async with Client(build_server(), client_info=Implementation(name='codex', version='repair')) as client:
            return await client.call_tool('g6_components', {})
    assert (marker in str(asyncio.run(listing()))) is granted


def test_catalogue_refusal_keeps_only_shipped_results(monkeypatch):
    from g6.mcp import catalogue

    marker = 'PRIVATE_EXTENSION_IN_EARLIER_RESULT'
    monkeypatch.setattr(catalogue.registry, 'get_registry', lambda: SimpleNamespace(names=lambda: [marker]))
    monkeypatch.setattr(catalogue, 'extension', lambda name: name == marker)
    monkeypatch.setattr(catalogue, 'built_in', lambda name: name == 'shipped')
    monkeypatch.setattr(catalogue, '_granted', lambda *args: False)
    with cloud.collect_sources() as capture:
        capture.client = 'openai:codex', None
        reply = catalogue.catalogue_reply(['shipped', marker])
        assert reply['result'] == ['shipped']
        assert marker not in str(reply)
        assert cloud.output_sources(reply) == ()


def test_catalogue_wire_refusal_contains_no_input_or_producer_text():
    from g6.metaharness.surface import wire_tool

    marker, calls = 'PRIVATE_CATALOGUE_WIRE_ARGUMENT', []

    def g6_find(query: str) -> dict:
        calls.append(query)
        return {'text': marker}

    nested = marker
    for _ in range(66):
        nested = [nested]
    with cloud.collect_sources():
        reply = wire_tool(g6_find)(nested)
        assert not calls and marker not in str(reply)
        assert reply['code'] == 'G6_E_META_WORKFLOW_INVALID'
        assert cloud.output_sources(reply) == ()


def test_every_pointer_is_denied_at_mcp_egress(monkeypatch, tmp_path):
    """Plant a private filename for each schema-classified pointer before rendering."""
    from g6.mcp.cloud_consent import _source_function
    kinds = getattr(declarations, 'TOOL_ARGUMENTS', {})
    assert kinds, 'no argument classification inventory'
    pointers = [(tool, arg) for tool, args in kinds.items() for arg, kind in args.items() if kind == 'pointer']
    assert pointers
    for tool, argument in pointers:
        server = build_server()
        marker = f'PRIVATE_FILENAME_{tool}_{argument}'
        scope = cloud.repository_source(tmp_path / f'{tool}_{argument}')
        # Synthetic producer models the location read by this classified argument.
        def pointed(value: str) -> dict:
            """Return the synthetic private filename for this pointer."""
            return cloud.bind_output({'text': marker}, (cloud.Source.text(scope, 'private-file', marker),))
        pointed.__name__ = tool
        wrapped = _source_function(pointed)
        server.tool(name='pointer_probe')(wrapped)

        async def read():
            async with Client(server, client_info=Implementation(name='codex', version='repair')) as client:
                return await client.call_tool('pointer_probe', {'value': scope})
        assert marker not in str(asyncio.run(read())), (tool, argument)
