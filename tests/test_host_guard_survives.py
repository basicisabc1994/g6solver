"""Resetting a test's doubles must immediately restore the host-program guard."""
import ast
import subprocess
from pathlib import Path

import pytest


def unsafe_undos(source):
    tree = ast.parse(source)
    calls = {node for node in ast.walk(tree) if isinstance(node, ast.Call)
             and ast.unparse(node.func) == 'monkeypatch.undo'}
    restored = set()
    for owner in ast.walk(tree):
        # Statement lists retain execution order, including loop and finally bodies.
        for value in vars(owner).values():
            if not isinstance(value, list):
                continue
            for index, node in enumerate(value):
                if not (isinstance(node, ast.Expr) and node.value in calls):
                    continue
                following = value[index + 1] if index + 1 < len(value) else None
                if (isinstance(following, ast.Expr) and isinstance(following.value, ast.Call)
                        and ast.unparse(following.value) == 'restore_host_guard(monkeypatch)'):
                    restored.add(node.value)
    return sorted(node.lineno for node in calls - restored)


def test_monkeypatch_undo_restores_the_host_guard():
    root = Path(__file__).resolve().parents[1]
    paths = subprocess.check_output(
        ['git', 'ls-files', '--cached', '--others', '--exclude-standard', '--',
         'tests/**/*.py', 'tests/*.py'], cwd=root, text=True).splitlines()
    unsafe = [f'{rel}:{line}' for rel in sorted(set(paths))
              for line in unsafe_undos((root / rel).read_text(encoding='utf-8-sig'))]
    assert not unsafe, 'undo removes the autouse host guard: ' + ', '.join(unsafe)


@pytest.mark.parametrize('body, unsafe', [
    ('pass', []),
    ('monkeypatch.undo()', [2]),
    ('monkeypatch.undo(); restore_host_guard(monkeypatch)', []),
    ('monkeypatch.undo(); run(); restore_host_guard(monkeypatch)', [2]),
    ('return monkeypatch.undo()', [2]),
    ('value = monkeypatch.undo()', [2]),
    ('monkeypatch.undo()\ndef later():\n    restore_host_guard(monkeypatch)', [2]),
])
def test_the_scan_requires_immediate_restoration_in_the_same_function(body, unsafe):
    assert unsafe_undos('def example():\n    ' + body) == unsafe
