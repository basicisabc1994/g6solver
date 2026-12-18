"""Adversarial review 2. Production is loaded from run.py's named git archive."""
import hashlib
import json
from pathlib import Path

import pytest

from g6.harness import verification_search as vs
from g6.workforce import repo_tests
from bootstrap import collect
from support import prepare, row


def paired(monkeypatch, root, trees, *, source=None, roots=(), named=True):
    value = row()
    if not named:
        value['check']['test'] = ''
        value['node'] = value['check']['file']
    if source is not None:
        value['check']['source'] = source
        value['check']['sha256'] = hashlib.sha256(source.encode()).hexdigest()
    change, checks, origins, placed, node = prepare(trees[False], value)
    change.sources = ['calc.py']
    records = {}

    def run(*args, at_base, **kwargs):
        tree = trees[at_base]
        file = tree / node.partition('::')[0]
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(checks[0].source, encoding='utf-8')
        ran = collect(tree, node, root / ('record-base' if at_base else 'record-patch'), roots=roots)
        records[at_base] = ran
        return ran

    monkeypatch.setattr(vs, '_run_check', run)
    done = vs.search(change, checks, placed, deadline=vs._clock() + 60,
                     artifact='d' * 64, origins=origins, roots=roots)
    assert set(records) == {True, False}
    (root / 'search.json').write_text(json.dumps({'activities': done.activities,
        'outcomes': len(done.outcomes), 'defects': done.defects}, indent=2), encoding='utf-8')
    return done, records


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8')


@pytest.mark.parametrize('mode', ['conftest-priority', 'test-folder-priority', 'namespace-vs-installed',
                                'empty-namespace-namesake'])
def test_real_shadowed_missing_dependency_is_not_stale(monkeypatch, tmp_path, mode):
    """An actually absent installed submodule cannot be owned by a local complete namesake."""
    external = tmp_path / 'site-packages'
    write(external / 'dependency/__init__.py', '# installed dependency, no optional submodule\n')
    trees = {}
    for side, name in ((True, 'base'), (False, 'patch')):
        tree = tmp_path / name
        tree.mkdir()
        trees[side] = tree
        write(tree / 'calc.py', 'import dependency.optional\n\ndef added():\n    return 1\n')
        if mode == 'empty-namespace-namesake':
            (tree / 'dependency/optional').mkdir(parents=True)
        else:
            write(tree / 'dependency/optional.py', "raise AssertionError('the namesake must not execute')\n")
        if mode not in ('namespace-vs-installed', 'empty-namespace-namesake'):
            write(tree / 'dependency/__init__.py', '# unrelated local complete namesake\n')
        if mode == 'conftest-priority':
            write(tree / 'conftest.py', 'import sys\nsys.path.insert(0, ' + repr(str(external)) + ')\n')
        elif mode == 'test-folder-priority':
            # Pytest prepends the directory containing an unpackaged test.
            write(tree / 'tests/dependency/__init__.py', '# test helper shadows repository package\n')
            write(tree / 'tests/conftest.py', 'import dependency\n')
        else:
            # A regular installed package defeats the repository namespace portion,
            # even with the repository at the FRONT of sys.path.
            write(tree / 'conftest.py', 'import site\nsite.addsitedir(' + repr(str(external)) + ')\n')
    value_source = None
    if mode == 'test-folder-priority':
        # Retained placement must stay in tests/ for pytest's actual insertion.
        original_prepare = prepare
        def in_tests(root, value):
            value['check']['file'] = 'tests/test_added.py'
            value['node'] = 'tests/test_added.py' + ('::test_added' if value['check']['test'] else '')
            return original_prepare(root, value)
        monkeypatch.setitem(paired.__globals__, 'prepare', in_tests)
    done, records = paired(monkeypatch, tmp_path, trees, source=value_source, named=False)
    for ran in records.values():
        assert ran['missing_modules'] == ['dependency.optional'], ran
        if mode == 'test-folder-priority':
            assert ran['loaded_inside']['dependency'] == 'tests/dependency/__init__.py'
        else:
            assert Path(ran['loaded_outside']['dependency']) == external / 'dependency/__init__.py'
        assert repo_tests.read_report(ran).valid, ran
    [activity] = done.activities
    assert (activity['result'], len(done.outcomes)) == ('check_error', 1), activity
    assert not done.defects
    assert 'dependency.optional' in activity['detail']


@pytest.mark.parametrize('named', [False, True], ids=['whole-file', 'named-test'])
@pytest.mark.parametrize('base,patch,expected', [
    ('owned', 'owned', 'stale'), ('owned', 'environment', 'check_error'),
    ('environment', 'owned', 'check_error'), ('owned', 'pass', 'not_refuted'),
    ('pass', 'owned', 'counterexample'), ('owned', 'assertion', 'fails_on_base_too'),
    ('assertion', 'owned', 'fails_on_base_too')])
def test_real_two_tree_noncollection_outcomes(monkeypatch, tmp_path, base, patch, expected, named):
    # test_added exists on BOTH trees. An import failure prevents its collection;
    # this is distinct from the known missing-named-selector limit.
    trees = {}
    for side, name, kind in ((True, 'base', base), (False, 'patch', patch)):
        tree = tmp_path / name
        tree.mkdir()
        trees[side] = tree
        content = {'owned': 'def existing():\n    return 1\n',
                   'environment': 'import uninstalled_review_dependency\n',
                   'pass': 'def added():\n    return 1\n',
                   'assertion': 'def added():\n    return 0\n'}[kind]
        write(tree / 'calc.py', content)
    done, records = paired(monkeypatch, tmp_path, trees, named=named)
    for side, kind in ((True, base), (False, patch)):
        assert records[side]['verdict'] == {'owned': 'failed', 'environment': 'collection_error',
                                            'pass': 'passed', 'assertion': 'failed'}[kind]
    [activity] = done.activities
    assert (activity['result'], len(done.outcomes), len(done.defects)) == (
        expected, 0 if expected == 'stale' else 1, 1 if expected == 'counterexample' else 0), activity


def test_native_runner_repository_noncollection(tmp_path):
    tree = tmp_path / 'native'
    tree.mkdir()
    (tree / 'calc.py').write_text('def existing():\n    return 1\n', encoding='utf-8')
    (tree / 'test_added.py').write_text('from calc import added\n\ndef test_added():\n    pass\n', encoding='utf-8')
    ran = repo_tests._run(tree, ['test_added.py::test_added'], roots=(), timeout_s=20, network=False,
                          copied=True, scratch_dir=tmp_path)
    assert ran['verdict'] == 'failed', ran


@pytest.mark.parametrize('layout', ['package', 'namespace'])
def test_resolution_does_not_execute_package_code(tmp_path, layout):
    marker = tmp_path / 'executed.txt'
    if layout == 'package':
        write(tmp_path / 'ownership_pkg/__init__.py',
              'from pathlib import Path\nPath(' + repr(str(marker)) + ").write_text('executed')\n")
    write(tmp_path / 'ownership_pkg/child.py',
          'from pathlib import Path\nPath(' + repr(str(marker)) + ").write_text('executed')\n")
    assert repo_tests._module_here('ownership_pkg.child', (tmp_path,))
    assert not marker.exists()


@pytest.mark.parametrize('dependency', ['stdlib', 'editable-pth', 'split-namespace'])
def test_real_external_origin_stays_environment(monkeypatch, tmp_path, dependency):
    external = tmp_path / 'site-packages'
    external.mkdir()
    checkout = tmp_path / 'original-checkout'
    checkout.mkdir()
    if dependency == 'editable-pth':
        write(checkout / 'external_dep.py', '# editable module from the original checkout\n')
        write(external / 'editable.pth', str(checkout) + '\n')
    if dependency == 'split-namespace':
        write(external / 'external_dep/part.py', '# installed namespace portion\n')
    trees = {}
    for side, name in ((True, 'base'), (False, 'patch')):
        tree = tmp_path / name
        tree.mkdir()
        trees[side] = tree
        if dependency == 'stdlib':
            write(tree / 'calc.py', 'from json import unavailable_review_symbol\n')
            write(tree / 'json.py', '# namesake cannot outrank the actual stdlib origin\n')
        else:
            write(tree / 'conftest.py', 'import site\nsite.addsitedir(' + repr(str(external)) + ')\n')
            if dependency == 'split-namespace':
                write(tree / 'external_dep/local_part.py', '# repository namespace portion\n')
                write(tree / 'calc.py', 'from external_dep.part import unavailable_review_symbol\n')
            else:
                write(tree / 'calc.py', 'from external_dep import unavailable_review_symbol\n')
    done, records = paired(monkeypatch, tmp_path, trees, named=False)
    assert all(r['verdict'] == 'collection_error' for r in records.values())
    assert all(repo_tests.read_report(r).valid for r in records.values())
    assert (done.activities[0]['result'], len(done.outcomes), len(done.defects)) == ('check_error', 1, 0)
