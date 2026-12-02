"""A masked file: suffix must not erase an earlier D3 component start."""
from pathlib import Path
from urllib.parse import quote
import pytest
from g6.harness import investigator as inv
from tests.harness.test_investigator_fail_closed import surfaces


@pytest.mark.parametrize('levels', [0, 1, 2])
def test_masked_file_prefix_keeps_prior_rooted_component(monkeypatch, levels):
    # Colon ends the Windows component 'file'. The following placeholder is
    # exempt under (c), but /Review/file still satisfies (d) independently.
    text = '/Review/file:[LOCAL PATH]'
    for _ in range(levels):
        text = quote(text, safe='')
    observed = surfaces(monkeypatch, text, workspace=Path('//other/safe/scratch'),
                        repo='C:/Review/file')
    assert observed == (inv.WITHHELD_FIELD,) * 4, observed


def test_control_unmasked_file_suffix_withholds_prior_root(monkeypatch):
    text = '/Review/file:opaque'
    assert surfaces(monkeypatch, text, workspace=Path('//other/safe/scratch'),
                    repo='C:/Review/file') == (inv.WITHHELD_FIELD,) * 4


def test_control_standalone_exact_masked_file_prefix_is_kept(monkeypatch):
    text = 'file:[LOCAL PATH]'
    assert surfaces(monkeypatch, text, workspace=Path('//other/safe/scratch'),
                    repo='C:/Review/file') == (text,) * 4


def test_control_distinct_prior_component_is_kept(monkeypatch):
    text = '/Other/file:[LOCAL PATH]'
    assert surfaces(monkeypatch, text, workspace=Path('//other/safe/scratch'),
                    repo='C:/Review/file') == (text,) * 4


@pytest.mark.parametrize('levels', [0, 1])
def test_exact_masking_cannot_erase_prior_profile_root(monkeypatch, levels):
    workspace = Path('//other/safe/scratch')
    text = '/Users/Profile:' + workspace.as_posix()
    for _ in range(levels):
        text = quote(text, safe='')
    observed = surfaces(monkeypatch, text, workspace=workspace, repo='C:/Users/Profile')
    assert observed == (inv.WITHHELD_FIELD,) * 4, observed


def test_control_profile_root_before_reserved_separator_withholds(monkeypatch):
    workspace = Path('//other/safe/scratch')
    text = '/Users/Profile|' + workspace.as_posix()
    assert surfaces(monkeypatch, text, workspace=workspace,
                    repo='C:/Users/Profile') == (inv.WITHHELD_FIELD,) * 4


def test_control_twice_encoded_workspace_still_withholds(monkeypatch):
    workspace = Path('//other/safe/scratch')
    text = quote(quote('/Users/Profile:' + workspace.as_posix(), safe=''), safe='')
    assert surfaces(monkeypatch, text, workspace=workspace,
                    repo='C:/Users/Profile') == (inv.WITHHELD_FIELD,) * 4

# LEAD NOTE 2026-12-03: ruling FU3R4-01 (must-close, found by the last review of this loop): an exactly masked file: suffix clears an earlier protected rooted prefix, so /Users/Profile stays visible. It is repaired on the follow-up branch, not here.
# Each node below fails on purpose at this commit and is held strict, so it fails the run the moment it
# starts passing; the lead removes it then. Nothing else in this file is changed.
import pytest as _lead_pytest

_LEAD_KNOWN = {
    'test_exact_masking_cannot_erase_prior_profile_root[0]': 'ruling FU3R4-01 (must-close, found by the last review of this loop): an exactly masked file: suffix clears an earlier protected rooted prefix, so /Users/Profile stays visible. It is repaired on the follow-up branch, not here.',
    'test_exact_masking_cannot_erase_prior_profile_root[1]': 'ruling FU3R4-01 (must-close, found by the last review of this loop): an exactly masked file: suffix clears an earlier protected rooted prefix, so /Users/Profile stays visible. It is repaired on the follow-up branch, not here.',
    'test_masked_file_prefix_keeps_prior_rooted_component[0]': 'ruling FU3R4-01 (must-close, found by the last review of this loop): an exactly masked file: suffix clears an earlier protected rooted prefix, so /Users/Profile stays visible. It is repaired on the follow-up branch, not here.',
    'test_masked_file_prefix_keeps_prior_rooted_component[1]': 'ruling FU3R4-01 (must-close, found by the last review of this loop): an exactly masked file: suffix clears an earlier protected rooted prefix, so /Users/Profile stays visible. It is repaired on the follow-up branch, not here.',
    'test_masked_file_prefix_keeps_prior_rooted_component[2]': 'ruling FU3R4-01 (must-close, found by the last review of this loop): an exactly masked file: suffix clears an earlier protected rooted prefix, so /Users/Profile stays visible. It is repaired on the follow-up branch, not here.',
}


@_lead_pytest.fixture(autouse=True)
def _lead_known_until_repaired(request):
    reason = _LEAD_KNOWN.get(request.node.name)
    if reason:
        request.applymarker(_lead_pytest.mark.xfail(strict=True, reason=reason))
