"""Review 2: punctuation is legal within protected Windows components."""
from pathlib import Path
from urllib.parse import quote, unquote

import pytest
from g6.harness import investigator as inv
from tests.harness.test_investigator_fail_closed import surfaces


def encoded(text, levels):
    for _ in range(levels):
        text = quote(text, safe='')
    return text


@pytest.mark.parametrize('name', ['Person(Name)', 'Person,Name', "Person'Name", 'Person;Name', 'Person=Name', 'Person[Name]'])
@pytest.mark.parametrize('levels', [0, 1, 2])
def test_d3_punctuation_inside_protected_component(monkeypatch, name, levels):
    root = f'C:/Review/{name}/project'
    text = encoded(root[2:], levels)
    # With no drive binding, D3 must withhold this exact protected body prefix.
    observed = surfaces(monkeypatch, text, workspace=Path('//other/safe/scratch'), repo=root)
    assert observed == (inv.WITHHELD_FIELD,) * 4, observed


@pytest.mark.parametrize('name', ['Person(Name)', 'Person,Name', "Person'Name", 'Person;Name', 'Person=Name', 'Person[Name]'])
def test_twice_encoded_protected_punctuation_root_with_workspace_drive(monkeypatch, name):
    root = f'C:/Review/{name}/project'
    text = encoded(root[2:], 2)
    observed = surfaces(monkeypatch, text, repo=root)
    assert all(root[2:].casefold() not in unquote(unquote(value)).casefold() for value in observed), observed


@pytest.mark.parametrize('name', ['Person(Name)', 'Person,Name', "Person'Name", 'Person;Name', 'Person=Name', 'Person[Name]'])
def test_raw_bound_punctuation_root_does_not_disclose(monkeypatch, name):
    root = f'C:/Review/{name}/project'
    observed = surfaces(monkeypatch, root[2:], repo=root)
    assert all(root[2:].casefold() not in value.casefold() for value in observed), observed


def test_control_plain_component_prefix_withholds(monkeypatch):
    assert surfaces(monkeypatch, '/Review/Person Name/project', workspace=Path('//other/safe/scratch')) == (inv.WITHHELD_FIELD,) * 4


def test_control_distinct_punctuation_component_keeps_text(monkeypatch):
    text = '/Review/Other(Name)/project'
    assert surfaces(monkeypatch, text, repo='C:/Review/Person(Name)/project') == (text,) * 4


@pytest.mark.parametrize('levels', [0, 1, 2, 'mixed'])
def test_protected_workspace_punctuation_root_is_not_public(monkeypatch, levels):
    root = 'C:/Review/Person(Name)/project'
    text = root[2:]
    if levels == 'mixed':
        text = text.replace('/Review/', '/Review%252f').replace('(', '%28')
    else:
        text = encoded(text, levels)
    observed = surfaces(monkeypatch, text, workspace=Path(root), repo='C:/repo')
    assert all(root[2:].casefold() not in unquote(unquote(value)).casefold() for value in observed), observed


def test_control_punctuation_workspace_drive_root_is_withheld(monkeypatch):
    root = 'C:/Review/Person(Name)/project'
    observed = surfaces(monkeypatch, root, workspace=Path(root), repo='C:/repo')
    assert all(root.casefold() not in value.casefold() for value in observed), observed

