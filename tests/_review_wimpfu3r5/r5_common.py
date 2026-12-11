"""Shared helpers for review 5 probes (doors, crash children, layouts)."""
import argparse
from contextlib import ExitStack
import json
import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

from g6.cli import setup

ORIGINAL = b'{"statusLine":{"type":"command","command":"echo original"},"foreign":1.0}'
DOORS = ['install', 'remove', 'recover', 'doctor']


def seed(data=ORIGINAL):
    target = setup._claude_settings()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    return target


def state():
    return Path(os.environ['G6_HOME'])


def allowance():
    return state() / 'allowances' / 'settings.json'


def evidence():
    """Receipt, backup and journal files that remain for this settings directory."""
    folder = state() / 'setup' / 'statusline'
    if not folder.exists():
        return []
    return sorted(p.name for p in folder.iterdir()
                  if p.name.endswith(('.backup.json', '.journal.json'))
                  or (p.suffix == '.json' and not p.name.endswith(('.backup.json', '.journal.json'))))


def install():
    parser = argparse.ArgumentParser()
    setup.add_arguments(parser)
    messages = []
    setup.statusline(parser.parse_args(['--statusline']), lambda _: 'no', messages.append)
    return ' '.join(messages)


def tree(root):
    root = Path(root)
    if not root.exists():
        return {}
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob('*')
            if p.is_file() and p.suffix != '.lock'}


def health():
    from g6.cli import doctor
    from g6.core import keys
    with ExitStack() as stack:
        for name in ('_python', '_package', '_home', '_sqlite', '_keys', '_model',
                     '_isolation', '_names', '_codex_hook', '_patch_review'):
            if hasattr(doctor, name):
                stack.enter_context(patch.object(doctor, name,
                                                 lambda *a, **kw: doctor.Check('fixture', 'ok', 'fixture')))
        for name in ('_extras', '_components'):
            if hasattr(doctor, name):
                stack.enter_context(patch.object(doctor, name, lambda: []))
        stack.enter_context(patch.object(doctor, '_confined_git', lambda: None))
        stack.enter_context(patch.object(keys, 'read', lambda: {}))
        return next(c for c in doctor.run_checks(env={}) if c.name == 'status line')


def run(operation):
    """(ok, diagnostic) for one door: install, remove, recover or doctor."""
    messages = []
    if operation == 'install':
        text = install()
        return 'now wraps' in text or 'already installed' in text, text
    if operation == 'remove':
        ok = setup.remove_statusline(messages.append) == 0
    elif operation == 'doctor':
        check = health()
        return check.status == 'ok', check.detail + ' ' + check.fix
    else:
        ok = setup.recover_statusline(messages.append)
    return ok, ' '.join(messages)


def child(code, timeout=60):
    """Run code in a fresh interpreter with the same isolated environment."""
    return subprocess.run([sys.executable, '-X', 'utf8', '-B', '-c', code], capture_output=True,
                          timeout=timeout, env=dict(os.environ))


CRASH_REMOVE = '''
import os
from pathlib import Path
from g6.cli import setup
target = setup._claude_settings()
ordinary = os.replace
def replace(source, destination):
    if Path(destination) == target:
        os._exit(77)
    return ordinary(source, destination)
os.replace = replace
setup.remove_statusline(lambda _: None)
raise SystemExit(78)
'''


def crash_remove():
    result = child(CRASH_REMOVE)
    assert result.returncode == 77, result.stderr[-2000:]


CRASH_INSTALL = '''
import argparse, os, sys
from pathlib import Path
from g6.cli import setup
cut = sys.argv[1]
target = setup._claude_settings()
record, _ = setup._statusline_record(target)
step, write_json, replace = setup._statusline_step, setup._write_json, os.replace
def crash_step(t, entry, state):
    if cut == 'ready-landed' and state == 'receipt':
        os._exit(77)
    if cut == 'receipt-record' and state == 'installed':
        os._exit(77)
    if cut == 'allowances' and state == 'stage':
        os._exit(77)
    step(t, entry, state)
    if cut == 'receipt-norecord' and state == 'receipt':
        os._exit(77)
def crash_replace(source, destination):
    if cut == 'ready-unlanded' and Path(destination) == target:
        os._exit(77)
    return replace(source, destination)
setup._statusline_step = crash_step
os.replace = crash_replace
parser = argparse.ArgumentParser()
setup.add_arguments(parser)
setup.statusline(parser.parse_args(['--statusline']), lambda _: 'no', print)
raise SystemExit(78)
'''


def crash_install(cut):
    result = subprocess.run([sys.executable, '-X', 'utf8', '-B', '-c', CRASH_INSTALL, cut], capture_output=True,
                            timeout=60, env=dict(os.environ))
    assert result.returncode == 77, (result.stdout + result.stderr)[-2000:]


def journal_state():
    folder = state() / 'setup' / 'statusline'
    found = [p for p in folder.glob('*.journal.json')]
    if not found:
        return None
    return json.loads(found[0].read_bytes())['state']


def strict(data):
    def reject(value):
        raise ValueError('non-strict JSON constant: ' + value)
    return json.loads(data, parse_int=str, parse_float=str, parse_constant=reject)


def deep(depth):
    return b'{"a":' * depth + b'1' + b'}' * depth


def parser_limit():
    low, high = 100, 100000
    while low + 1 < high:
        middle = (low + high) // 2
        try:
            json.loads(deep(middle), object_pairs_hook=dict)
            low = middle
        except RecursionError:
            high = middle
    return low
