"""All producers of shared completion files, including hook re-arming, are covered."""
from dataclasses import asdict
import json

import pytest

from g6.core import cloud_consent as cloud
from g6.harness import completion_hook as hook, completion_loop as loop


@pytest.mark.parametrize('field', ['task', 'base', 'repo'])
def test_hook_task_reader_cannot_reuse_replaced_task_fields(tmp_path, monkeypatch, field):
    reader = getattr(hook, '_task', None)
    assert reader is not None, 'the hook has an unchecked independent task reader'
    monkeypatch.setattr(hook, '_here', lambda *a: (tmp_path, 'base'))
    hook._record(tmp_path, str(tmp_path), 'task')
    data = json.loads((tmp_path / 'task.json').read_text(encoding='utf-8'))
    data[field] = 'PRIVATE_CHANGED_TASK'
    (tmp_path / 'task.json').write_text(json.dumps(data), encoding='utf-8')
    with cloud.collect_sources() as capture:
        with pytest.raises(ValueError, match=cloud.REQUIRED):
            reader(tmp_path)
        assert cloud.UNKNOWN in capture.sources


@pytest.mark.parametrize('unknown', [False, True], ids=['known-origin', 'unknown-origin'])
def test_hook_rearm_preserves_retained_origins_and_pins_both_files(tmp_path, monkeypatch, unknown):
    source = cloud.UNKNOWN if unknown else cloud.Source.text('private', 'old-result', 'PRIVATE_OLD_RESULT')
    state = {'done': True, 'reviews': [{'patch': 'old-patch'}], 'consent_sources': [asdict(source)]}
    monkeypatch.setattr(hook, 'folder', lambda name: tmp_path / name.replace(':', '_'))
    monkeypatch.setattr(hook, '_here', lambda *a: (tmp_path, 'base'))
    asked = {'repo': str(tmp_path), 'task': 'old task', 'base': 'base'}
    hook.folder('session').mkdir()
    hook.current('session', {**asked, 'run': 1}).mkdir()
    hook._again({'session_id': 'session', 'cwd': str(tmp_path)}, asked, state, 'new task')
    session = hook.folder('session')
    task = session / 'task.json'
    assert task.with_suffix('.sha256').is_file(), 'hook task updates have no completion digest'
    saved_task = hook._task(session)
    run = hook.current('session', saved_task)
    assert (run / 'state.sha256').is_file(), 'hook state resets have no completion digest'
    saved = loop._load(run)
    assert source in loop.source_refs(saved), 're-arming dropped the old run origin'


def test_every_literal_completion_file_producer_is_in_the_inventory():
    import ast
    from pathlib import Path
    root = Path(cloud.__file__).resolve().parents[1]
    found = {}
    for path in root.rglob('*.py'):
        tree = ast.parse(path.read_text(encoding='utf-8'))
        names = {node.value for node in ast.walk(tree) if isinstance(node, ast.Constant)
                 and isinstance(node.value, str) and node.value in ('task.json', 'state.json', 'report.md')}
        if names:
            found[path.relative_to(root).as_posix()] = names
    # LEAD NOTE 2026-12-06: bc07b0fe the Stop hook asks only whether the run's state.json exists before it adds
    # the consent notice (completion_hook.py `(run / "state.json").is_file()`); it reads and writes none of it.
    assert found == {'harness/completion_hook.py': {'task.json', 'state.json'},
                     'harness/completion_loop.py': {'state.json', 'report.md'},
                     # completion_record's writer takes a Path; completion_loop
                     # owns the literal projection names and passes them to it.
                     # The Codex adapter names the shared report path in systemMessage; it writes and reads no report.
                     'harness/codex_hooks.py': {'report.md'},
                     # Native Stop continuation snapshots the typed state and
                     # restores those same bytes if decision publication fails.
                     'harness/control.py': {'state.json'},
                     'mcp/review_loop.py': {'task.json'},
                     'integrations/hat_orchestrator/state.py': {'state.json'},
                     # 018b67b (section 17 S2): ``_report_ref`` writes nothing and reads report.md only to put its
                     # sha256 in a workflow record reference; none of the report's text leaves it.
                     'harness/workflow/adapters.py': {'report.md'},
                     # 61e71811: self-rectification intake reads the reports of G6's own review loops
                     # (review-*/.review/report.md) for their findings; it writes no completion file.
                     'distill/findings.py': {'report.md'},
                     # LEAD NOTE 2026-12-04 (rc-0.4.0 merge of #66): the model-free probes write their own report.md
                     # under <session>/model_free_probes/<artifact>/, contained in the session and pinned by a sha256
                     # receipt; it is not the loop's shared report.md, which completion_loop.py still owns.
                     'harness/model_free_probes.py': {'report.md'}}
