"""F3: a display-invariant filename still needs argument quoting in a reproduction."""
import shlex

from g6.harness import authority, completion_defaults as defaults, completion_loop as loop, investigator as inv


def command(path):
    one = inv.ProbeResult(probe=inv.Probe(id='rule', kind='symptom', path=path,
        quotes=['add returns the sum'], target='calc.add', rationale='check'), quotes_verified=True,
        base='failed', patch='failed', receipts=inv.Receipts(base='b', patch='p'),
        written_by='investigator', round=1).model_dump(mode='json')
    assert loop._displayable_reproductions([one]) == ([one], 0)
    assessment = {'outcome': 'defect_detected', 'completion': {'defects_reproduced': {
        'stated_and_repository_checks': [dict(code=authority.INCOMPLETE, provenance='investigator',
            reproduction=one)]}}}
    text = defaults.repair_evidence(assessment)
    return text.partition('Reproduce: ')[2]


def test_reproduction_command_names_single_space_operational_path():
    path = 'tests/one space/test_rule.py'
    assert shlex.split(command(path)) == ['python', '-m', 'pytest', path], \
        'shown command splits the admitted operational filename into two arguments'


def test_control_reproduction_command_names_plain_operational_path():
    path = 'tests/one_space/test_rule.py'
    assert shlex.split(command(path)) == ['python', '-m', 'pytest', path]
