"""Real-child regressions for review-1 identity, rename, node and namespace rulings."""
import inspect
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import textwrap

import pytest

from g6.workforce import repo_tests as rt
from g6.harness import verification_search as vs

NODE = 'test_added.py::test_added'
CASE_INSENSITIVE = pytest.mark.skipif(os.name != 'nt' and sys.platform != 'darwin',
                                      reason='needs a case-insensitive file system')


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode('utf-8'))


def collect(tree, scratch, node=NODE, read_node=None):
    scratch.mkdir(parents=True)
    report, counted, loaded, envfile = (scratch / n for n in ('junit.xml', 'counted.json', 'loaded.json',
                                                              'env.json'))
    envfile.write_text('{}', encoding='utf-8')
    write(tree / 'pytest.ini', '[pytest]\n')
    entries = [str(tree)]
    nonce = secrets.token_hex(32)
    boot = rt._BOOT
    if hasattr(rt, '_IMPORT_NONCE'):
        boot = boot.replace('_g6_nonce = ' + repr(rt._IMPORT_NONCE), '_g6_nonce = ' + repr(nonce), 1)
    bootstrap = scratch / "bootstrap.py"
    bootstrap.write_text(boot, encoding="utf-8")
    process = subprocess.Popen([sys.executable, '-I', '-B', '-X', 'utf8', str(bootstrap),
        json.dumps(entries), '0', '', '', str(counted), str(envfile), str(loaded), str(rt.LOADED_LIMIT),
        node, '-c', str(tree / 'pytest.ini'), '--confcutdir', str(tree), '-q',
        '--junitxml=' + str(report), '--basetemp', str(scratch / 'child-temp')], cwd=tree,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        env={**os.environ, 'PYTEST_DISABLE_PLUGIN_AUTOLOAD': '1'})
    try:
        stdout, stderr = process.communicate(timeout=60)
    except subprocess.TimeoutExpired:
        process.kill()
        process.communicate()
        raise
    output = stdout + stderr
    (scratch / 'stdout.txt').write_text(output, encoding='utf-8')
    assert process.returncode in (0, 1, 2, 4), output
    accepted = inspect.signature(rt._counts).parameters
    kwargs = {}
    if 'capture_nonce' in accepted and hasattr(rt, '_IMPORT_NONCE'):
        kwargs['capture_nonce'] = nonce
    if 'capture_pid' in accepted:
        kwargs['capture_pid'] = process.pid
    counts = rt._counts(report, tree, tuple(Path(p) for p in entries), **kwargs)
    (scratch / 'counts.json').write_text(json.dumps(counts, indent=2), encoding='utf-8')
    assert counts is not None, output
    progress = rt._progress(counts, counted)
    inventory, whole = rt._loaded(loaded)
    fields = ('test_outcomes', 'collected_ids', 'failed_ids', 'setup_errors', 'omitted_ids',
              'failure_messages', 'os_errors', 'missing_modules', 'not_found_ids', 'collection_stopped')
    ran = {key: progress[key] for key in fields}
    for field in ('unresolved_imports', 'import_failure_reason'):
        if field in rt.REPORT_FIELDS:
            ran[field] = counts.get(field) or ([] if field == 'unresolved_imports' else '')
    ran.update(verdict=rt._judge(process.returncode, progress, output, []),
               said='', output=output, rootdir=rt._root(tree, progress.get('rootdir') or ''), seconds=0.0,
               completed=process.returncode == 0 and progress.get('expected') == progress.get('finished'),
               source_before='d' * 64, python=sys.executable, import_path=['.'],
               loaded_outside=inventory, loaded_complete=whole)
    if hasattr(rt, '_loaded_inside'):
        ran['loaded_inside'] = rt._loaded_inside(loaded)
    (scratch / 'ran.json').write_text(json.dumps(ran, indent=2, default=str), encoding='utf-8')
    found = vs.reading(ran, read_node or node)
    (scratch / 'reading.json').write_text(json.dumps(found, indent=2, default=str), encoding='utf-8')
    return found, counts, output, ran


def place(statement, phase):
    if phase == 'collection':
        return statement + '\n\ndef test_added():\n    assert impl.VALUE == 1\n'
    return 'def test_added():\n' + textwrap.indent(statement, '    ') + '    assert impl.VALUE == 1\n'


def pair(tmp_path, base_files, patch_files, test_source, node=NODE, read_node=None):
    readings, runs = {}, {}
    for side, files in (('base', base_files), ('patch', patch_files)):
        tree = tmp_path / side
        for name, text in files.items():
            write(tree / name, text)
        write(tree / 'test_added.py', test_source)
        readings[side], counts, output, runs[side] = collect(tree, tmp_path / ('run-' + side), node, read_node)
    return readings, runs


def produced_pair(tmp_path, monkeypatch, base_files, patch_files, test_source):
    """The real report producer (_run) with only the OS boundary doubled (as tests/_review_w3bfu2r2 does)."""
    from contextlib import contextmanager
    from g6.core import confine
    from g6.harness import patch_review
    scratch = tmp_path / 'scratch'
    scratch.mkdir()

    @contextmanager
    def folder(**kwargs):
        path = scratch / str(len(list(scratch.iterdir())))
        path.mkdir()
        yield str(path)

    def launch(cmd, **kwargs):
        with kwargs['log'].open('wb') as output:
            child = subprocess.Popen(cmd, cwd=kwargs['cwd'], env=kwargs['env'], stdout=output,
                                     stderr=subprocess.STDOUT)
            if 'launched' in kwargs:
                kwargs['launched']['pid'] = child.pid
            try:
                return child.wait(timeout=60)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
                raise

    monkeypatch.setattr(confine, 'run_folder', folder)
    monkeypatch.setattr(confine, 'plan', lambda *a: confine.Plan('recorded-process', ''))
    monkeypatch.setattr(rt, '_git', lambda *a, **k: b'')
    monkeypatch.setattr(rt, '_private', lambda repo, commit, *commands: [b''] * len(commands))
    monkeypatch.setattr(rt, 'interpreter', lambda repo: sys.executable)
    monkeypatch.setattr(rt, '_bounded', launch)
    readings, raws = {}, {}
    for side, files in (('base', base_files), ('patch', patch_files)):
        repo = tmp_path / ('repo-' + side)
        for name, text in files.items():
            write(repo / name, text)
        write(repo / 'test_added.py', test_source)
        raw = rt._run(repo, [NODE], roots=(), timeout_s=60, network=False, copied=True,
                      python=sys.executable, scratch_dir=scratch)
        raws[side], readings[side] = raw, vs.reading(patch_review._confined(raw), NODE)
    return readings, raws


# (c) ownership: an owned module whose name has an upper-case letter, deleted by the patch (ruling 3).
@CASE_INSENSITIVE
@pytest.mark.parametrize('phase', ['collection', 'body'])
def test_uppercase_owned_module_deleted_is_counterexample(tmp_path, phase):
    readings, runs = pair(tmp_path, {'Helpers.py': 'VALUE = 1\n'}, {}, place('import Helpers as impl\n', phase))
    assert readings['base']['result'] == 'passed', readings['base']
    verdict = vs.classify('preserve', readings['patch'], readings['base'])
    assert verdict['result'] == vs.COUNTEREXAMPLE, (verdict, readings['patch'], readings['base'].get('loaded_inside'))


@CASE_INSENSITIVE
def test_uppercase_owned_module_restored_is_not_refuted(tmp_path):
    readings, runs = pair(tmp_path, {}, {'Helpers.py': 'VALUE = 1\n'}, place('import Helpers as impl\n', 'collection'))
    verdict = vs.classify('preserve', readings['patch'], readings['base'])
    assert verdict['result'] == vs.NOT_REFUTED, (verdict, readings['base'])


@CASE_INSENSITIVE
def test_producer_uppercase_owned_module_deleted_is_counterexample(tmp_path, monkeypatch):
    readings, raws = produced_pair(tmp_path, monkeypatch, {'Helpers.py': 'VALUE = 1\n'}, {},
                                   place('import Helpers as impl\n', 'collection'))
    assert readings['base']['result'] == 'passed', readings['base']
    verdict = vs.classify('preserve', readings['patch'], readings['base'])
    assert verdict['result'] == vs.COUNTEREXAMPLE, (verdict, readings['patch'])


# (c) a case-only rename of an owned module (ruling 3: renamed -> counterexample, never environment).
@CASE_INSENSITIVE
@pytest.mark.parametrize('phase', ['collection', 'body'])
def test_case_only_rename_of_owned_module_is_not_environment(tmp_path, phase):
    readings, runs = pair(tmp_path, {'helpers.py': 'VALUE = 1\n'}, {'Helpers.py': 'VALUE = 1\n'},
                          place('import helpers as impl\n', phase))
    assert readings['base']['result'] == 'passed', readings['base']
    verdict = vs.classify('preserve', readings['patch'], readings['base'])
    assert verdict.get('reason') != 'environment', (verdict, readings['patch'])
    assert verdict['result'] == vs.COUNTEREXAMPLE, (verdict, readings['patch'])


# (c) namespace-package submodule deleted, reached by `from pkg import mod` (ruling 2(b) and 3).
@pytest.mark.parametrize('phase', ['collection', 'body'])
def test_namespace_from_import_of_deleted_submodule_is_counterexample(tmp_path, phase):
    readings, runs = pair(tmp_path, {'pkg/mod.py': 'VALUE = 1\n', 'pkg/keep.py': 'X = 1\n'},
                          {'pkg/keep.py': 'X = 1\n'}, place('from pkg import mod as impl\n', phase))
    assert readings['base']['result'] == 'passed', readings['base']
    verdict = vs.classify('preserve', readings['patch'], readings['base'])
    assert verdict.get('reason') != 'environment', (verdict, readings['patch'])
    assert verdict['result'] == vs.COUNTEREXAMPLE, (verdict, readings['patch'])


def test_producer_namespace_from_import_of_deleted_submodule_is_counterexample(tmp_path, monkeypatch):
    readings, raws = produced_pair(tmp_path, monkeypatch, {'pkg/mod.py': 'VALUE = 1\n', 'pkg/keep.py': 'X = 1\n'},
                                   {'pkg/keep.py': 'X = 1\n'}, place('from pkg import mod as impl\n', 'collection'))
    assert readings['base']['result'] == 'passed', readings['base']
    verdict = vs.classify('preserve', readings['patch'], readings['base'])
    assert verdict['result'] == vs.COUNTEREXAMPLE, (verdict, readings['patch'])


# (e)/(f) a plain owned AssertionError whose JUnit address does not map back to a captured node id.
def test_owned_assertion_with_double_colon_parameter_id_keeps_the_defect(tmp_path):
    test = ('import helpers\nimport pytest\n\n\n@pytest.mark.parametrize("host", ["::1"])\n'
            'def test_added(host):\n    assert helpers.VALUE == 1\n')
    readings, runs = pair(tmp_path, {'helpers.py': 'VALUE = 1\n'}, {'helpers.py': 'VALUE = 2\n'}, test,
                          node='test_added.py', read_node='test_added.py')
    assert readings['base']['result'] == 'passed', readings['base']
    verdict = vs.classify('preserve', readings['patch'], readings['base'])
    assert verdict['result'] == vs.COUNTEREXAMPLE, (verdict, readings['patch'], runs['patch'].get('import_failure_reason'))


# (e)/(f) a failure with no exception (strict XPASS) in the same run must not turn an owned defect into check_error.
def test_strict_xpass_beside_an_owned_defect_keeps_the_defect(tmp_path):
    test = ('import helpers\nimport pytest\n\n\ndef test_added():\n    assert helpers.VALUE == 1\n\n\n'
            '@pytest.mark.xfail(strict=True)\ndef test_other():\n    assert helpers.OTHER == 2\n')
    readings, runs = pair(tmp_path, {'helpers.py': 'VALUE = 1\nOTHER = 1\n'}, {'helpers.py': 'VALUE = 2\nOTHER = 2\n'},
                          test, node='test_added.py', read_node=NODE)
    assert readings['base']['result'] == 'passed', readings['base']
    verdict = vs.classify('preserve', readings['patch'], readings['base'])
    assert verdict['result'] == vs.COUNTEREXAMPLE, (verdict, readings['patch'], runs['patch'].get('import_failure_reason'))
    unknown = vs.reading(runs['patch'], 'test_added.py::test_other')
    assert unknown['result'] == 'error' and unknown['reason'] == 'check_error', unknown
    assert vs.reading(runs['patch'], 'test_added.py')['result'] == 'error'


# (a) printed text: a non-import collection failure whose own message prints an installed-package location.
@pytest.mark.xfail(strict=True, raises=AssertionError,
                   reason="N2 limit: printed test output still influences collection placement; "
                   "repo_tests.diagnostic() applies _PLACE to message text")
def test_collection_message_naming_an_installed_location_keeps_the_owned_defect(tmp_path):
    test = ('import helpers\n\nif helpers.VALUE != 1:\n'
            '    raise ValueError("tool said\\nlib/site-packages/vendor.py:1: boom")\n\n\n'
            'def test_added():\n    assert True\n')
    readings, runs = pair(tmp_path, {'helpers.py': 'VALUE = 1\n'}, {'helpers.py': 'VALUE = 2\n'}, test)
    assert readings['base']['result'] == 'passed', readings['base']
    verdict = vs.classify('preserve', readings['patch'], readings['base'])
    assert verdict['result'] == vs.COUNTEREXAMPLE, (verdict, runs['patch']['verdict'])


def test_namespace_package_removed_export_uses_patch_deletion(tmp_path):
    base = {'pkg/__init__.py': 'NAME = 1\n', 'pkg/keep.py': 'X = 1\n'}
    patch = {'pkg/keep.py': 'X = 1\n'}
    source = 'from pkg import NAME\n\ndef test_added():\n    assert NAME == 1\n'
    readings, runs = pair(tmp_path, base, patch, source)
    assert readings['base']['result'] == 'passed', readings['base']
    assert (tmp_path / 'patch/pkg').is_dir()
    assert not (tmp_path / 'patch/pkg/__init__.py').exists()
    readings['patch']['absent_changed_paths'] = ['pkg/__init__.py']
    verdict = vs.classify('preserve', readings['patch'], readings['base'])
    assert (verdict['result'], verdict.get('reason')) == (vs.COUNTEREXAMPLE, None), verdict


def test_removed_package_export_without_context_refuses_custody(tmp_path):
    base = {'pkg/__init__.py': 'NAME = 1\n', 'pkg/keep.py': 'X = 1\n'}
    patch = {'pkg/keep.py': 'X = 1\n'}
    source = 'from pkg import NAME\n\ndef test_added():\n    assert NAME == 1\n'
    readings, runs = pair(tmp_path, base, patch, source)
    readings['patch']['absent_changed_paths'] = ['pkg/__init__.py']
    assert vs.classify('preserve', readings['patch'], readings['base'])['result'] == vs.COUNTEREXAMPLE

    # collect() already bound these real child artifacts to its parent's nonce
    # and observed pid. Damage only the context, retaining that accepted owner.
    report = tmp_path / 'run-patch/junit.xml'
    capture_path = Path(str(report) + '.imports.json')
    owner_path = Path(str(report) + '.imports-owner.json')
    original_owner = owner_path.read_bytes()
    capture = json.loads(capture_path.read_text(encoding='utf-8'))
    assert 'test_added.py' in capture['contexts'], capture
    capture['contexts'] = {}
    write(capture_path, json.dumps(capture))
    assert owner_path.read_bytes() == original_owner
    counts = rt._counts(report, tmp_path / 'patch', (tmp_path / 'patch',),
                        capture_nonce=capture['nonce'], capture_pid=capture['pid'])
    assert counts.get('import_custody_error'), counts
    assert rt._judge(2, counts, '', []) == 'collection_error', counts
    progress = rt._progress(counts, tmp_path / 'run-patch/counted.json')
    refused = {**runs['patch'], 'verdict': rt._judge(2, progress, '', []),
               'unresolved_imports': counts.get('unresolved_imports', []),
               'import_failure_reason': counts.get('import_failure_reason', '')}
    verdict = vs.classify('preserve', vs.reading(refused, NODE), readings['base'])
    assert (verdict['result'], verdict.get('reason')) == (vs.CHECK_ERROR, 'check_error'), verdict
