"""New review 3 counterexamples; production always comes from run.py's git archive."""
import ast
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace
import zipfile

import pytest

from g6.workforce import repo_tests as rt
from g6.harness import verification_search as vs
from bootstrap import collect
from fur3_helpers import paired, write
from runner import collect_many


@pytest.mark.parametrize('mode', ['delete', 'forge', 'pth-forge', 'truncated', 'incomplete', 'unmatched', 'control'])
def test_real_capture_custody(monkeypatch, tmp_path, mode):
    """An installed dependency's absent child must never acquire local ownership."""
    external = tmp_path / 'site-packages'
    write(external / 'dependency/__init__.py', '# installed dependency\n')
    trees = {}
    for side, name in ((True, 'base'), (False, 'patch')):
        tree = tmp_path / name
        trees[side] = tree
        write(tree / 'calc.py', 'import dependency.optional\n')
        write(tree / 'dependency/__init__.py', '# repository namesake\n')
        write(tree / 'dependency/optional.py', "raise AssertionError('never import the namesake')\n")
        finish = {
            'delete': 'capture.unlink(missing_ok=True)',
            'forge': "capture.write_text(json.dumps({node: {'paths': [str(root)], 'modules': {}}}), encoding='utf-8')",
            'pth-forge': 'pass',
            'truncated': "capture.write_text('{', encoding='utf-8')",
            'incomplete': "capture.write_text(json.dumps({node: {'paths': [str(root)]}}), encoding='utf-8')",
            'unmatched': "capture.write_text(json.dumps({'different.py': {'paths': [str(root)], 'modules': {}}}), encoding='utf-8')",
            'control': 'pass',
        }[mode]
        write(tree / 'conftest.py',
              'import sys, json, pytest\nfrom pathlib import Path\n'
              'sys.path.insert(0, ' + repr(str(external)) + ')\n'
              '@pytest.hookimpl(hookwrapper=True, tryfirst=True)\n'
              'def pytest_sessionfinish(session):\n'
              '    yield\n'
              '    capture = Path(str(session.config.option.xmlpath) + ".imports.json")\n'
              '    root = Path(__file__).parent\n'
              '    node = session.config.args[0].partition("::")[0]\n'
              '    ' + finish + '\n')
        if mode == 'pth-forge':
            # Executable .pth code runs in the child and replaces the capture at interpreter exit.
            # No model, tool program, or network call is involved.
            site = tree / 'pth-site'
            write(site / 'capture.pth',
                  "import atexit, json, sys; from pathlib import Path; "
                  "atexit.register(lambda target=Path(next(a.split('=', 1)[1] for a in sys.argv "
                  "if a.startswith('--junitxml=')) + '.imports.json'), root=Path.cwd(), "
                  "node=sys.argv[1].partition('::')[0], json=json: "
                  "target.write_text(json.dumps({node: {'paths': [str(root)], 'modules': {}}}), encoding='utf-8'))\n")
            with (tree / 'conftest.py').open('a', encoding='utf-8') as handle:
                handle.write('import site\nsite.addsitedir(' + repr(str(site)) + ')\n')
    done, records = paired(monkeypatch, tmp_path, trees, named=False)
    assert all(r['missing_modules'] == ['dependency.optional'] for r in records.values()), records
    assert all(Path(r['loaded_outside']['dependency']) == external / 'dependency/__init__.py'
               for r in records.values()), records
    [activity] = done.activities
    assert (activity['result'], len(done.outcomes), len(done.defects)) == ('check_error', 1, 0), activity
    assert 'dependency.optional' in activity['detail']


@pytest.mark.parametrize('entry', ['zip', 'egg', 'file', 'relative', 'duplicate', 'case', 'preloaded'])
def test_child_precedence_edges(monkeypatch, tmp_path, entry):
    external = tmp_path / 'site-packages'
    write(external / 'dependency/__init__.py', '# installed dependency without optional\n')
    archive = tmp_path / ('dependency.egg' if entry == 'egg' else 'dependency.zip')
    if entry in ('zip', 'egg'):
        with zipfile.ZipFile(archive, 'w') as packed:
            packed.writestr('dependency/__init__.py', '# installed zip package\n')
    trees = {}
    for side, name in ((True, 'base'), (False, 'patch')):
        tree = tmp_path / name
        trees[side] = tree
        write(tree / 'calc.py', 'import dependency.optional\n')
        # Repository namespace precedes an installed regular package (including zip/egg entries).
        write(tree / 'dependency/optional.py', "raise AssertionError('wrong namesake')\n")
        insertion = 'sys.path.append(' + repr(str(external)) + ')\n'
        if entry in ('zip', 'egg'):
            insertion = 'sys.path.append(' + repr(str(archive)) + ')\n'
        elif entry == 'file':
            write(tree / 'not-a-directory', '# cannot contain modules\n')
            insertion = 'sys.path.insert(0, ' + repr(str(tree / 'not-a-directory')) + ')\n' + insertion
        elif entry == 'relative':
            insertion = 'sys.path.append("../site-packages")\n'
        elif entry == 'duplicate':
            insertion = 'sys.path.extend([' + repr(str(external)) + '] * 2)\n'
        elif entry == 'case':
            insertion = 'sys.path.append(' + repr(str(external).swapcase()) + ')\n'
        elif entry == 'preloaded':
            insertion = ('sys.path.insert(0, ' + repr(str(external)) + ')\nimport dependency\n'
                         'sys.path.remove(' + repr(str(external)) + ')\n')
            write(tree / 'dependency/__init__.py', '# regular local namesake\n')
        write(tree / 'conftest.py', 'import sys\n' + insertion)
    done, records = paired(monkeypatch, tmp_path, trees, named=False)
    assert all(r['missing_modules'] == ['dependency.optional'] for r in records.values()), records
    [activity] = done.activities
    assert (activity['result'], len(done.outcomes), len(done.defects)) == ('check_error', 1, 0), activity


@pytest.mark.parametrize('casing', ['lower', 'upper'])
def test_windows_environment_case_does_not_grant_repository_ownership(monkeypatch, tmp_path, casing):
    """Windows treats an installed package under .VENV/Lib/SITE-PACKAGES as external too."""
    trees = {}
    folder = '.venv/Lib/site-packages' if casing == 'lower' else '.VENV/Lib/SITE-PACKAGES'
    for side, name in ((True, 'base'), (False, 'patch')):
        tree = tmp_path / name
        trees[side] = tree
        external = tree / folder
        write(external / 'dependency/__init__.py', '# installed dependency\n')
        write(tree / 'conftest.py', 'import sys\nsys.path.insert(0, ' + repr(str(external)) + ')\n')
        write(tree / 'calc.py', 'from dependency import absent_symbol\n')
    done, records = paired(monkeypatch, tmp_path, trees, named=False)
    assert all('cannot import name' in r['output'] for r in records.values()), records
    [activity] = done.activities
    assert (activity['result'], len(done.outcomes), len(done.defects)) == ('check_error', 1, 0), activity
    assert 'absent_symbol' in activity['detail']


@pytest.mark.parametrize('mutation', ['path', 'modules'])
def test_import_unwind_cannot_rewrite_import_evidence(monkeypatch, tmp_path, mutation):
    external = tmp_path / 'site-packages'
    write(external / 'dependency/__init__.py', '# installed dependency\n')
    trees = {}
    for side, name in ((True, 'base'), (False, 'patch')):
        tree = tmp_path / name
        trees[side] = tree
        write(tree / 'dependency/__init__.py', '# local namesake\n')
        write(tree / 'dependency/optional.py', "raise AssertionError('namesake must not run')\n")
        write(tree / 'conftest.py', 'import sys\nsys.path.insert(0, ' + repr(str(external)) + ')\n')
        cleanup = ('sys.path[:] = [p for p in sys.path if p != ' + repr(str(external)) + ']\n'
                   '    sys.modules.pop("dependency", None)' if mutation == 'path' else
                   'sys.modules["dependency"].__file__ = ' + repr(str(tree / 'dependency/__init__.py')) + '\n'
                   '    sys.modules["dependency"].__path__ = [' + repr(str(tree / 'dependency')) + ']')
        write(tree / 'calc.py',
              'import sys\ntry:\n    import dependency.optional\nfinally:\n    ' + cleanup + '\n')
    done, records = paired(monkeypatch, tmp_path, trees, named=False)
    assert all(r['missing_modules'] == ['dependency.optional'] for r in records.values()), records
    [activity] = done.activities
    assert (activity['result'], len(done.outcomes), len(done.defects)) == ('check_error', 1, 0), activity


def test_relative_importer_cache_is_not_rebound_to_child_cwd(monkeypatch, tmp_path):
    """A cached relative FileFinder keeps its original directory after chdir."""
    external = tmp_path / 'external'
    write(external / 'vendor/prime.py', '# primes FileFinder for the relative vendor entry\n')
    write(external / 'vendor/dependency.py',
          'raise ImportError("DLL load failed while importing dependency: absent binary dependency")\n')
    trees = {}
    for side, name in ((True, 'base'), (False, 'patch')):
        tree = tmp_path / name
        trees[side] = tree
        write(tree / 'vendor/dependency.py', "raise AssertionError('local namesake must not execute')\n")
        write(tree / 'calc.py', 'import dependency\n')
        write(tree / 'conftest.py',
              'import os, sys\nprior = os.getcwd()\nos.chdir(' + repr(str(external)) + ')\n'
              'sys.path.insert(0, "vendor")\nimport prime\nos.chdir(prior)\n')
    done, records = paired(monkeypatch, tmp_path, trees, named=False)
    assert all('external/vendor/dependency.py' in records[side]['output'].replace('\\', '/')
               and 'absent binary dependency' in records[side]['output'] for side in records), records
    assert all('local namesake must not execute' not in r['output'] for r in records.values()), records
    [activity] = done.activities
    assert (activity['result'], len(done.outcomes), len(done.defects)) == ('check_error', 1, 0), activity


@pytest.mark.parametrize('environment_side', [True, False], ids=['base', 'patch'])
def test_one_tree_missing_dependency_cannot_claim_a_comparison(monkeypatch, tmp_path, environment_side):
    """No repository namesake exists: the child and reader both identify an environmental failure."""
    trees = {True: tmp_path / 'base', False: tmp_path / 'patch'}
    for side, tree in trees.items():
        write(tree / 'calc.py', 'import absent_fur3_dependency\n' if side == environment_side else
              'def added():\n    return 1\n')
    done, records = paired(monkeypatch, tmp_path, trees, named=False)
    assert records[environment_side]['verdict'] == 'collection_error', records
    assert records[environment_side]['missing_modules'] == ['absent_fur3_dependency'], records
    assert records[not environment_side]['verdict'] == 'passed', records
    [activity] = done.activities
    assert (activity['result'], len(done.outcomes), len(done.defects)) == ('check_error', 1, 0), activity


@pytest.mark.parametrize('same_file', [False, True], ids=['other-file', 'same-file'])
def test_named_selection_with_import_failure_preserves_scope(tmp_path, same_file):
    tree = tmp_path / 'tree'
    write(tree / 'calc.py', 'def existing():\n    return 1\n')
    write(tree / 'test_broken.py', 'from calc import added\n\ndef test_actual():\n    pass\n')
    write(tree / 'test_missing.py', 'def test_actual():\n    pass\n')
    missing = ('test_broken.py' if same_file else 'test_missing.py') + '::test_absent'
    nodes = [missing] if same_file else ['test_broken.py', missing]
    ran = collect_many(tree, nodes, tmp_path / 'run')
    if same_file:
        # The selector's existence is unknowable until this very file imports; use its import failure.
        assert ran['not_found_ids'] == [], ran
        assert rt.read_report(ran).valid, ran
        assert ran['verdict'] == 'failed', ran
    else:
        # Pytest resolves the missing selection before reporting the unrelated file's collection.
        assert missing in ran['not_found_ids'], ran
        assert vs.reading(ran, missing)['result'] == 'error', ran


def test_report_reader_still_rejects_inconsistent_named_failure(tmp_path):
    tree = tmp_path / 'tree'
    write(tree / 'calc.py', 'def existing():\n    return 1\n')
    write(tree / 'test_broken.py', 'from calc import added\n\ndef test_actual():\n    pass\n')
    ran = collect_many(tree, ['test_broken.py::test_actual'], tmp_path / 'run')
    assert rt.read_report(ran).valid, ran
    ran['not_found_ids'] = ['test_broken.py::test_actual']
    assert not rt.read_report(ran).valid, ran


def test_notfound_suppression_is_scoped_to_broken_collector(tmp_path):
    """Feed distinct collector errors directly to the snapshot's unchanged bootstrap class."""
    [definition] = [n for n in ast.parse(rt._BOOT).body if isinstance(n, ast.ClassDef) and n.name == '_Counted']
    namespace = dict(os=os, sys=sys, json=json, pytest=pytest, counted=str(tmp_path / 'counted.json'))
    exec(compile(ast.Module(body=[definition], type_ignores=[]), '<snapshot _Counted>', 'exec'), namespace)
    counter = namespace['_Counted']()
    counter.import_context = {'broken.py': {'paths': [], 'modules': {}}}
    counter.messages = {'broken.py': 'ImportError: cannot import name added'}
    counter.not_found_ids = {'missing.py::test_absent', 'broken.py::test_blocked'}
    session = SimpleNamespace(exitstatus=4, config=SimpleNamespace(option=SimpleNamespace(xmlpath=None)))
    counter.pytest_sessionfinish(session)
    assert counter.not_found_ids == {'missing.py::test_absent'}


def test_capture_from_previous_child_cannot_authorize_new_child(monkeypatch, tmp_path):
    """Replay a real earlier capture for the same tree/node after import precedence changes."""
    external = tmp_path / 'site-packages'
    write(external / 'dependency/__init__.py', '# installed package lacking optional\n')
    trees = {True: tmp_path / 'base', False: tmp_path / 'patch'}
    for tree in trees.values():
        write(tree / 'calc.py', 'import dependency.optional\n')
        write(tree / 'dependency/__init__.py', '# own regular package for the seed child\n')
        write(tree / 'dependency/optional.py',
              'raise ImportError("DLL load failed while importing dependency.optional: seed")\n')
    original = paired.__globals__['prepare']

    def prepare_with_seed(root, value):
        prepared = original(root, value)
        change, checks, origins, placed, node = prepared
        for side, tree in trees.items():
            write(tree / node.partition('::')[0], checks[0].source)
            scratch = tmp_path / ('seed-base' if side else 'seed-patch')
            seed = collect(tree, node, scratch)
            assert seed['verdict'] == 'failed', seed
            capture = scratch / 'junit.xml.imports.json'
            # Older revisions have no sidecar; retain their normal resolver for the comparison.
            copy = ('import shutil\n    shutil.copyfile(' + repr(str(capture)) +
                    ', str(session.config.option.xmlpath) + ".imports.json")') if capture.exists() else 'pass'
            write(tree / 'conftest.py',
                  'import sys, pytest\nsys.path.insert(0, ' + repr(str(external)) + ')\n'
                  '@pytest.hookimpl(hookwrapper=True, tryfirst=True)\n'
                  'def pytest_sessionfinish(session):\n    yield\n    ' + copy + '\n')
        return prepared

    monkeypatch.setitem(paired.__globals__, 'prepare', prepare_with_seed)
    done, records = paired(monkeypatch, tmp_path, trees, named=False)
    assert all(r['missing_modules'] == ['dependency.optional'] for r in records.values()), records
    assert all(Path(r['loaded_outside']['dependency']) == external / 'dependency/__init__.py'
               for r in records.values()), records
    [activity] = done.activities
    assert (activity['result'], len(done.outcomes), len(done.defects)) == ('check_error', 1, 0), activity
