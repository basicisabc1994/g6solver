"""Frozen 68ca0eb presentation is the off-path text contract; no production import of the fixture."""
import copy
import inspect
from types import SimpleNamespace
from uuid import UUID

import pytest

from g6.harness import patch_report, patch_review
from tests.repair_question2.helpers import REQUIREMENTS, TASK, repo, stated
from tests.repair_question5 import guidance_68ca0eb as old_guidance, renderer_68ca0eb as old_report


TEXTS = ['café €', '# heading', '<result>', 'x > 0 & y < 3',
         'a\n b\r c\t d\x00 e\x7f f\x85 g\u2028 h\u2029',
         'Requirement: Scope: Rule: G6 observed: Answer:']


def strings(value, path=()):
    if isinstance(value, str):
        yield path, value
    elif isinstance(value, dict):
        for key, item in value.items():
            yield from strings(item, (*path, key))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from strings(item, (*path, index))


def _without_card(report):
    # rc030-card: the end-of-task card sits under the headline, and a reproduced finding says it is not labelled by
    # the person. The frozen renderer predates both, so the current report drops them before the comparison.
    lines = report.split('\n')
    labels = ('Checked', 'Caught', 'Repaired', 'Not checked', 'Needs you')
    if len(lines) > 5 and all(lines[i + 1].startswith(f'- **{label}:**') for i, label in enumerate(labels)):
        del lines[1:6]
    elif len(lines) > 1 and lines[1].startswith('- **Checked:**'):
        del lines[1]
    return '\n'.join(lines).replace(' Not labelled by you.', '')


@pytest.mark.parametrize('text', TEXTS)
def test_every_reply_and_report_text_field_matches_frozen_renderer(tmp_path, monkeypatch, text):
    root = repo(tmp_path)
    stated(monkeypatch)
    # LEAD NOTE 2026-12-06: as in repair_question6's full-reply test (its LEAD NOTEs of 2026-12-04, W5-1 and
    # W5-2), the frozen renderer predates 0.4.0's additive review parts, so they are off here: the model-free probes
    # (f86bd287), the advisory follow-up builder (716a4b2f, whose calls add "Cheapest next call" report lines) and the
    # proposer default (PR #30, whose skip is listed under "Tested"). The selected-test ledger (a25c1c6a) is asserted,
    # then set aside below.
    from g6.harness import resolution
    monkeypatch.setenv('G6_W1_MODEL_FREE_PROBES', 'off')
    monkeypatch.setattr(resolution, 'build', lambda *a, **k: [])
    original = patch_review._reply
    captured = []
    def capture(*args, **kwargs):
        captured.append((copy.deepcopy(args), copy.deepcopy(kwargs)))
        return original(*args, **kwargs)
    monkeypatch.setattr(patch_review, '_reply', capture)
    reply = patch_review.review_patch(root, task=TASK, requirements=[
        *REQUIREMENTS, {'id': 'R2', 'text': text, 'checks': []}], search={"propose": False})
    assert 'confirmed_expectations' not in reply['assessment']
    args, kwargs = captured[-1]
    bound = inspect.signature(original).bind(*args, **kwargs)
    bound.apply_defaults()
    # These slots are read from the real reply producer's signature and captured assessment, rather than a
    # hand-written replacement reply. Plant the same text in every guidance input and retain every text leaf.
    bound.arguments['reasons'] = [{**reason, 'detail': text} for reason in bound.arguments['reasons']]
    bound.arguments['unknowns'] = [text]
    bound.arguments['follow_ups'] = [text]
    bound.arguments['first_action'] = text
    bound.arguments['evaluated'] = [{**item, **{key: text for key in ('text', 'reason', 'suggested_test')}}
                                     for item in bound.arguments['evaluated']]
    args, kwargs = bound.args, bound.kwargs
    # Compare the request-ID field too, with the same external ID source on both render calls.
    monkeypatch.setattr(patch_review, 'uuid', SimpleNamespace(uuid4=lambda: UUID(int=1)))
    # The report states the seconds since the review started, to a tenth: both renders read one fixed instant.
    instant = bound.arguments['started'] + 1.0
    monkeypatch.setattr(patch_review, 'time', SimpleNamespace(monotonic=lambda: instant))
    reply = original(*args, **kwargs)
    monkeypatch.setattr(patch_review, '_one_line', old_guidance._one_line)
    monkeypatch.setattr(patch_report, 'render', old_report.render)
    frozen = original(*args, **kwargs)
    # PROPOSED LEAD NOTE 2026-12-06: 63c7bd43 the audit's loading line (the recorded run gives no loading record) now
    # comes from scope.selection_audit, which the planted unknowns above no longer replace, so it stays in the ledger.
    selected = ("\n\nSelected tests (static imports; dynamic imports, plugins and importlib are not seen; "
                "safety ceiling 10000 files to bound process overhead):\n"
                "- `test_calc.py (imports distance 1, names)`\n"
                "- `test_calc.py: changed-code loading unknown; not counted`")
    assert reply['assessment']['report'].endswith(selected)
    reply['assessment']['report'] = reply['assessment']['report'].removesuffix(selected)
    reply['assessment']['report'] = _without_card(reply['assessment']['report'])
    assert dict(strings(reply)) == dict(strings(frozen))


@pytest.mark.parametrize('text', TEXTS)
def test_ordinary_report_code_fields_equal_frozen_fixture(text):
    assert patch_report.code(text) == old_report.code(text)
