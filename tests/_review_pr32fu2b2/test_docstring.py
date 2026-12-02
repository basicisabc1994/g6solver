"""Check the revised request builder's claims against its actual output."""
from pathlib import Path
from types import SimpleNamespace
from g6.harness import investigator as inv

def request(issue, report=None):
    return inv._request(SimpleNamespace(repo=Path('C:/repo')), Path('C:/scratch'),
        issue, '', 'plan', 1, 100, report or inv.InvestigationReport(), ({}, [], {}))

def test_request_docstring_does_not_claim_all_prompt_data_is_bounded():
    # No guessed cap: doubling arbitrary plain input doubles its retained size.
    for size in (1_000_000, 2_000_000):
        text = 'x' * size
        built = request(text)
        assert built.data['issue'] == text
    assert 'bounded prompt data' not in inv._request.__doc__

def test_control_refusals_are_bounded_and_host_fields_retain_paths():
    report = inv.InvestigationReport()
    report.refused = [{'id': 'x' * 1000, 'path': 'x' * 1000,
                       'reason': 'x' * 1000, 'round': 1}]
    built = request('plain', report)
    row = built.data['refused'][0]
    assert len(row['id']) == 64
    assert len(row['path']) == 300
    assert len(row['reason']) == inv.MAX_REASON_CHARS
    assert built.workspace == Path('C:/scratch') and built.repo == Path('C:/repo')
    assert 'C:/scratch' not in built.prompt() and 'C:/repo' not in built.prompt()
