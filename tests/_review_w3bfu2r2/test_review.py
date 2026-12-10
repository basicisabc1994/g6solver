"""w3b-fu2 review 2 probes, below learning: real child launch -> _counts/_judge -> reading -> classify.

Production is imported from run.py's git archive of a named revision. The child is the revision's own
_BOOT, launched by Popen with a fresh per-run nonce, read with Popen.pid (as _run does).
Run: python -B tests/_review_w3bfu2r2/run.py REV
"""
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
ABSENT = 'g6_absent_dependency_rv2'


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
    # Same shape as _run at each revision: a field the revision's schema knows is always sent.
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
    found = vs.reading(ran, node)
    (scratch / 'reading.json').write_text(json.dumps(found, indent=2, default=str), encoding='utf-8')
    return found, counts, output, ran


def place(statement, phase):
    if phase == 'collection':
        return statement + '\n\ndef test_added():\n    assert impl.VALUE == 1\n'
    return 'def test_added():\n' + textwrap.indent(statement, '    ') + '    assert impl.VALUE == 1\n'


def pair(tmp_path, base_files, patch_files, test_source):
    readings, runs = {}, {}
    for side, files in (('base', base_files), ('patch', patch_files)):
        tree = tmp_path / side
        for name, text in files.items():
            write(tree / name, text)
        write(tree / 'test_added.py', test_source)
        readings[side], counts, output, runs[side] = collect(tree, tmp_path / ('run-' + side))
    return readings, runs


@pytest.mark.parametrize('phase', ['collection', 'body'])
def test_owned_fallback_deleted_behind_optional_dependency_is_counterexample(tmp_path, phase):
    """(a) The common optional-accelerator idiom: try a third-party module, fall back to the repository's own.
    The patch deletes the repository's fallback. The import that fails is the owned one (it is the raised
    exception); the absent accelerator is only its __context__. Ruling 2: counterexample, not environment."""
    statement = ('try:\n    import ' + ABSENT + ' as impl\nexcept ImportError:\n    import helpers as impl\n')
    readings, runs = pair(tmp_path, {'helpers.py': 'VALUE = 1\n'}, {}, place(statement, phase))
    assert readings['base']['result'] == 'passed', readings['base']
    verdict = vs.classify('preserve', readings['patch'], readings['base'])
    assert verdict['result'] == vs.COUNTEREXAMPLE, (verdict, readings['patch'], runs['patch'].get('unresolved_imports'))


@pytest.mark.parametrize('line', ['ImportError: plugin entry point could not be loaded',
                                  "ImportError: cannot import name 'VALUE' from 'helpers'"])
def test_assertion_message_quoting_an_import_error_keeps_the_defect(tmp_path, line):
    """(a)/(b) A non-import failure (AssertionError) of an owned regression, whose message quotes a child
    process's stderr line. No ImportError was raised in the test process; the owned value changed. The
    existing body rule ('inside', failed -> counterexample) must hold."""
    test = ('import helpers\n\n\ndef test_added():\n'
            '    stderr = ' + repr('tool stderr:\n' + line) + '\n'
            '    assert helpers.VALUE == 1, stderr\n')
    readings, runs = pair(tmp_path, {'helpers.py': 'VALUE = 1\n'}, {'helpers.py': 'VALUE = 2\n'}, test)
    assert readings['base']['result'] == 'passed', readings['base']
    verdict = vs.classify('preserve', readings['patch'], readings['base'])
    assert verdict['result'] == vs.COUNTEREXAMPLE, (verdict, readings['patch'], runs['patch']['verdict'])


def test_custody_marker_text_in_a_test_message_is_not_parent_custody(tmp_path):
    """(c) The custody marker must be the parent's, never text a test's own failure message carries (a test of a
    tool that reports this phrase, G6's own suite included). An owned regression stays a counterexample."""
    test = ('import helpers\n\n\ndef test_added():\n'
            '    assert helpers.VALUE == 1, "report said: import capture custody: none recorded"\n')
    readings, runs = pair(tmp_path, {'helpers.py': 'VALUE = 1\n'}, {'helpers.py': 'VALUE = 2\n'}, test)
    assert readings['base']['result'] == 'passed', readings['base']
    verdict = vs.classify('preserve', readings['patch'], readings['base'])
    assert verdict['result'] == vs.COUNTEREXAMPLE, (verdict, readings['patch'])


@pytest.mark.parametrize('phase', ['collection', 'body'])
def test_removed_package_init_is_not_an_environment_gap(tmp_path, phase):
    """(d) The patch removes an owned package's __init__.py (the package becomes a namespace portion); the name the
    test imports from it is gone. The failing module is the repository's own: not reason environment."""
    statement = 'from pkg import VALUE\nimport pkg as impl\nimpl.VALUE = VALUE\n'
    readings, runs = pair(tmp_path, {'pkg/__init__.py': 'VALUE = 1\n', 'pkg/other.py': 'X = 1\n'},
                          {'pkg/other.py': 'X = 1\n'}, place(statement, phase))
    assert readings['base']['result'] == 'passed', readings['base']
    verdict = vs.classify('preserve', readings['patch'], readings['base'])
    assert verdict.get('reason') != 'environment', (verdict, readings['patch'])
    assert verdict['result'] == vs.COUNTEREXAMPLE, (verdict, readings['patch'])


@pytest.mark.parametrize('phase', ['collection', 'body'])
def test_namespace_submodule_deleted_is_counterexample(tmp_path, phase):
    """(d) Control: a submodule of an owned namespace package deleted by the patch."""
    statement = 'import pkg.mod as impl\n'
    readings, runs = pair(tmp_path, {'pkg/mod.py': 'VALUE = 1\n'}, {'pkg/keep.py': 'X = 1\n'},
                          place(statement, phase))
    assert readings['base']['result'] == 'passed', readings['base']
    verdict = vs.classify('preserve', readings['patch'], readings['base'])
    assert verdict['result'] == vs.COUNTEREXAMPLE, (verdict, readings['patch'])


@pytest.mark.parametrize('phase', ['collection', 'body'])
def test_installed_module_missing_name_is_environment_with_a_valid_report(tmp_path, phase):
    """(a)/(b) Rule 1 at body time: an installed (not owned) module lacks a name the test imports. The resolved
    origin is outside the repository, so the run is an environment gap: its report must stay readable and the
    outcome must carry reason environment on both trees, at collection and in a body alike."""
    statement = 'from pytest import g6_absent_name_rv2 as impl\n'
    readings, runs = pair(tmp_path, {}, {}, place(statement, phase))
    for side in ('base', 'patch'):
        assert rt.read_report(runs[side]).valid, (side, runs[side]['verdict'], runs[side].get('test_outcomes'))
    verdict = vs.classify('preserve', readings['patch'], readings['base'])
    assert (verdict['result'], verdict.get('reason')) == (vs.CHECK_ERROR, 'environment'), (verdict, readings['patch'])


def produced_pair(tmp_path, monkeypatch, base_files, patch_files, test_source):
    """The real report producer (_run): only the OS boundary is doubled, as tests/harness/test_producer_report_paths.py's
    process fixture and test_learning_w3b_fu2_repair3c2.py do. Every other line is the revision's own."""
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


FALLBACK = 'try:\n    import ' + ABSENT + ' as impl\nexcept ImportError:\n    import helpers as impl\n'


@pytest.mark.parametrize('phase', ['collection', 'body'])
def test_producer_owned_fallback_deleted_is_counterexample(tmp_path, monkeypatch, phase):
    """Producer-path twin of the fallback probe."""
    readings, raws = produced_pair(tmp_path, monkeypatch, {'helpers.py': 'VALUE = 1\n'}, {}, place(FALLBACK, phase))
    assert readings['base']['result'] == 'passed', readings['base']
    verdict = vs.classify('preserve', readings['patch'], readings['base'])
    assert verdict['result'] == vs.COUNTEREXAMPLE, (verdict, raws['patch'].get('unresolved_imports'))


def test_producer_assertion_message_quoting_an_import_error_keeps_the_defect(tmp_path, monkeypatch):
    """Producer-path twin of the quoted-stderr probe."""
    test = ('import helpers\n\n\ndef test_added():\n'
            '    stderr = ' + repr('tool stderr:\nImportError: plugin entry point could not be loaded') + '\n'
            '    assert helpers.VALUE == 1, stderr\n')
    readings, raws = produced_pair(tmp_path, monkeypatch, {'helpers.py': 'VALUE = 1\n'},
                                   {'helpers.py': 'VALUE = 2\n'}, test)
    assert readings['base']['result'] == 'passed', readings['base']
    verdict = vs.classify('preserve', readings['patch'], readings['base'])
    assert verdict['result'] == vs.COUNTEREXAMPLE, (verdict, raws['patch']['verdict'])
