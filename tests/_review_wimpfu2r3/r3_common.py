"""Shared helpers for review 3 probes (imported by tests and by crash child processes)."""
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


def seed(data=ORIGINAL):
    target = setup._claude_settings()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    return target


def state():
    return Path(os.environ['G6_HOME'])


def allowance():
    return state() / 'allowances' / 'settings.json'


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


def child(code, timeout=30, env=None):
    """Run code in a fresh interpreter with the same isolated environment; return the completed process."""
    return subprocess.run([sys.executable, '-X', 'utf8', '-B', '-c', code], capture_output=True,
                          timeout=timeout, env={**os.environ, **(env or {})})


def strict(data):
    def reject(value):
        raise ValueError('non-strict JSON constant: ' + value)
    return json.loads(data, parse_int=str, parse_float=str, parse_constant=reject)
