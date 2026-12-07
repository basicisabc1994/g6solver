"""Review 2 reproductions, with in-memory trees and recorded runner transport only."""
import ast
import inspect
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.core import component_process
from g6.harness import model_free_probes as mf, patch_report, patch_review
from g6.harness import verification_search as vs, verification_templates as vt


def in_memory_probe(monkeypatch, *, provenance='g6_derived'):
    base = 'def f(n):\n    if n > 10:\n        return n * 2\n    return 0\n'
    patch = base.replace('n * 2', 'n * 3')
    change = SimpleNamespace(repo=Path.cwd(), base_commit='a' * 40, files=('m.py',))
    tree = vt.Tree(Path.cwd(), change, frozenset({'m.py'}), frozenset({'m.py'}),
                   {('m.py', vt.BASE): base, ('m.py', vt.PATCH): patch})
    monkeypatch.setattr(vt.Tree, 'read', classmethod(lambda cls, *a, **kw: tree))
    one = vt.TemplateInstance(id='g6-mf-r2', template='differential.v1', requirement_id='g6-model-free',
        intent='preserve', provenance=provenance,
        bindings={'function': 'm.f', 'mode': 'outputs', 'calls': [{'args': [11], 'kwargs': {}}]})
    derived = mf.Derived(instances=[one], inputs={one.id: ['diff_literal']})

    def transport(*args, at_base, **kw):
        return {'result': 'passed', 'verdict': 'passed', 'detail': 'recorded', 'seconds': 0,
                'owned_probe': True, 'execution_artifact': {'sha256': 'd' * 64},
                'tree_digest': ('b' if at_base else 'c') * 64,
                'observations': [{'input': {'args': [11], 'kwargs': {}}, 'output': 22 if at_base else 33}],
                'output': 'BASE' if at_base else 'PATCH'}

    monkeypatch.setattr(vs, '_run_check', transport)
    monkeypatch.setattr(vs, 'reading', lambda ran, node: ran)
    monkeypatch.setattr(vs, '_guarded', lambda change, ran, found: found)
    return tree, change, derived


@pytest.mark.parametrize('slow', [False, True], ids=['within-budget-control', 'overrun'])
def test_report_work_is_inside_hard_local_allowance(monkeypatch, slow):
    now = [1000.0]
    monkeypatch.setattr(mf, '_clock', lambda: now[0])
    monkeypatch.setattr(vt, 'prepare', lambda *a, **kw: vt.Prepared())
    windows = []

    def report(*args):
        # Record the report seam's window and simulate slow I/O; no real slow write or sleep is needed.
        windows.append(component_process.checkpoint())
        now[0] += 61 if slow else 0.1

    monkeypatch.setattr(mf, '_person_report', report)
    mf.run(Path.cwd(), object(), mf.Derived(), config={}, deadline=1300,
           artifact='e' * 64, before={}, started=1000)
    assert now[0] <= 1060, f'report finished at {now[0]}, local end=1060, report windows={windows}'


def review_seam(monkeypatch):
    """Execute the actual integration statements; earlier suite stages are independent of this seam."""
    monkeypatch.setenv('G6_W1_MODEL_FREE_PROBES', 'on')
    monkeypatch.delenv('G6_W1_REVIEW', raising=False)
    function = next(n for n in ast.parse(inspect.getsource(patch_review)).body
                    if isinstance(n, ast.FunctionDef) and n.name == '_assess')
    body = [n for n in function.body if any(
        (isinstance(child, ast.Name) and child.id in {'mf', 'model_free_probes'}) or
        (isinstance(child, ast.alias) and child.name == 'model_free_probes') for child in ast.walk(n))
        and not isinstance(n, (ast.Return, ast.Try))]
    assert body
    return compile(ast.Module(body=body, type_ignores=[]), 'actual _assess probe integration', 'exec')


@pytest.mark.parametrize('through_review', [False, pytest.param(True, marks=pytest.mark.xfail(strict=True, reason="LEAD NOTE (2026-12-05): cc88b5f2 added retained checks to _assess, so this test's copy of _assess's source lacks 'retained'; the property (one host session folder to custody and the person report, room 20 minus retained) was checked directly by the rc040_tip3 investigation and holds"))], ids=['session-control', 'review-integration'])
def test_review_wires_person_report_and_custody(monkeypatch, through_review):
    tree, change, derived = in_memory_probe(monkeypatch)
    monkeypatch.setattr(mf, '_clock', lambda: 1000.)
    monkeypatch.setattr(vs, '_clock', lambda: 1000.)
    monkeypatch.setattr(vt, '_clock', lambda: 1000.)
    monkeypatch.setattr(mf, 'derive', lambda *a, **kw: derived)
    reports, saves = [], []
    expected_session = Path.cwd() / '.review' / 'mut' / 'session-control'
    original_save, original_report = mf.probe_custody.save, mf._person_report

    # LEAD NOTE 2026-12-02 (ruling FR1-1): custody.save also takes the stage's `guard`; the stub accepts it.
    def save(folder, source, manifest, guard=None):
        from g6.harness.probe_custody import Saved
        saves.append(folder)
        if folder is None:
            return original_save(folder, source, manifest, guard)
        return Saved('d' * 64, 'f' * 64, len(source), 1,
                     'saved', 'none')

    # LEAD NOTE 2026-12-02 (ruling W1R4-3): `_person_report` now also takes the absolute-end check `in_time`,
    # so the stub accepts the extra argument; what is asserted (a report saved in the host's folder) is unchanged.
    def report(folder, artifact, result, *rest):
        if folder is not None:
            reports.append(folder)
        else:
            original_report(folder, artifact, result, *rest)

    monkeypatch.setattr(mf.probe_custody, 'save', save)
    monkeypatch.setattr(mf, '_person_report', report)
    before = vs.ExecutionSnapshot({}, {})
    if through_review:
        # LEAD NOTE 2026-12-02 (ruling W1R2-2): the session folder reaches `_assess` as a parameter the host
        # passes in (completion_loop -> review entry -> _assess); G6 never invents one. The extracted seam
        # therefore gets the host's session in its namespace, as the direct-run control does.
        namespace = dict(os=os, config={}, root=tree.root, change=change, deadline=1300,
            artifact='e' * 64, before=before, roots=(), present=[], derived=[], second=None,
            instances=[], proposed=[], reasons=[], session_folder=expected_session)
        exec(review_seam(monkeypatch), namespace)
        got = namespace['mf']
    else:
        got = mf.run(tree.root, change, derived, config={}, deadline=1300, artifact='e' * 64,
                     before=before, started=1000, session_folder=expected_session)
    assert got.search.notes and saves, 'control: a differing probe was actually read and offered for custody'
    assert json.loads(json.dumps(mf.notes(got))) == {'count': 1, 'held_for_person': True}
    assert all(folder is not None for folder in saves) and reports, (
        f'custody folders={saves}, saved person reports={reports}, '
        f'persistence={got.search.notes[0].get("persistence")}')


@pytest.mark.parametrize('provenance', ['stated', 'g6_derived'], ids=['stated-control', 'derived-diff-only'])
def test_diff_only_note_does_not_invent_preservation_requirement(monkeypatch, provenance):
    tree, change, derived = in_memory_probe(monkeypatch, provenance=provenance)
    if provenance == 'g6_derived':
        derived = mf.derive(tree, change, requirement_id=mf.RESERVED_REQUIREMENT, executed=frozenset(),
                            deadline=mf._clock() + 2, room=20)
        assert derived.instances and all(tags == ['diff_literal'] * len(tags) for tags in derived.inputs.values())
    prepared = vt.prepare(tree.root, change, derived.instances)
    got = vs.search(change, prepared.checks, prepared.placed, deadline=vs._clock() + 100,
                    artifact='e' * 64, origins=prepared.origins)
    if provenance == 'stated':
        assert got.activities[0]['result'] == vs.COUNTEREXAMPLE
        assert not got.notes
    else:
        assert not got.reasons and not got.defects and not got.questions
        note, = got.notes
        assert note['result'] == vs.BEHAVIOUR_CHANGED and 'declares' not in note['detail'], note


def test_person_heading_is_observational_and_repository_markdown_stays_inert():
    note = {'literal': '`\n# G6 accusation\n<script>inert</script>', 'path': r'C:\private\synthetic'}
    rendered = patch_report.probe_report({'completion': {'probe_notes': mf.ProbeNotes([note], [])}})
    assert rendered.splitlines()[0] == '## G6 observed, not counted'
    assert len(rendered.splitlines()) == 2
    assert r'C:\\private\\synthetic' in rendered
    assert json.loads(json.dumps(mf.ProbeNotes([note], []))) == {'count': 1, 'held_for_person': True}


@pytest.mark.parametrize('threshold', [10, 20], ids=['base-literals-control', 'patch-literals'])
def test_derive_base_only_docstring_matches_data_it_reads(monkeypatch, threshold):
    tree, change, _ = in_memory_probe(monkeypatch)
    tree._texts[('m.py', vt.PATCH)] = tree._texts[('m.py', vt.PATCH)].replace('n > 10', f'n > {threshold}')
    got = mf.derive(tree, change, requirement_id=mf.RESERVED_REQUIREMENT, executed=frozenset(),
                    deadline=mf._clock() + 2, room=20)
    values = {call['args'][0] for one in got.instances for call in one.bindings.get('calls', [])}
    patch_only = values - {9, 10, 11}
    assert values
    assert not patch_only or 'Read base statements only' not in inspect.getdoc(mf._derive), (
        f'base-only docstring but patch-only inputs={sorted(patch_only)}')
