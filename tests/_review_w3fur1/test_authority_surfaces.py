"""F1 neighbours outside the appended Investigated block; synthetic data, no sends."""
import copy

from g6.harness import authority, completion_loop as loop, investigator as inv, patch_report


def record(ident='rule', path='tests/test_rule.py', quotes=None):
    return inv.ProbeResult(probe=inv.Probe(id=ident, kind='symptom', path=path,
        quotes=quotes or ['add returns the sum'], target='calc.add', rationale='check the rule'),
        quotes_verified=True, base='failed', patch='failed', receipts=inv.Receipts(base='b', patch='p'),
        written_by='investigator', round=1).model_dump(mode='json')


def finding_text(one):
    assessment = {'outcome': 'defect_detected', 'evidence_status': 'observed_by_g6', 'completion': {
        'investigated': inv.InvestigationReport(results=[one]).model_dump(mode='json'),
        'defects_reproduced': {'stated_and_repository_checks': [dict(code=authority.INCOMPLETE,
            provenance='investigator', requirements=['task'], check=one['probe']['path'], reproduction=one)]}}}
    original = copy.deepcopy(assessment)
    text = '\n'.join(line for block in patch_report._findings(assessment) for line in block)
    text += '\n' + '\n'.join(patch_report._review_context(assessment))
    assert assessment == original
    return text


def test_omitted_id_cannot_reenter_via_main_defect_finding():
    ident = 'ghp_' + 'a' * 24
    one = record(path='tests/' + ident + '/test_rule.py')
    assert loop._displayable_reproductions([one]) == ([], 1)
    text = finding_text(one)
    assert ident not in text, 'main findings re-displays the ID omitted by Investigated'


def test_control_plain_id_remains_in_main_defect_finding():
    text = finding_text(record())
    assert 'Investigator probe failed' in text and '`tests/test_rule.py`' in text
    assert 'results omitted' not in text


def question_text(ident='rule'):
    one = record(ident)
    reading = authority.classify(one, requirement='task', admitted=False, receipts_matched=False)
    assert reading['disposition'] == 'question'
    assessment = {'completion': {'open_questions': [reading]}}
    return '\n'.join(patch_report._decide(assessment))


def test_omitted_model_id_is_masked_in_authority_question():
    secret = 'ghp_' + 'b' * 24
    assert loop._seen(secret).masked() != secret
    one = record(secret)
    assert loop._displayable_reproductions([one]) == ([], 1)
    text = question_text(secret)
    assert secret not in text, 'authority question bypasses omission and masking of the model ID'


def test_control_plain_rule_quote_remains_in_authority_question():
    assert 'quoted rule: add returns the sum' in question_text()


def lifted_text(path):
    one = record(path=path)
    assessment = {'evidence_status': 'observed_by_g6', 'requirements': [dict(id='task',
        status='passed_on_stated_checks', investigation_lift={'reason': 'investigator'},
        investigation_evidence=[one])], 'completion': {'demonstrated': [dict(requirement='task', checks=[])]}}
    return '\n'.join(line for block in patch_report._shown(assessment) for line in block)


def test_lift_display_uses_same_exact_path_gate_as_investigated():
    path = 'tests/' + 'a' * 65 + '/test_rule.py'
    assert 80 < len(path) <= 120
    one = record(path=path)
    assert loop._displayable_reproductions([one]) == ([one], 0)
    text = lifted_text(path)
    assert path in text or ('omitted' in text and 'tests/' not in text), \
        'lift section displays an ellipsis path which the 120-character gate admitted as exact'


def test_control_short_lift_path_is_exact():
    assert 'tests/test_rule.py' in lifted_text('tests/test_rule.py')
