"""Behavioral checks that the two specifically named revision pins reject a bad revision.

Run with the copied source at .review/mut/base/src; no production file is edited.
"""
import importlib.util
from pathlib import Path

import pytest

from g6.core import cloud_consent as policy
from tests._review_mdnofu2.test_fallback_veto import state  # noqa: F401 - shared offline isolation fixture

ROOT = Path(__file__).resolve().parents[2]
CASES = [
    ('tests/_review_mdno2/test_s2_checked_and_found_sound.py',
     'test_an_exact_grant_withdrawn_by_a_later_no_refuses_its_supplied_bytes'),
    ('tests/_review_mdno3/test_s3_sx_exact_negatives.py',
     'test_the_withdrawn_marker_never_reaches_the_grants_listing_or_a_ledger_row'),
]


def load(rel):
    spec = importlib.util.spec_from_file_location('review_pin_' + Path(rel).stem, ROOT / rel)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def corrupt_withdrawal_revision(monkeypatch):
    assert '.review' in policy.__file__, 'runtime mutation must use the permitted source copy'
    decisions = policy._decisions

    def wrong_revision(ledger):
        rows = decisions(ledger)
        return {key: {**row, 'entry_sha256': 'f' * 64} if row['kind'] == 'withdrawn' else row
                for key, row in rows.items()}

    monkeypatch.setattr(policy, '_decisions', wrong_revision)


@pytest.mark.parametrize('rel,name', CASES, ids=['mdno2-pin', 'mdno3-pin'])
def test_control_named_pin_passes_without_revision_mutation(rel, name):
    getattr(load(rel), name)()


@pytest.mark.parametrize('rel,name', CASES, ids=['mdno2-pin', 'mdno3-pin'])
def test_named_pin_must_reject_wrong_withdrawal_revision(monkeypatch, rel, name):
    corrupt_withdrawal_revision(monkeypatch)
    with pytest.raises(AssertionError):
        getattr(load(rel), name)()


def test_control_strengthened_alias_pin_rejects_same_revision_mutation(monkeypatch):
    corrupt_withdrawal_revision(monkeypatch)
    with pytest.raises(AssertionError):
        load('tests/core/test_model_default_no_repair1.py').test_n1_alias_grant_is_withdrawn(Path.cwd())
