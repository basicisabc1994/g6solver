from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
import time
from g6.harness import investigator as inv


def run_quote(monkeypatch, quote):
    issue = 'aa ' * 300_000
    record = inv.Probe(id='symptom', kind='symptom', path='tests/test_symptom.py',
                       target='calc:add', rationale='Check the rule.', quotes=[quote])
    monkeypatch.setattr(inv, '_workspace', lambda *a: nullcontext(Path('unused-workspace')))
    monkeypatch.setattr(inv, '_inventory', lambda *a: {})
    monkeypatch.setattr(inv, '_prepare', lambda *a: (issue, ''))
    monkeypatch.setattr(inv, '_context', lambda *a: ({}, [], {}))
    monkeypatch.setattr(inv, '_admit', lambda *a: ([(record, 'def test_probe(): pass\n')], False))
    monkeypatch.setattr(inv, '_run', lambda *a, **kw: ('passed', None))
    started = time.monotonic()
    report = inv.investigate(SimpleNamespace(repo=Path('unused-repo')), issue,
                             session_factory=inv.SessionFactory({'codex': lambda: inv.ScriptedSession([])}),
                             budget=inv.InvestigationBudget(max_rounds=1, wall_s=12))
    return report, time.monotonic() - started


def test_finding_overlapping_boundary_rejected_hits_exceed_wall_clock(monkeypatch):
    # Every match begins at the second 'a' of a token. Each find re-scans the whole
    # 44,998-character successful substring before the boundary rejects it.
    quote = ('aa ' * 15_000)[1:-1]
    report, took = run_quote(monkeypatch, quote)
    assert report.results, report.stop_reason
    assert report.results[0]['quotes_verified'] is False
    assert took < 13, (round(took, 2), report.stop_reason)


def test_control_same_long_quote_at_a_word_boundary_finishes_in_time(monkeypatch):
    quote = ('aa ' * 15_000).strip()
    report, took = run_quote(monkeypatch, quote)
    assert report.results[0]['quotes_verified'] is True
    assert took < 12, (round(took, 2), report.stop_reason)
