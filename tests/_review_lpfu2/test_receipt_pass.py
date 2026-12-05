"""Keep a real receipt unchanged while changing only its learning sidecar."""
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.harness import outcome_history as h, verification_search as vs
from g6.workforce import receipt_store as rs, repo_tests as rt
from tests.harness.test_learning_port_followup import FILE, SHA, SOURCE
from tests.harness.test_learning_review4 import memory_stores, REPOSITORY
from tests.harness.test_proposed_checks import result


@pytest.mark.parametrize('bare', [False, True], ids=['qualified', 'legacy-bare'])
@pytest.mark.parametrize('skipped', [False, True], ids=['control-pass', 'skipped-leaf'])
def test_exact_leaf_pass_requires_receipted_pass(monkeypatch, skipped, bare):
    memory_stores(monkeypatch)
    monkeypatch.setattr(rs, '_executable', lambda _: {})
    a, b = FILE + '::test_a', FILE + '::test_b'
    raw = result([a, b])
    raw['completed'] = True
    if skipped:
        raw['test_outcomes'][b]['call'] = 'skipped'
        raw.update(passed=1, not_passed=1, total=1)
    assert rt.read_report(raw).valid
    assert vs.reading(raw, b)['result'] == ('error' if skipped else 'passed')
    original = rs._body(started_at='s', finished_at='f', before={}, after={}, base_commit='b' * 40,
                        python='', requested=[FILE], found=raw)
    binding = rt._learning_binding(raw, [b], repository=REPOSITORY, check_digests={FILE: SHA})
    binding['readings'][b] = 'passed' if bare else {'result': 'passed', 'collection': False}
    ident = rs._record(original, learning=binding)
    learned = rs.lookup_learning(ident, artifact_digest=original['source_before'])
    assert rs.lookup(ident, artifact_digest=original['source_before']) == original
    h.record_stated(SimpleNamespace(repo=Path.cwd(), files=[]), {b: SOURCE},
                    [{'receipt': ident, 'provenance': 'stated'}], artifact=original['source_before'])
    assert h._status(learned, b) == ((False, False) if skipped else (True, False)), (
        original['result'], learned['readings'], [r['classification'] for r in h.read(Path.cwd()).rows])

