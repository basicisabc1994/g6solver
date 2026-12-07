"""A pytest root below the repository must not erase an honest learning result."""
import pytest

from g6.harness import outcome_history as h, verification_search as vs
from g6.workforce import receipt_store as rs, repo_tests as rt
from tests.harness.test_learning_review4 import memory_stores, REPOSITORY
from tests.harness.test_proposed_checks import result


# LEAD NOTE 2026-12-02 (review lpfu3 F1, pre-existing at base, should fix): listed as the known limit review-lpfu3#1;
# the nested case is a strict expected failure, so it reports at once when the limit is fixed.
@pytest.mark.parametrize('rootdir', ['', pytest.param('tests', marks=pytest.mark.xfail(
    strict=True, reason='known limit review-lpfu3#1: nested pytest root loses the learning reading'))],
    ids=['control-repository-root', 'nested-pytest-root'])
def test_receipt_keeps_live_reading_when_pytest_root_is_nested(monkeypatch, rootdir):
    memory_stores(monkeypatch)
    monkeypatch.setattr(rs, '_executable', lambda _: {})
    # pytest emits IDs relative to its root; G6's canonical reader prefixes that root.
    leaf = 'test_edge.py::test_edge'
    requested = rootdir + '/' + leaf if rootdir else leaf
    raw = result([leaf])
    raw.update(rootdir=rootdir, completed=True)
    assert rt.read_report(raw).valid
    assert vs.reading(raw, requested)['result'] == 'passed'
    body = rs._body(started_at='s', finished_at='f', before={}, after={}, base_commit='', python='',
                    requested=[requested], found=raw)
    binding = rt._learning_binding(raw, [requested], repository=REPOSITORY, check_digests={})
    assert binding['readings'][requested]['result'] == 'passed'
    ident = rs._record(body, learning=binding)
    learned = rs.lookup_learning(ident, artifact_digest=body['source_before'])
    assert h._status(learned, requested) == (True, False), (body['tests'], learned['readings'])
