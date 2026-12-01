"""Review 3 reproductions at d2a59900. Offline; no product changes."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.harness import control_data as C
from g6.harness import self_view as S
from g6.harness.workflow import typed_schema
from g6.harness.workflow.typed_writer import WriteResult
from g6.harness.workflow_boundary import EventBoundary


_path = Path(__file__).resolve().parents[1] / '_review_w2a2' / 'test_review2_contract.py'
_spec = importlib.util.spec_from_file_location('_review3_fixture', _path)
F = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(F)


class EqualsPass:
    """A non-text, hashable result that compares equal to a known observation."""
    def __hash__(self):
        return hash('passes')

    def __eq__(self, other):
        return other == 'passes'


class PretendsText:
    @property
    def __class__(self):
        return str


def with_result(value):
    # Assign after the helper hashes the fixture, so hashing isn't a fixture failure.
    row = F.legacy('check_observed', hypothesis='b' * 32,
                   observable='accepted_check_at_base_commit', result='passes')
    row.data['result'] = value
    return row


@pytest.mark.parametrize('value', [EqualsPass(), PretendsText()], ids=['equals-pass', 'pretends-text'])
def test_finding_l3_every_hashable_nontext_result_makes_view_partial(value):
    assert type(value) is not str
    hash(value)
    got = F.view([*F.complete_record(retained='retired'), with_result(value)])
    assert (got.status, got.predictions.failed_not_rechecked_count) == ('partial', 1)
    assert {'predictions', 'hypotheses'} <= set(got.not_observed)


def test_control_l3_plain_results_and_unhashable_results():
    assert F.view(F.complete_record()).status == 'complete'
    assert F.view([*F.complete_record(), with_result('passes')]).status == 'complete'
    for value in (0, None, 1.5, True, b'passes'):
        assert F.view([*F.complete_record(), with_result(value)]).status == 'partial'
    for value in ([], {}):
        assert F.view([*F.complete_record(), with_result(value)]) == S.SelfView()


def boundary_without_storage(monkeypatch):
    # Real EventBoundary + real append_typed validation. Invalid payloads must stop
    # before the record is accessed. No session or disk fixture is needed.
    monkeypatch.setenv('G6_WORKFLOW_RECORD', 'on')
    class Record:
        def __getattr__(self, name):
            raise AssertionError('unexpected record access: ' + name)
    return EventBoundary(Record(), F.TASK, F.RUN, F.SESSION, 'repair')


@pytest.mark.parametrize('writer', ['competence', 'mode', 'self-view'])
def test_finding_w3_passed_through_invalid_collection_is_field_type(writer, monkeypatch):
    boundary = boundary_without_storage(monkeypatch)
    too_many = [0] * 51
    if writer == 'competence':
        got = C.write_competence(boundary, (too_many, C.SCHEMA_SHA256), None)
    elif writer == 'mode':
        got = C.write_mode(boundary, too_many, {}, False, competence_event='e' * 64)
    else:
        got = S.write(boundary, S.SelfView(), point=too_many, delivered='none', summary=None)
    # LEAD NOTE 2026-12-02 (ruling W3): the contract now says a list or tuple of more than 50 items is refused as
    # item_limit before field-type validation; pin the code and the sentence.
    assert (got.status, got.missing) == ('missing', ('item_limit',))
    from pathlib import Path
    contract = ' '.join((Path(__file__).resolve().parents[2] / 'docs' / 'product_global_specs'
                         / 'w2_control_contract.md').read_text(encoding='utf-8').split())
    # review 4 (2026-12-02, W5): the sentence now names the len() predicate and the subclass exception.
    assert 'whose `len()` reports more than 50 items is refused as `item_limit`' in contract
    assert 'a subclass that overrides `len()` can instead reach the `field_type` refusal' in contract


def test_control_w3_scalar_invalid_values_are_field_type(monkeypatch):
    boundary = boundary_without_storage(monkeypatch)
    class Text(str):
        pass
    results = [C.write_competence(boundary, ('bad', C.SCHEMA_SHA256), None),
               C.write_mode(boundary, 'R3', {}, False, competence_event='e' * 64),
               C.write_confidence(boundary, Text('none'), 'repair', 'codex', 'a' * 64, None),
               S.write(boundary, S.SelfView(), point='elsewhere', delivered='none', summary=None)]
    assert all((got.status, got.missing) == ('missing', ('field_type',)) for got in results)


def recording_boundary():
    calls = []
    result = WriteResult('written', event_id='e' * 64)
    def write(kind, data):
        payload = dict(data, w_version=1, session_id=F.SESSION, seq=0, phase='repair')
        assert typed_schema.validate(kind, payload) == ()
        calls.append((kind, data))
        return result
    return SimpleNamespace(write=write), calls, result


def test_finding_w4_nontemplate_summary_is_refused_as_unqualified_sentence_says():
    boundary, calls, _ = recording_boundary()
    got = S.write(boundary, S.SelfView(), point='review', delivered='none', summary='not the template')
    # LEAD NOTE 2026-12-02 (ruling W4): behaviour kept; the contract now says that when delivered == "none" the summary
    # argument is not read (nothing is delivered), and that a non-template summary is refused only when delivered.
    assert got.status == 'written' and len(calls) == 1
    assert 'not the template' not in repr(calls[0][1])
    from pathlib import Path
    contract = ' '.join((Path(__file__).resolve().parents[2] / 'docs' / 'product_global_specs'
                         / 'w2_control_contract.md').read_text(encoding='utf-8').split())
    assert 'when `delivered == "none"`, the summary argument is not read' in contract


def test_control_w4_delivered_nontemplate_summary_is_refused():
    boundary, calls, _ = recording_boundary()
    got = S.write(boundary, S.SelfView(), point='review', delivered='prompt_context', summary='not the template')
    assert (got.status, got.missing) == ('missing', ('field_type',)) and calls == []


def test_control_b3_all_meter_positions_and_zero_caps():
    meters = [('requests', 'max_requests'), ('runs', 'max_runs'), ('seconds', 'max_seconds'),
              ('input_tokens', 'max_input_tokens'), ('output_tokens', 'max_output_tokens')]
    base = {'scope': 'session', 'complete': True}
    for used, cap in meters:
        base.update({used: 1, cap: 10})
    for exhausted, cap in meters:
        for incomplete, _ in meters:
            if exhausted != incomplete:
                data = dict(base)
                data[exhausted] = 10
                del data[incomplete]
                row = F.typed('budget_snapshot', **data)
                row.data.pop(incomplete, None)  # the typed fixture supplies optional defaults
                assert F.view([row]).budget == 'unknown', (exhausted, incomplete)
        data = dict(base)
        data[exhausted] = data[cap] = 0
        assert F.view([F.typed('budget_snapshot', **data)]).budget == 'exhausted'
    assert F.view([F.typed('budget_snapshot', **base)]).budget == 'ample'


def test_control_w3_all_four_declared_writer_guards():
    boundary, _, _ = recording_boundary()
    internal = WriteResult('missing', missing=('internal_error',))
    assert C.write_competence(boundary, None, None) == internal
    assert C.write_confidence(boundary, [], 'repair', 'codex', 'a' * 64, None) == internal
    assert S.write(boundary, None, point='review', delivered='none', summary=None) == internal
    class Explodes:
        def __eq__(self, other):
            raise RuntimeError('synthetic value')
    assert C.write_mode(boundary, Explodes(), {}, False, competence_event='e' * 64) == internal
