"""The earlier parser-limit regression test must still reach the parser boundary."""
import pytest

from g6.harness import outcome_history as h
from g6.workforce import receipt_store as rs
from tests._review_learnport1.test_parser_limits import test_record_check_handles_parser_depth as original_case


@pytest.mark.parametrize('reconciled', [False, True], ids=['original-fixture', 'control-phase-facts'])
def test_parser_limit_case_still_exercises_import_discovery(monkeypatch, reconciled):
    reached = []
    original_exercised = h.exercised

    def exercised(source, changed=()):
        reached.append(source)
        return original_exercised(source, changed)

    monkeypatch.setattr(h, 'exercised', exercised)
    if reconciled:
        original_record = rs._record

        def record(body, **kwargs):
            # This scenario stopped during collection; it collected no node.
            body['test_outcomes'] = {}
            body['result']['completed'] = False
            return original_record(body, **kwargs)

        monkeypatch.setattr(rs, '_record', record)
    # Call the committed regression exactly, including its original assertion.
    original_case(monkeypatch, 5000)
    assert len(reached) == 1, 'original parser-limit regression returned before import discovery'
