"""Unit-level hook captures; no pytest runner, filesystem, host, or model boundary is replaced."""
import ast
import io
import json
from types import SimpleNamespace

import pytest

from g6.harness import outcome_history as h
from g6.workforce import receipt_store as rs, repo_tests as rt
from tests.harness.test_learning_review4 import memory_stores, REPOSITORY


def producer():
    captures = []

    class Sink(io.StringIO):
        def __exit__(self, *args):
            captures.append(self.getvalue())
            return super().__exit__(*args)

    tree = ast.parse(rt._BOOT)
    counted = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == '_Counted')
    namespace = {'json': json, 'counted': 'in-memory-hook-capture', 'open': lambda *a, **k: Sink()}
    exec(compile(ast.Module(body=[counted], type_ignores=[]), '<actual _Counted hook class>', 'exec'), namespace)
    return namespace['_Counted'](), captures


@pytest.mark.parametrize('case', ['pass', 'parameter', 'setup-error', 'teardown-error', 'skip', 'xfail',
                                 'interrupt', 'crash', 'duplicate', 'collection-error'])
def test_receipt_phase_facts_follow_actual_producer_hooks(monkeypatch, case):
    memory_stores(monkeypatch)
    monkeypatch.setattr(rs, '_executable', lambda _: {})
    counter, captures = producer()
    node = 'test_edge.py::test_edge' + ('[p::q][2]' if case == 'parameter' else '')
    session = SimpleNamespace(config=SimpleNamespace(rootpath='', rootdir=''),
                              items=[SimpleNamespace(nodeid=node)], exitstatus=0)
    counter.pytest_sessionstart(session)
    counter.pytest_itemcollected(session.items[0])
    counter.pytest_collection_finish(session)
    if case == 'collection-error':
        session.exitstatus = 2
        counter.pytest_collectreport(SimpleNamespace(nodeid='test_other.py', skipped=False, failed=True,
                                                     longrepr='ImportError: missing fixture module'))
    else:
        phases = {'setup': 'passed', 'call': 'passed', 'teardown': 'passed'}
        if case == 'setup-error':
            phases = {'setup': 'failed', 'teardown': 'passed'}
        elif case == 'teardown-error':
            phases['teardown'] = 'failed'
        elif case in ('skip', 'xfail'):
            phases['call'] = 'skipped'
        elif case == 'interrupt':
            phases.pop('teardown')
        for phase, outcome in phases.items():
            report = SimpleNamespace(nodeid=node, when=phase, outcome=outcome, failed=outcome == 'failed',
                                     longrepr='phase error', wasxfail='expected' if case == 'xfail' else None)
            counter.pytest_runtest_logreport(report)
            if case == 'duplicate' and phase == 'call':
                counter.pytest_runtest_logreport(report)
        if case in ('setup-error', 'teardown-error'):
            session.exitstatus = 1
        elif case == 'interrupt':
            session.exitstatus = 2
        elif case == 'crash':
            session.exitstatus = 3
    if case != 'crash':
        counter.pytest_sessionfinish(session)
    counts = {'passed': int(case in ('pass', 'parameter', 'teardown-error', 'crash'))}
    progress = rt._progress(counts, SimpleNamespace(read_text=lambda **kwargs: captures[-1]))
    raw = {key: value for key, value in progress.items() if key in rt.REPORT_FIELDS}
    raw.update(verdict=('passed' if session.exitstatus == 0 else 'failed' if session.exitstatus == 1
                        else 'collection_error' if case == 'collection-error' else 'crashed'), said='', output='',
               completed=session.exitstatus in (0, 5) and progress['expected'] is not None
                         and progress['expected'] == progress['finished'])
    if case in ('interrupt', 'duplicate'):
        with pytest.raises(ValueError, match='G6_E_TEST_REPORT_UNKNOWN'):
            rs._body(started_at='s', finished_at='f', before={}, after={}, base_commit='', python='',
                     requested=[node], found=raw)
        return
    assert rt.read_report(raw).valid, raw
    body = rs._body(started_at='s', finished_at='f', before={}, after={}, base_commit='', python='',
                    requested=[node], found=raw)
    observed = json.loads(captures[-1])['test_outcomes'].get(node, {})
    assert body['test_outcomes'][node] == {p: observed.get(p, 'not_run') for p in rt.REPORT_PHASES}
    ident = rs._record(body, learning={'repository_id': REPOSITORY,
                                      'readings': {node: {'result': 'passed', 'collection': False}}})
    learned = rs.lookup_learning(ident, artifact_digest=body['source_before'])
    assert h._status(learned, node) == (case in ('pass', 'parameter'), False)
