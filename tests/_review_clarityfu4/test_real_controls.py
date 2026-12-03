"""Confirm every identity control reaches the real renderer in both attributions."""
import sys

import pytest

from tests._review_clarityfu2.test_mutation_audit import cases
from tests.harness import test_clarity_parity_identity as identity

CONTROLS = [row for row in cases(identity)
            if row[0] != 'test_cfr3_non_equivalent_method_mutants_are_killed']


@pytest.mark.parametrize('name,fn,params', CONTROLS,
                         ids=[name + str(params) for name, _, params in CONTROLS])
def test_identity_control_reaches_real_code(monkeypatch, name, fn, params):
    reached = set()
    previous = sys.getprofile()

    def profile(frame, event, arg):
        path = frame.f_code.co_filename.replace('\\', '/')
        if event == 'call' and path.endswith('src/g6/harness/patch_report.py'):
            if frame.f_code.co_name in ('render', 'completion_report'):
                value = frame.f_locals.get('assessment', frame.f_locals.get('loop', {}))
                reached.add(value.get('evidence_status'))

    sys.setprofile(profile)
    try:
        fn(**dict(params, monkeypatch=monkeypatch))
    finally:
        sys.setprofile(previous)
    assert reached == {'asserted', 'observed_by_g6'}, (name, params, reached)
