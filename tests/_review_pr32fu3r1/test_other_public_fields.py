"""Report fields also contain caller-controlled text on a refused investigation."""
from types import SimpleNamespace
from pathlib import Path

from g6.harness import investigator as inv


def test_rejected_author_family_does_not_store_the_repository_root():
    root = 'C:/Review/Person Name/project'
    report = inv.investigate(SimpleNamespace(repo=Path(root)),
        {'issue': 'plain prose', 'author_family': root},
        session_factory=inv.SessionFactory({}),
        budget=inv.InvestigationBudget(max_rounds=1, wall_s=12))
    assert report.stop_reason == 'unknown author family'
    assert root not in report.model_dump_json() + report.markdown(), report.model_dump()


def test_control_rejected_author_family_is_still_rejected():
    report = inv.investigate(SimpleNamespace(repo=Path('C:/repo')),
        {'issue': 'plain prose', 'author_family': 'unknown'},
        session_factory=inv.SessionFactory({}),
        budget=inv.InvestigationBudget(max_rounds=1, wall_s=12))
    assert report.stop_reason == 'unknown author family'
    assert report.results == [] and report.rounds == 0
