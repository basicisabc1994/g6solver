"""Real process death at transaction commits; all subprocesses have deadlines."""
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from g6.cli import setup
from test_adversarial import health, install, legacy_seed, seed, tree


CHILD = r'''
import os
from pathlib import Path
from g6.cli import setup
from test_adversarial import run
target = setup._claude_settings()
record, _ = setup._statusline_record(target)
backup, journal = setup._statusline_files(target)
cut, edge = os.environ['REVIEW_CUT'].split(':')
ordinary_replace, ordinary_unlink = os.replace, Path.unlink
def die(selected, when):
    if selected and when == edge:
        os._exit(77)
def replace(source, destination):
    path = Path(destination)
    selected = ((cut == 'settings' and path == target)
        or (cut == 'record' and path == record)
        or (cut == 'backup' and path == backup)
        or (cut == 'generation' and path == record.with_suffix('.generation')))
    if path == journal:
        selected |= setup._json_loads(Path(source).read_bytes()).get('state') == cut if hasattr(setup, '_json_loads') else __import__('json').loads(Path(source).read_bytes()).get('state') == cut
    die(selected, 'before')
    result = ordinary_replace(source, destination)
    die(selected, 'after')
    return result
def unlink(path, *a, **kw):
    selected = (cut == 'unlink-record' and path == record) or (cut == 'unlink-journal' and path == journal)
    if os.environ.get('REVIEW_SOURCE'):
        source = Path(os.environ['REVIEW_SOURCE'])
        selected |= (cut == 'unlink-source' and path == source) or (cut == 'unlink-old-backup' and path == source.with_suffix('.backup.json'))
    die(selected, 'before')
    result = ordinary_unlink(path, *a, **kw)
    die(selected, 'after')
    return result
os.replace, Path.unlink = replace, unlink
run(os.environ['REVIEW_OPERATION'])
'''


CUTS = [('install', cut) for cut in ('prepared', 'generation', 'backup', 'allowances', 'stage',
         'ready', 'settings', 'receipt', 'record', 'installed')]
CUTS += [('remove', cut) for cut in ('remove_settings', 'settings', 'remove_receipt', 'unlink-record',
         'remove_backup', 'remove_journal', 'unlink-journal')]
CUTS += [('recover', cut) for cut in ('migrate_receipt', 'generation', 'record', 'migrate_legacy',
         'unlink-source', 'unlink-old-backup', 'installed')]


STAGING = 'tmp/statusline/.g6-settings-'


def durable_evidence(root):
    # Lead note (fu2 review 1 ruling): G6's own leftover staging files,
    # G6_HOME/tmp/statusline/.g6-settings-*, are not ownership evidence and are
    # left out. Every other file under G6_HOME stays asserted unchanged.
    return {name: data for name, data in tree(root).items()
            if not (name.startswith(STAGING) and '/' not in name[len(STAGING):])}


@pytest.mark.parametrize('operation,cut', CUTS)
@pytest.mark.parametrize('edge', ['before', 'after'])
@pytest.mark.parametrize('edit', ['none', 'other', 'status'])
@pytest.mark.parametrize('recovery', ['setup', 'doctor'])
def test_crash_commit_preserves_intervening_save(monkeypatch, operation, cut, edge, edit, recovery):
    target, original = seed()
    source = None
    if operation == 'remove':
        install()
    elif operation == 'recover':
        if not hasattr(setup, '_statusline_migrate_spelling'):
            pytest.skip('base predates spelling migration')
        source = legacy_seed(target, original)
    child = subprocess.run([sys.executable, '-c', CHILD], env={**os.environ,
        'REVIEW_OPERATION': operation, 'REVIEW_CUT': cut + ':' + edge,
        'REVIEW_SOURCE': str(source) if source else ''}, capture_output=True, text=True, timeout=12)
    assert child.returncode == 77, 'cut not reached: ' + child.stdout + child.stderr
    record, _ = setup._statusline_record(target)
    journal = setup._statusline_files(target)[1]
    has_evidence = record.exists() or journal.exists() or (source is not None and source.exists())
    current = json.loads(target.read_bytes())
    if edit == 'other':
        current['savedAfterCrash'] = {'allow': ['Read'], 'color': '\u2603', 'padding': 42}
    elif edit == 'status':
        current['statusLine'] = {'type': 'command', 'command': 'echo saved after crash'}
    target.write_bytes(json.dumps(current).encode())
    saved = target.read_bytes()
    evidence = durable_evidence(Path(os.environ['G6_HOME']))
    messages = []
    if recovery == 'doctor':
        check = health()
        ok, diagnostic = check.status == 'ok', check.detail
    else:
        parser = __import__('argparse').ArgumentParser()
        setup.add_arguments(parser)
        monkeypatch.setattr(setup, 'STEPS', ())
        setup.main(parser.parse_args([]), ask=lambda _: 'no', say=messages.append)
        diagnostic = ' '.join(messages)
        ok = 'G6_E_STATUSLINE_CHANGED' not in diagnostic
    after = json.loads(target.read_bytes())
    assert {k: v for k, v in after.items() if k != 'statusLine'} == {k: v for k, v in current.items() if k != 'statusLine'}
    if edit == 'status':
        assert target.read_bytes() == saved, diagnostic
        # Before the first journal commit, or after final retirement, G6 has
        # no ownership evidence and correctly treats a user command as unowned.
        assert ('G6_E_STATUSLINE_CHANGED' in diagnostic) == bool(has_evidence), diagnostic
        assert ok == (not has_evidence)
        assert durable_evidence(Path(os.environ['G6_HOME'])) == evidence, 'refusal changed durable evidence'
    else:
        assert ok, diagnostic
        assert setup.remove_statusline(messages.append) == 0, messages
        assert json.loads(target.read_bytes()) == {**current, 'statusLine': json.loads(original)['statusLine']}
    assert not list(target.parent.glob('.g6-settings-*')), 'recovery left Claude-directory staging'
