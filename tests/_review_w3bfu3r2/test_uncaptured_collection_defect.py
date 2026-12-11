"""Review 2c of w3b-fu3 evidence. S2: an owned collection failure pytest never hands to pytest_exception_interact
(pre-existing). F1: a report pair (no parent diff) reads a removed package export as environment (new in 35e23d23)."""
import importlib.util
from pathlib import Path

import pytest

from g6.harness import verification_search as vs

_HELPERS = Path(__file__).resolve().parents[1] / 'harness' / 'test_learning_w3b_fu3_rv1_repair1.py'
_spec = importlib.util.spec_from_file_location('_w3bfu3r2c_helpers', _HELPERS)
helpers = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(helpers)


@pytest.mark.parametrize('patched', ['import bdb\nraise bdb.BdbQuit\nVALUE = 1\n', 'breakpoint()\nVALUE = 1\n'],
                         ids=['raised', 'leftover-breakpoint'])
@pytest.mark.xfail(strict=True, raises=AssertionError,
                   reason='limit-w3b-fu3r2-bdbquit-collection-check-error: owned BdbQuit at collection yields check_error')
def test_owned_bdbquit_at_collection_is_counterexample(tmp_path, patched):
    test = helpers.place('import impl\n', 'collection')
    readings, runs = helpers.pair(tmp_path, {'impl.py': 'VALUE = 1\n'}, {'impl.py': patched}, test)
    assert readings['base']['result'] == 'passed', readings['base']
    verdict = vs.classify('preserve', readings['patch'], readings['base'])
    assert verdict['result'] == vs.COUNTEREXAMPLE, (verdict, readings['patch'], runs['patch'].get('verdict'))


# F1: the real producer (_run) pair carries python_sources but no absent_changed_paths; base 0f3fd346 gave a
# counterexample here, 3e76fb59 gives reason environment (ruling of _review_w3bfu2r2 (d): never environment).
@pytest.mark.parametrize('phase', ['collection', 'body'])
def test_report_pair_removed_package_export_is_not_environment(tmp_path, monkeypatch, phase):
    source = {'collection': 'from pkg import NAME\n\ndef test_added():\n    assert NAME == 1\n',
              'body': 'def test_added():\n    from pkg import NAME\n    assert NAME == 1\n'}[phase]
    readings, raws = helpers.produced_pair(tmp_path, monkeypatch, {'pkg/__init__.py': 'NAME = 1\n', 'pkg/keep.py': 'X = 1\n'},
                                           {'pkg/keep.py': 'X = 1\n'}, source)
    assert readings['base']['result'] == 'passed', readings['base']
    verdict = vs.classify('preserve', readings['patch'], readings['base'])
    assert (verdict['result'], verdict.get('reason')) == (vs.COUNTEREXAMPLE, None), (verdict, readings['patch'])
