"""Pure follow-up checks; no filesystem alias is fabricated or claimed."""
import pytest

from g6.core.ledger import digest
from g6.harness import memory_manifest as mm
from tests._review_w3a4.test_frozen_alias import SCOPE, bundle


@pytest.mark.parametrize('path', [
    'distill/HELD_OUT/cases.json',
    'distill/held_out.../cases.json',
    'distill/held_out . ./cases.json',
    'distill. /held_out/cases.json',
    'di\u017ftill/held_out/cases.json',  # long s casefolds to s
])
def test_frozen_normalized_spellings_are_refused(path):
    with pytest.raises(ValueError, match='frozen evaluator'):
        mm.validate_backup(bundle(path), SCOPE)
    with pytest.raises(ValueError, match='frozen evaluator'):
        mm.RetainedEntry(digest('entry'), (path,), '2025-01-01T00:00:00+00:00')


@pytest.mark.parametrize('path', [
    'distill/held_out::$DATA/cases.json',
    'distill/held_out/cases.json::$DATA',
    r'distill\held_out\cases.json',
    r'\\?\C:\home\distill\held_out\cases.json',
    '//?/C:/home/distill/held_out/cases.json',
    'distill//held_out/cases.json',
    'distill/./held_out/cases.json',
    'distill/../distill/held_out/cases.json',
    'd\u0131still/held_out/cases.json',  # dotless i does not pass the allowlist
])
def test_other_nonplain_or_nonallowlisted_spellings_are_refused(path):
    with pytest.raises(ValueError):
        mm.validate_backup(bundle(path), SCOPE)
    with pytest.raises(ValueError):
        mm.RetainedEntry(digest('entry'), (path,), '2025-01-01T00:00:00+00:00')


def test_control_short_name_text_is_accepted_without_claiming_it_is_an_alias():
    # Only the filesystem can establish an actual 8.3 alias. This proves lexical
    # admission alone; it does not establish that _path admits an existing alias.
    assert mm.validate_backup(bundle('distill/HELD_O~1/cases.json'), SCOPE)


def test_control_ordinary_distill_path_is_accepted():
    assert mm.validate_backup(bundle('distill/objects/check.json'), SCOPE)
