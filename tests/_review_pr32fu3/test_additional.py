"""Additional name and cost checks; no filesystem fixture or host."""
import time
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
import pytest
from g6.harness import investigator as inv


@pytest.mark.parametrize('text', ['a///app/views.py', 'b////app/views.py',
                                  'a%2f%2f%2fapp/views.py'])
def test_relative_name_is_kept_after_repeated_separators(text):
    assert inv._public_text(text, ('/app',), scrub=False) == text


def test_control_relative_name_with_single_separator_is_kept():
    assert inv._public_text('a/app/views.py', ('/app',), scrub=False) == 'a/app/views.py'


def run_issue(monkeypatch, issue):
    monkeypatch.setattr(inv, '_workspace', lambda *a: nullcontext(Path('C:/scratch')))
    monkeypatch.setattr(inv, '_inventory', lambda *a: {})
    monkeypatch.setattr(inv, '_prepare', lambda *a: (issue, ''))
    monkeypatch.setattr(inv, '_context', lambda *a: ({}, [], {}))
    monkeypatch.setattr(inv, '_admit', lambda *a: ([], False))
    session = inv.ScriptedSession([])
    start = time.monotonic()
    report = inv.investigate(SimpleNamespace(repo=Path('C:/repo')), issue,
                            session_factory=inv.SessionFactory({'codex': lambda: session}),
                            budget=inv.InvestigationBudget(max_rounds=1, wall_s=12))
    return report, session, time.monotonic() - start


def test_finding_repeated_separator_issue_exceeds_deadline(monkeypatch):
    report, session, took = run_issue(monkeypatch, '/' * 300_000)
    assert took < 13, (round(took, 2), report.stop_reason, report.rounds)


def test_control_same_size_plain_issue_finishes_inside_deadline(monkeypatch):
    report, session, took = run_issue(monkeypatch, 'x' * 300_000)
    assert took < 12, (took, report.stop_reason)
    assert report.stop_reason == 'no new probes' and len(session.requests) == 1
