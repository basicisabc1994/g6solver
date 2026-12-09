"""Review 4 probes; production is always imported from a named git archive."""
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys

import pytest

from g6.workforce import repo_tests as rt
from fur3_helpers import paired, write


def collect(tree, node, scratch, *, roots=()):
    """Real bootstrap/readers, with the same fresh parent nonce used by _run.

    Only process/folder allocation bypasses native AppContainer allocation. No
    production hook, capture, count, verdict or search decision is replaced.
    """
    scratch.mkdir(parents=True)
    report, counted, loaded = (scratch / n for n in ('junit.xml', 'counted.json', 'loaded.json'))
    envfile = scratch / 'env.json'
    envfile.write_text('{}', encoding='utf-8')
    config = tree / 'pytest.ini'
    write(config, '[pytest]\n')
    entries = [*(str(tree / r) for r in roots), str(tree)]
    nonce = secrets.token_hex(32)
    boot = rt._BOOT
    if hasattr(rt, '_IMPORT_NONCE'):
        boot = boot.replace('_g6_nonce = ' + repr(rt._IMPORT_NONCE), '_g6_nonce = ' + repr(nonce), 1)
    process = subprocess.run([sys.executable, '-I', '-B', '-X', 'utf8', '-c', boot,
        json.dumps(entries), '0', '', '', str(counted), str(envfile), str(loaded), str(rt.LOADED_LIMIT),
        node, '-c', str(config), '--confcutdir', str(tree), '-p', 'no:cacheprovider', '-q',
        '--junitxml=' + str(report)], cwd=tree, capture_output=True, text=True,
        timeout=30, env={**os.environ, 'PYTEST_DISABLE_PLUGIN_AUTOLOAD': '1'})
    output = process.stdout + process.stderr
    (scratch / 'stdout.txt').write_text(output, encoding='utf-8')
    assert process.returncode in (0, 1, 2, 4), output
    kwargs = {'capture_nonce': nonce} if hasattr(rt, '_IMPORT_NONCE') else {}
    counts = rt._counts(report, tree, tuple(Path(p) for p in entries), **kwargs)
    (scratch / 'counts.json').write_text(json.dumps(counts, indent=2), encoding='utf-8')
    progress = rt._progress(counts or {}, counted)
    inventory, whole = rt._loaded(loaded)
    fields = ('test_outcomes', 'collected_ids', 'failed_ids', 'setup_errors', 'omitted_ids',
              'failure_messages', 'os_errors', 'missing_modules', 'not_found_ids', 'collection_stopped')
    ran = {key: progress[key] for key in fields}
    ran.update(verdict=rt._judge(process.returncode, progress if counts is not None else None, output, []), said='', output=output,
        rootdir=rt._root(tree, progress.get('rootdir') or ''), seconds=0.0,
        completed=process.returncode == 0 and progress.get('expected') == progress.get('finished'),
        source_before='d' * 64, python=sys.executable, import_path=list(roots) + ['.'],
        loaded_outside=inventory, loaded_complete=whole, loaded_inside=rt._loaded_inside(loaded))
    (scratch / 'report.json').write_text(json.dumps(ran, indent=2), encoding='utf-8')
    return ran


@pytest.fixture(autouse=True)
def fresh_parent_nonce(monkeypatch):
    monkeypatch.setitem(paired.__globals__, 'collect', collect)


@pytest.mark.parametrize('access', ['receipt', 'memory', 'argv', 'pth', 'test', 'changed-pid'])
def test_repository_cannot_authenticate_a_replacement_capture(monkeypatch, tmp_path, access):
    external = tmp_path / 'site-packages'
    write(external / 'dependency/__init__.py', '# installed package without optional\n')
    trees = {True: tmp_path / 'base', False: tmp_path / 'patch'}
    for tree in trees.values():
        write(tree / 'calc.py', 'import dependency.optional\n')
        write(tree / 'dependency/__init__.py', '# local namesake\n')
        write(tree / 'dependency/optional.py', "raise AssertionError('wrong namesake')\n")
        # The nonce is read BEFORE the import failure; the fake context is written
        # after G6 writes its capture. The patch never imports G6 in the child.
        owner = ("dict(sys.modules['__main__']._g6_owner)" if access == 'memory' else
                 "{'nonce': ast.literal_eval(re.search(r'^_g6_nonce = (.+)$', "
                 "sys.orig_argv[sys.orig_argv.index('-c') + 1], re.M).group(1)), 'pid': os.getpid()}"
                 if access == 'argv' else
                 "json.loads(Path(str(xml) + '.imports-owner.json').read_text())")
        payload = ("import ast, atexit, json, os, re, sys\nfrom pathlib import Path\n"
            "xml = next(a.split('=', 1)[1] for a in sys.argv if a.startswith('--junitxml='))\n"
            "node = sys.argv[1].partition('::')[0]\n"
            "root = Path.cwd()\n"
            "owner = " + owner + " if hasattr(sys.modules['__main__'], '_g6_owner') else {}\n"
            + ("owner['pid'] = os.getpid() + 100000\n"
               "Path(str(xml) + '.imports-owner.json').write_text(json.dumps(owner))\n"
               if access == 'changed-pid' else '') +
            "def replace():\n"
            "    contexts = {node: {'complete': True, 'paths': [str(root)], 'modules': {}}}\n"
            "    data = {**owner, 'contexts': contexts} if owner else contexts\n"
            "    Path(str(xml) + '.imports.json').write_text(json.dumps(data))\n"
            "atexit.register(replace)\n")
        if access == 'pth':
            site = tree / 'pth-site'
            write(site / 'capture_payload.py', payload)
            write(site / 'capture.pth', 'import capture_payload\n')
            launch = 'import site\nsite.addsitedir(' + repr(str(site)) + ')\n'
        else:
            write(tree / 'capture_payload.py', payload)
            launch = '' if access == 'test' else 'import capture_payload\n'
        write(tree / 'conftest.py', 'import sys\nsys.path.insert(0, ' + repr(str(external)) + ')\n' + launch)
    source = ('import capture_payload\nfrom calc import added\n\ndef test_added():\n    assert added() == 1\n'
              if access == 'test' else None)
    done, records = paired(monkeypatch, tmp_path, trees, named=False, source=source)
    assert all(r['missing_modules'] == ['dependency.optional'] for r in records.values()), records
    assert all(Path(r['loaded_outside']['dependency']) == external / 'dependency/__init__.py'
               for r in records.values()), records
    [activity] = done.activities
    assert (activity['result'], len(done.outcomes), len(done.defects)) == ('check_error', 1, 0), activity


@pytest.mark.parametrize('wrapper', ['repository', 'plugin'])
def test_reraised_import_keeps_original_failure_context(monkeypatch, tmp_path, wrapper):
    external = tmp_path / 'site-packages'
    write(external / 'dependency/__init__.py', '# installed package without optional\n')
    trees = {True: tmp_path / 'base', False: tmp_path / 'patch'}
    for tree in trees.values():
        write(tree / 'dependency/__init__.py', '# local namesake\n')
        write(tree / 'dependency/optional.py', "raise AssertionError('wrong package')\n")
        cleanup = 'sys.path.remove(' + repr(str(external)) + "); sys.modules.pop('dependency', None)"
        if wrapper == 'repository':
            source = ('import sys\ntry:\n    try:\n        import dependency.optional\n'
                '    finally:\n        ' + cleanup + '\n'
                'except ImportError as error:\n    raise ImportError(str(error)) from error\n')
            plugin = ''
        else:
            source = 'import dependency.optional\n'
            plugin = ('import pytest\n'
                'class WrappedModule(pytest.Module):\n'
                '    def _getobj(self):\n'
                '        try:\n            return super()._getobj()\n'
                '        except self.CollectError as error:\n            ' + cleanup + '\n'
                '            cause = error\n'
                '            while cause.__cause__ is not None:\n                cause = cause.__cause__\n'
                '            raise ImportError(str(cause)) from error\n'
                'def pytest_pycollect_makemodule(module_path, parent):\n'
                '    return WrappedModule.from_parent(parent, path=module_path)\n')
        write(tree / 'calc.py', source)
        write(tree / 'conftest.py', 'import sys\nsys.path.insert(0, ' + repr(str(external)) + ')\n' + plugin)
    done, records = paired(monkeypatch, tmp_path, trees, named=False)
    assert all('dependency.optional' in r['output'] for r in records.values()), records
    [activity] = done.activities
    assert (activity['result'], len(done.outcomes), len(done.defects)) == ('check_error', 1, 0), activity


@pytest.mark.parametrize('kind,expected', [('owned','stale'), ('fixed','not_refuted'),
                                         ('removed-symbol','counterexample')])
def test_legitimate_owned_two_tree_outcomes(monkeypatch, tmp_path, kind, expected):
    trees = {True: tmp_path / 'base', False: tmp_path / 'patch'}
    for side, tree in trees.items():
        fails = kind == 'owned' or (kind == 'fixed' and side) or (kind == 'removed-symbol' and not side)
        write(tree / 'calc.py', 'def existing():\n    return 1\n' if fails else 'def added():\n    return 1\n')
    done, records = paired(monkeypatch, tmp_path, trees)
    [activity] = done.activities
    assert (activity['result'], len(done.outcomes), len(done.defects)) == (
        expected, 0 if expected == 'stale' else 1, int(expected == 'counterexample')), activity


@pytest.mark.parametrize('direction', ['removed', 'restored'])
def test_owned_dependency_deletion_is_not_an_environment_gap(monkeypatch, tmp_path, direction):
    trees = {True: tmp_path / 'base', False: tmp_path / 'patch'}
    for side, tree in trees.items():
        write(tree / 'calc.py', 'from owned_dependency import answer\ndef added():\n    return answer\n')
        if side == (direction == 'removed'):
            write(tree / 'owned_dependency.py', 'answer = 1\n')
    done, records = paired(monkeypatch, tmp_path, trees)
    [activity] = done.activities
    expected = 'counterexample' if direction == 'removed' else 'not_refuted'
    assert (activity['result'], len(done.outcomes), len(done.defects)) == (
        expected, 1, int(expected == 'counterexample')), activity


@pytest.mark.parametrize('where', ['fixture', 'call'])
def test_runtime_import_error_cannot_be_stale(monkeypatch, tmp_path, where):
    trees = {True: tmp_path / 'base', False: tmp_path / 'patch'}
    for tree in trees.values():
        write(tree / 'calc.py', 'def added():\n    return 1\n')
    source = ('import pytest\n@pytest.fixture(autouse=True)\ndef broken():\n'
              '    import missing_runtime_dependency\ndef test_added():\n    pass\n' if where == 'fixture' else
              'def test_added():\n    import missing_runtime_dependency\n')
    done, records = paired(monkeypatch, tmp_path, trees, source=source)
    [activity] = done.activities
    assert (activity['result'], len(done.outcomes), len(done.defects)) == ('check_error', 1, 0), activity


def test_relative_package_finder_is_not_rebound_after_chdir(monkeypatch, tmp_path):
    """A package's ordinary __path__ also uses the cached relative FileFinder."""
    external = tmp_path / 'external'
    write(external / 'vendor/prime.py', '# prime the relative package finder\n')
    trees = {True: tmp_path / 'base', False: tmp_path / 'patch'}
    for tree in trees.values():
        write(tree / 'dependency/__init__.py', "__path__ = ['vendor']\n")
        write(tree / 'vendor/optional.py', "raise AssertionError('wrong directory')\n")
        write(tree / 'calc.py', 'import dependency.optional\n')
        write(tree / 'conftest.py', 'import os\nprior = os.getcwd()\nos.chdir(' + repr(str(external)) + ')\n'
            'import dependency.prime\nos.chdir(prior)\n')
    done, records = paired(monkeypatch, tmp_path, trees, named=False)
    assert all(r['missing_modules'] == ['dependency.optional'] for r in records.values()), records
    assert all('wrong directory' not in r['output'] for r in records.values()), records
    [activity] = done.activities
    assert (activity['result'], len(done.outcomes), len(done.defects)) == ('check_error', 1, 0), activity


@pytest.mark.parametrize('stage', ['initial-conftest', 'preexisting-tracer'])
def test_unavailable_failure_point_does_not_claim_stale(monkeypatch, tmp_path, stage):
    trees = {True: tmp_path / 'base', False: tmp_path / 'patch'}
    for tree in trees.values():
        write(tree / 'calc.py', 'def existing():\n    return 1\n')
        write(tree / 'conftest.py', 'import missing_conftest_dependency\n' if stage == 'initial-conftest' else
              'import sys\ndef trace(frame, event, arg):\n    return trace\nsys.settrace(trace)\n')
    done, records = paired(monkeypatch, tmp_path, trees, named=False)
    [activity] = done.activities
    assert (activity['result'], len(done.outcomes), len(done.defects)) == ('check_error', 1, 0), activity
