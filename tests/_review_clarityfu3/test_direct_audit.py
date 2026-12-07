"""Direct audit of the rewritten method and previously skipped render controls."""
import json
import sys
from pathlib import Path
from types import ModuleType
import pytest
from tests._review_clarityfu2.test_mutation_audit import cases
from tests.harness import test_asserted_report as original
from tests.harness import test_clarity_parity_method as controls
from tests._review_clarityfu1 import test_parity_gaps as old_controls
from tests._review_clarity4 import test_parity_method as older_controls
ROOT = Path(__file__).resolve().parents[2]
SOURCE = (ROOT / 'tests/harness/test_asserted_report.py').read_text(encoding='utf-8')
MUTANTS = [
 ('M15R', 'if not line:', 'if True:', 'skip residuals'),
 ('M16R', 'if any(token in plain for token in', 'if False and any(token in plain for token in', 'remove literal token guard'),
 ('M21R', 'unrecognised.append(raw)', 'pass', 'ignore unknown lines'),
 ('M26R', 'elif is_loop and raw == "## How the loop ran" and reviews and section == "":', 'elif False:', 'remove heading'),
 ('N01', 'remainder, section', '"", section', 'discard residual in append'),
 ('N02', 'raw == cards[card_index]', 'raw.startswith(cards[card_index])', 'accept card suffix'),
 ('N03', 'if raw == frame:', 'if raw.startswith(frame):', 'accept fixed framing suffix'),
 ('N04', 'and kind in ("run", "base-run", "activity") else "report")', 'and kind in ("run", "base-run", "activity") else "record")', 'merge report with record'),
 ('N05', 'assert re.fullmatch(r"- \\*\\*No clean review:\\*\\* <value>: <value>\\.",', 'assert True or re.fullmatch(r"- \\*\\*No clean review:\\*\\* <value>: <value>\\.",', 'remove no clean framing guard'),
 ('N06', 'elif line.startswith("  "):', 'elif False:', 'remove indentation branch'),
 ('N07', 'line[:match.start()] == "  - Reproduce: write its text (in "', 'True', 'broaden pointer exemption'),
 ('N08', 'if match.start() in framing_spans:\n                    return framing_spans[match.start()]', 'if match[2].startswith("assessment."):\n                    return "<value>"\n                if match.start() in framing_spans:\n                    return framing_spans[match.start()]', 'globally exempt assessment values'),
 ('N09', 'details.add(span)', 'pass', 'drop span inventory'),
 ('N10', 'details.update(re.findall(r"(?<![\\w.-])\\d+(?![\\w.])", plain))', 'pass', 'drop scalar inventory'),
 ('N11', 'assert len(words) == 4 and span == "python -m pytest " + shlex.quote(words[3]),', 'assert True,', 'remove command guard'),
 ('N12', 'candidates = (() if record == "report" or section == "What this loop does not show" else framing)', 'candidates = framing', 'allow framing everywhere'),
 ('N13', 'assert not missing, (kind, record,', 'assert True, (kind, record,', 'disable record presence'),
 ('N14', 'assert not unfenced, (kind, record,', 'assert True, (kind, record,', 'disable record fencing'),
 ('N15', 'reported = asserted_clauses.get(record, "")', 'reported = asserted', 'search globally'),
]

@pytest.mark.parametrize('mid,old,new,description', MUTANTS, ids=[m[0] for m in MUTANTS])
def test_rewritten_method_mutants(mid, old, new, description):
    assert old in SOURCE, (mid, old)
    source = SOURCE.replace(old, new)
    path = ROOT / '.review/mut' / (mid + '-method.py')
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source, encoding='utf-8')
    mutant = ModuleType('method_' + mid)
    exec(compile(source, str(path), 'exec'), vars(mutant))
    killed, error = None, None
    for module in (mutant, controls, old_controls, older_controls):
        for name, fn, params in cases(module):
            if module is mutant and name not in ('test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer', 'test_cf3_parity_checks_detail_location_fencing_and_attribution'):
                continue
            args = dict(params)
            with pytest.MonkeyPatch.context() as mp:
                if module is not mutant:
                    mp.setattr(module, 'lane', mutant)
                if 'monkeypatch' in fn.__code__.co_varnames[:fn.__code__.co_argcount]:
                    args['monkeypatch'] = mp
                try:
                    fn(**args)
                except (KeyboardInterrupt, SystemExit):
                    raise
                except BaseException as exc:
                    killed = f'{module.__name__}::{name}[{params!r}]'
                    error = type(exc).__name__ + ': ' + str(exc).splitlines()[0]
            if killed:
                break
        if killed:
            break
    result = dict(id=mid, line=SOURCE[:SOURCE.index(old)].count('\n') + 1, description=description, killed_by=killed, error=error)
    (ROOT / '.review/mut' / (mid + '-result.json')).write_text(json.dumps(result, indent=2), encoding='utf-8')
    print(json.dumps(result))

@pytest.mark.parametrize('placement', ['before-isolation', 'after-isolation', 'after-seconds'])
def test_skipped_tested_line_controls_reach_real_render(monkeypatch, placement):
    real_method = original.test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer
    reports, real_lines, failures = [], [], []
    def traced_method(*args, **kwargs):
        changed_render = original.render
        def traced_render(value):
            previous = sys.gettrace()
            def trace(frame, event, arg):
                if event == 'line' and frame.f_code.co_filename.replace('\\', '/').endswith('src/g6/harness/patch_report.py'):
                    real_lines.append((value['evidence_status'], frame.f_code.co_name, frame.f_lineno))
                return trace
            sys.settrace(trace)
            try:
                text = changed_render(value)
            finally:
                sys.settrace(previous)
            reports.append((value['evidence_status'], text))
            return text
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(original, 'render', traced_render)
            try:
                return real_method(*args, **kwargs)
            except AssertionError as exc:
                failures.append(str(exc))
                raise
    monkeypatch.setattr(original, 'test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer', traced_method)
    controls.test_cfr2_whole_tested_line_is_inventoried(monkeypatch, placement)
    assert [s for s, _ in reports] == ['observed_by_g6', 'asserted']
    assert 'Source digest: `future-digest-alpha`.' in reports[0][1]
    assert 'future-digest-alpha' not in reports[1][1]
    for status in ('observed_by_g6', 'asserted'):
        assert any(s == status and name == 'render' for s, name, _ in real_lines)
    assert failures and 'observed details missing' in failures[0]

