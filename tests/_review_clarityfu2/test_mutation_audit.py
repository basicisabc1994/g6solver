"""Mutation audit of Repair 1's parity-method lines, using committed checks."""
import itertools
import json
from pathlib import Path
from types import ModuleType
import pytest
from tests.harness import test_asserted_report as original
from tests.harness import test_clarity_parity_method as controls
from tests._review_clarityfu1 import test_parity_gaps as old_controls
from tests._review_clarity4 import test_parity_method as older_controls

ROOT = Path(__file__).resolve().parents[2]
SOURCE = (ROOT / 'tests/harness/test_asserted_report.py').read_text(encoding='utf-8')
MUTANTS = [
 ('M01', 'if review_count == 2:', 'if False:', 'disable the two-review fixture'),
 ('M02', 'n=149, verdict="none", told="", masked=0', 'n=149, verdict="defect", told="", masked=0', 'use repeated verdicts in fixture'),
 ('M03', 'identity[:2]', 'identity[:1]', 'omit file from Note identity'),
 ('M04', 'note_counts[identity] = note_counts.get(identity, 0) + 1', 'note_counts[identity] = 1', 'collapse repeated Notes'),
 ('M05', 'group = ("note", *identity, note_counts[identity])', 'group = "loop"', 'merge Notes into loop'),
 ('M06', 'groups.setdefault(group, note_attribution)', 'groups.setdefault(group, "")', 'drop Note attribution seed'),
 ('M07', 'str(reviews[-1]["n"])', 'str(reviews[0]["n"])', 'give last error to first review'),
 ('M08', 'len(re.findall(span_pattern, line)) > 1', 'len(re.findall(span_pattern, line)) > 99', 'disable review error split'),
 ('M09', 'assert len(verdicts) == len(reviews),', 'assert True,', 'remove summary arity guard'),
 ('M10', 'assert re.fullmatch(r"- A reviewer from another model family read the patch "', 'assert True or re.fullmatch(r"- A reviewer from another model family read the patch "', 'remove summary framing guard'),
 ('M11', 'zip(reviews, verdicts, strict=True)', 'zip(reviews, reversed(verdicts), strict=True)', 'reverse summary verdict owners'),
 ('M12', 'group = ("review", match[1])', 'group = ("review", str(reviews[0]["n"]))', 'merge numbered review clauses'),
 ('M13', 'assert len(owners) == 1,', 'assert True,', 'remove masking ownership guard'),
 ('M14', 'group = ("review", str(owners[0]["n"]))', 'group = "loop"', 'misassign masking summary'),
 ('M15', 'if not line.strip():', 'if True:', 'skip residual inventory'),
 ('M16', 'if any(token in line for token in ("<value>", "<number>", "<origin>", "<check>")):', 'if False:', 'remove literal-placeholder guard'),
 ('M17', 'details.add(check)', 'pass', 'omit run name detail'),
 ('M18', 'if residual == frame or residual.startswith(frame + " "):', 'if residual.startswith(frame):', 'accept partial framing prefix'),
 ('M19', 'residual = residual[len(frame):].strip()', 'residual = ""', 'discard appended detail after framing'),
 ('M20', 'if "<value>" not in detail and "<number>" not in detail:', 'if True:', 'inventory synthetic placeholders as detail values'),
 ('M21', 'unrecognised.append(line)', 'pass', 'silently ignore unknown lines'),
 ('M22', 'assert not unrecognised,', 'assert True,', 'disable unknown-form assertion'),
 ('M23', 'or record != "loop"', 'or True', 'disable per-line loop attribution'),
 ('M24', 'or record != "loop"', 'or False', 'require per-line attribution in every clause'),
 ('M25', '"- **Note:** <value> (<value>): <value>.",', '"- **Note removed:** <value> (<value>): <value>.",', 'remove Note framing'),
 ('M26', '"## How the loop ran",', '"## How removed",', 'remove loop-heading framing'),
]

def cases(module):
    for name, fn in vars(module).copy().items():
        if not name.startswith('test_') or not callable(fn):
            continue
        marks = [m for m in getattr(fn, 'pytestmark', []) if m.name == 'parametrize']
        options = []
        for mark in marks:
            names = mark.args[0]
            names = [n.strip() for n in names.split(',')] if isinstance(names, str) else names
            values = []
            for row in mark.args[1]:
                vals = [row] if len(names) == 1 else row
                values.append(dict(zip(names, vals)))
            options.append(values)
        for rows in itertools.product(*options) if options else [()]:
            params = {k:v for row in rows for k,v in row.items()}
            yield name, fn, params

@pytest.mark.parametrize('mid,old,new,description', MUTANTS, ids=[m[0] for m in MUTANTS])
def test_changed_method_mutation_audit(mid, old, new, description):
    # LEAD NOTE 2026-12-02 (ruling CFR2): repair 2 rewrote the parity method; a mutant whose source line no longer
    # exists cannot be applied. Review 3 re-audits mutation coverage of the rewritten method.
    if old not in SOURCE:
        pytest.skip(f'{mid}: anchor removed by the CFR2 rewrite')
    assert old in SOURCE
    source = SOURCE.replace(old, new)
    path = ROOT / '.review/mut' / (mid + '-method.py')
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source, encoding='utf-8')
    mutant = ModuleType('method_' + mid)
    exec(compile(source, str(path), 'exec'), vars(mutant))
    killed = None
    errors = []
    # Run the actual committed controls against this method copy.
    for module in (mutant, controls, old_controls, older_controls):
        for name, fn, params in cases(module):
            # The remainder of asserted_report is outside this method's mutation boundary.
            if module is mutant and name not in (
                'test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer',
                'test_cf3_parity_checks_detail_location_fencing_and_attribution'):
                continue
            with pytest.MonkeyPatch.context() as mp:
                if module is not mutant:
                    mp.setattr(module, 'lane', mutant)
                if 'monkeypatch' in fn.__code__.co_varnames[:fn.__code__.co_argcount]:
                    params = dict(params, monkeypatch=mp)
                try:
                    fn(**params)
                except BaseException as exc:
                    if isinstance(exc, (KeyboardInterrupt, SystemExit)):
                        raise
                    killed = f'{module.__name__}::{name}[{params!r}]'
                    errors.append(type(exc).__name__ + ': ' + str(exc).splitlines()[0])
            if killed:
                break
        if killed:
            break
    result = {'id': mid, 'line': SOURCE[:SOURCE.index(old)].count('\n') + 1,
              'description': description, 'killed_by': killed, 'error': errors}
    (ROOT / '.review/mut' / (mid + '-result.json')).write_text(json.dumps(result, indent=2), encoding='utf-8')
    print(json.dumps(result))

CONTROL_CASES = list(cases(controls))
@pytest.mark.parametrize('name,fn,params', CONTROL_CASES,
                         ids=[name + '-' + '-'.join(map(str, params.values())) for name, _, params in CONTROL_CASES])
def test_committed_renderer_controls_reach_both_real_branches(name, fn, params):
    # LEAD NOTE 2026-12-02 (ruling CFR2): the CFR2 whole-Tested-line controls exercise the render() path, not
    # completion_report, so this completion-report trace cannot observe them. Review 3 audits them directly.
    if name.startswith('test_cfr2_whole_tested_line'):
        pytest.skip('CFR2 Tested-line control runs on render(), outside this completion-report trace')
    reports, failures = [], []
    real_method = original.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer
    with pytest.MonkeyPatch.context() as mp:
        def observed_method(*args, **kwargs):
            renderer = original.completion_report
            def traced(loop, review):
                text = renderer(loop, review)
                reports.append((loop['evidence_status'], text))
                return text
            with pytest.MonkeyPatch.context() as trace_mp:
                trace_mp.setattr(original, 'completion_report', traced)
                try:
                    return real_method(*args, **kwargs)
                except AssertionError as exc:
                    failures.append(str(exc))
                    raise
        mp.setattr(original, 'test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer', observed_method)
        fn(**dict(params, monkeypatch=mp))
    assert [status for status, _ in reports] == ['observed_by_g6', 'asserted']
    assert bool(failures) == (params.get('fault') != 'kept')
    print(json.dumps({'control': name, 'params': params, 'failure': failures}))
