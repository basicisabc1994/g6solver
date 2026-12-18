"""w3b-fu2 review 1 probes, below learning: real child launch -> _counts/_judge -> reading -> stale/classify.

Production is imported from run.py's git archive of a named revision. The child is the revision's own
_BOOT, launched by Popen with a fresh per-run nonce, read with Popen.pid (as _run does).
"""
import inspect
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys

import pytest

from g6.workforce import repo_tests as rt
from g6.harness import verification_search as vs

NODE = 'test_added.py::test_added'
ABSENT = 'g6_absent_dependency_rv1'


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode('utf-8'))


def collect(tree, scratch, node=NODE):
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
    process = subprocess.Popen([sys.executable, '-I', '-B', '-X', 'utf8', '-c', boot,
        json.dumps(entries), '0', '', '', str(counted), str(envfile), str(loaded), str(rt.LOADED_LIMIT),
        node, '-c', str(tree / 'pytest.ini'), '--confcutdir', str(tree), '-p', 'no:cacheprovider', '-q',
        '--junitxml=' + str(report)], cwd=tree, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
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
    progress = rt._progress(counts or {}, counted)
    inventory, whole = rt._loaded(loaded)
    fields = ('test_outcomes', 'collected_ids', 'failed_ids', 'setup_errors', 'omitted_ids',
              'failure_messages', 'os_errors', 'missing_modules', 'not_found_ids', 'collection_stopped')
    ran = {key: progress[key] for key in fields}
    if 'unresolved_imports' in rt.REPORT_FIELDS:
        ran['unresolved_imports'] = list((counts or {}).get('unresolved_imports') or [])
    ran.update(verdict=rt._judge(process.returncode, progress if counts is not None else None, output, []),
               said='', output=output, rootdir=rt._root(tree, progress.get('rootdir') or ''), seconds=0.0,
               completed=process.returncode == 0 and progress.get('expected') == progress.get('finished'),
               source_before='d' * 64, python=sys.executable, import_path=['.'],
               isolation={'backend': 'review-fixture'},
               loaded_outside=inventory, loaded_complete=whole)
    if hasattr(rt, '_loaded_inside'):
        ran['loaded_inside'] = rt._loaded_inside(loaded)
    (scratch / 'ran.json').write_text(json.dumps(ran, indent=2, default=str), encoding='utf-8')
    found = vs.reading(ran, node)
    (scratch / 'reading.json').write_text(json.dumps(found, indent=2, default=str), encoding='utf-8')
    return found, counts, output, ran


WRAPPERS = {
    'importerror': ('try:\n    import ' + ABSENT + '\nexcept ImportError as error:\n'
                    '    raise ImportError("mylib needs its optional package installed") from error\n'),
    'runtimeerror': ('try:\n    import ' + ABSENT + '\nexcept ImportError as error:\n'
                     '    raise RuntimeError("mylib needs its optional package installed") from error\n'),
    'group': ('errors = []\ntry:\n    import ' + ABSENT + '\nexcept ImportError as error:\n'
              '    errors.append(error)\nif errors:\n    raise ExceptionGroup("mylib dependencies", errors)\n'),
}


@pytest.mark.parametrize('wrapper', sorted(WRAPPERS))
def test_wrapped_environment_gap_is_not_repository_stale(tmp_path, wrapper):
    """(b)/(c) An absent third-party module, re-raised by repository code without naming it, is an
    environment gap on both trees. The first failure is captured complete and names a module
    no tree owns; ownership must not fall back to the wrapper's traceback line, so neither tree
    may be a repository noncollection (the predicate search's stale branch requires on both)."""
    readings = {}
    for side in ('base', 'patch'):
        tree = tmp_path / side
        write(tree / 'mylib' / '__init__.py', WRAPPERS[wrapper])
        write(tree / 'test_added.py', 'import mylib\n\n\ndef test_added():\n    assert True\n')
        readings[side], counts, output, ran = collect(tree, tmp_path / ('run-' + side))
        assert ABSENT in output, output
    stale = all(vs._repository_noncollection(found) for found in readings.values())
    assert not stale, (readings['patch'].get('verdict'), readings['patch'].get('detail'), counts)


def test_lazily_imported_owned_module_deleted_by_patch_is_counterexample(tmp_path):
    """(c) ruling 2 on a module the check imports in its body: the base passes, the patch deleted the
    repository's own module. It must not read as an environment gap (collection_error) -> check_error."""
    readings = {}
    for side in ('base', 'patch'):
        tree = tmp_path / side
        if side == 'base':
            write(tree / 'helpers.py', 'VALUE = 1\n')
        write(tree / 'test_added.py', 'def test_added():\n    import helpers\n    assert helpers.VALUE == 1\n')
        readings[side], counts, output, ran = collect(tree, tmp_path / ('run-' + side))
        if side == 'patch':
            # The repository's own module is gone: a failure of the code, not a dependency this environment lacks.
            assert ran['verdict'] != 'collection_error', (ran['verdict'], counts)
    verdict = vs.classify('preserve', readings['patch'], readings['base'])
    assert verdict['result'] == vs.COUNTEREXAMPLE, (verdict, readings['patch'])


def test_collected_owned_module_deleted_by_patch_is_counterexample(tmp_path):
    """Control for ruling 2 (expected to pass at 718995ff): the same deletion at collection time."""
    readings = {}
    for side in ('base', 'patch'):
        tree = tmp_path / side
        if side == 'base':
            write(tree / 'helpers.py', 'VALUE = 1\n')
        write(tree / 'test_added.py', 'import helpers\n\n\ndef test_added():\n    assert helpers.VALUE == 1\n')
        readings[side], counts, output, ran = collect(tree, tmp_path / ('run-' + side))
    verdict = vs.classify('preserve', readings['patch'], readings['base'])
    assert verdict['result'] == vs.COUNTEREXAMPLE, (verdict, readings['patch'])


def test_direct_launch_changed_pid_is_refused(tmp_path):
    """(a) Control: on a direct launch (true ppid is not Popen.pid) a receipt/capture pair whose pid moved
    is refused, and a receipt/capture ppid mismatch is refused."""
    if 'pid' not in inspect.signature(rt._import_capture).parameters:
        pytest.skip('revision has no parent-observed pid')
    report = tmp_path / 'junit.xml'
    launched = 4242
    contexts = {'test_added.py': {'complete': True, 'paths': [str(tmp_path)], 'modules': {}}}
    for receipt, capture in (({'pid': launched + 100000, 'ppid': 777}, {'pid': launched + 100000, 'ppid': 777}),
                             ({'pid': launched, 'ppid': 777}, {'pid': launched, 'ppid': 778}),
                             ({'pid': 999, 'ppid': launched}, {'pid': 999, 'ppid': 778})):
        Path(str(report) + '.imports-owner.json').write_text(json.dumps({'nonce': 'n', **receipt}),
                                                            encoding='utf-8')
        Path(str(report) + '.imports.json').write_text(json.dumps({'nonce': 'n', **capture,
                                                                   'contexts': contexts}), encoding='utf-8')
        imports, error = rt._import_capture(report, 'n', launched)
        assert imports == {} and error, (receipt, capture, error)
