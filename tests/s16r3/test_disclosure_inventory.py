"""Inventory receipt consumers from producer code, including persistent readers."""
import ast
from pathlib import Path

from g6.core import cloud_consent as cloud


def receipt_consumers(paths):
    found = {}
    for path in paths:
        tree = ast.parse(path.read_text(encoding='utf-8'))
        def visit(node, owners=()):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                owners = (*owners, node.name)
            if isinstance(node, ast.Call):
                name = node.func.attr if isinstance(node.func, ast.Attribute) else (
                    node.func.id if isinstance(node.func, ast.Name) else '')
                if name in ('freeze_output', 'output_sources', 'output_metadata', 'read_retained', 'write_retained',
                            'detached'):
                    found.setdefault(path.name + ':' + '.'.join(owners), set()).add(name)
            for child in ast.iter_child_nodes(node):
                visit(child, owners)
        visit(tree)
    return found


def test_all_receipt_consumers_render_snapshots_and_no_live_receipt_checks_remain(tmp_path):
    root = Path(cloud.__file__).resolve().parents[1]
    found = receipt_consumers(root.rglob('*.py'))
    live = {site: calls for site, calls in found.items() if calls & {'output_sources', 'output_metadata'}}
    assert not live, ('Live receipt checks must be replaced by a checked snapshot', live)
    assert {site for site, calls in found.items() if 'freeze_output' in calls} == {
        'cloud_consent.py:prompt_state', 'completion_loop.py:_read', 'completion_loop.py:_snapshot_probe',
        'jobs.py:Jobs._run',
        # the end-of-task card (f7639fc9) is refreshed on each poll: status freezes the refreshed result once and takes
        # its sources from that checked snapshot, never from a live receipt read
        'jobs.py:Jobs.status',
        # 0b400900 (rc-030): the one guarded freeze of a reply is core's (external_data.freeze_output, which detached
        # calls); the MCP consumers below take their checked snapshot through detached, so they are listed there
        'external_data.py:freeze_output', 'external_data.py:detached'}
    assert {site for site, calls in found.items() if 'detached' in calls} == {
        'cloud_consent.py:_source_function.invoke', 'cloud_consent.py:protect_reply',
        'consent_controls.py:host_controls', 'mission.py:reply', 'review_loop.py:step', 'review_reply.py:finish',
        # the workflow record's note and view (mcp/workflow.py), converted from live receipt checks to a checked
        # snapshot as 54ddcb9 converted consent_controls.host_controls: each freezes the reply once and edits a detached copy
        'workflow.py:_noted', 'workflow.py:attach',
        # the end-of-task card's poll refresh (f7639fc9): it detaches the finished reply, then adds the card's fields
        'workflow.py:finishing.refresh'}
    assert {site for site, calls in found.items() if 'read_retained' in calls} == {
        # R3: the lane moved the retained-state read into _retained_state and added
        # _same_prompt's checked task read; each successor is inventoried explicitly.
        'completion_loop.py:_retained_state', 'completion_loop.py:read_report', 'review_loop.py:_asked', 'digest.py:read',
        # Round-7 B7: the matching finished-state loader checks the report
        # projection's saved hash before replay can replace that projection.
        'completion_loop.py:_load',
        'completion_hook.py:_task', 'completion_hook.py:_same_prompt',
        # Wave 4: exact-task premortem bytes are admitted only against their completion digest, then their saved
        # source custody is recorded before they become non-normative Stop-review input.
        'premortem_store.py:load'}
    assert {site for site, calls in found.items() if 'write_retained' in calls} == {
        'completion_loop.py:_save', 'review_loop.py:_asked', 'digest.py:write',
        'completion_hook.py:_record',
        # Prompt recovery and completion publication now delegate retained writes to their named owners.
        'completion_hook.py:_recover_join_task', 'completion_record.py:write_retained',
         'probe_custody.py:_publish',
        # Wave 4: operational proposal state, under the writer lock; no answer or confirmed standard is written.
        'premortem_store.py:save'}
    planted = tmp_path / 'new.py'
    planted.write_text('def late(value):\n    refs = alias.output_sources(value)\n    return str(value), refs\n')
    assert receipt_consumers([planted]) == {'new.py:late': {'output_sources'}}


def test_retained_producers_and_handoffs_are_inventoried():
    root = Path(cloud.__file__).resolve().parents[1]
    # The in-memory result stores come from the assignments, not poll names.
    tree = ast.parse((root / 'metaharness/jobs.py').read_text(encoding='utf-8'))
    stores = {target.attr for node in ast.walk(tree) if isinstance(node, ast.Assign)
              and isinstance(node.value, ast.Dict) for target in node.targets
              if isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name) and target.value.id == 'self'}
    # _refreshers (f7639fc9): each finished review job's card refresher, called by status, never a result store
    assert stores == {'_jobs', '_compact', '_provenance', '_refreshers'}
    # All direct disk reads on the MCP surface are either checked retained
    # readers or the repository input in submit; delegated readers are above.
    readers = {}
    for path in (root / 'mcp').glob('*.py'):
        tree = ast.parse(path.read_text(encoding='utf-8'))
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                methods = {n.func.attr for n in ast.walk(node) if isinstance(n, ast.Call)
                           and isinstance(n.func, ast.Attribute) and n.func.attr in ('read_bytes', 'read_text')}
                if methods:
                    readers[path.name + ':' + node.name] = methods
    assert readers == {'review_loop.py:_asked': {'read_text'}, 'mission.py:submit': {'read_bytes'},
                       'mission.py:work': {'read_bytes'},
                       # Merged learning-lane submission previews hash the changed repository bytes
                       # before the dialog; the grant names this exact tree, as submit does.
                       'mission.py:_patch_execution': {'read_bytes'},
                       # Re-derived on the 0.3 integration line, each classified: G6's own saved review reply, read
                       # only when bound to the task (g6_confirm_behaviour declares source:jobs) and its digest check;
                       'behaviour.py:_review_candidates': {'read_bytes'}, 'review_binding.py:matches': {'read_bytes'},
                       # 2026-11-16: the record of a saved review's sources and that reply's bytes it is bound to,
                       # read back by finish; never returned as text, and a record that does not read back is the
                       # storage folder's source (tests/s16r3/test_review_reaches_asker.py);
                       'review_reply.py:carried': {'read_bytes'},
                       # the loop folder's own stop records, which decide a stop and are never returned as text;
                       'improve.py:_stop_before': {'read_bytes'}, 'improve.py:_stop_entry_on_record': {'read_bytes'},
                       # G6's installed program text (its servers, skills and guidance), which holds no person's data.
                       'registrations.py:server_sources': {'read_text'}, 'registrations.py:guidance': {'read_text'},
                       'registrations.py:inputs': {'read_text'},
                       # db20c4f (section 14): the names in G6's own package .py files under each component a routed
                       # skill file names (paths from G6's own routing table), also G6's installed program text.
                       'registrations.py:identifiers': {'read_text'},
                       # eb0e46e8: the checked-in list of the components G6 ships (mcp/built_in.json), read to tell a
                       # built-in from an extension, and by its --check; G6's installed program data too.
                       'catalogue.py:shipped': {'read_text'}, 'catalogue.py:main': {'read_text'},
                       # rc-030 fix pass 2: the selector corpus's writer moved here from g6.skills.corpus (core imports
                       # no g6.mcp): the using-g6 skill's own files (_routes), G6's own component source, parsed for
                       # its imports (_confines), and the checked-in corpus.json its --check compares (main). Run by a
                       # maintainer when G6 is built, never by a tool; G6's installed program text, as above.
                       'corpus_build.py:_routes': {'read_text'}, 'corpus_build.py:_confines': {'read_text'},
                       'corpus_build.py:main': {'read_text'},
                       # f7639fc9: the end-of-task card hashes G6's own adoption lineage (the loop folder's file G6
                       # writes) and G6's repair log, read twice to see they held still; only their digests are kept.
                       'workflow.py:_self_changes': {'read_bytes'},
                       # 1f13bd92: the import graph between G6's own packages, read from G6's installed program text.
                       'distill_backend.py:_relationships': {'read_text'}}
