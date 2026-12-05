"""Finite, recorded mutation audit; passing audit nodes do not imply kills."""
import json
from pathlib import Path
from types import ModuleType
import sys
import pytest
from tests._review_clarityfu2r1 import test_audit as prior
from tests._review_clarityfu2r1 import test_candidates as r1
from tests.harness import test_clarity_parity_cfr5 as cfr5

ROOT = Path(__file__).resolve().parents[2]
SOURCE = Path(prior.original.__file__).read_text(encoding='utf-8')
NEW = [
 ('D01', 'if kind != "run":', 'if True:', 'disable full run-name extractor'),
 ('D02', 'lambda match: "\\0" * len(match[0])', 'lambda match: " " * len(match[0])', 'erase run suffix span sentinels'),
 ('D03', '(?P<check>.+): ', '(?P<check>.+?): ', 'use lazy full-name match'),
 ('D04', 'for reported, prefix in ((True, assertion), (False, "")):', 'for reported, prefix in ((False, ""), (True, assertion)):', 'choose observed run suffix first'),
 ('D05', 'line[match.start("check"):match.end("check")]', 'line[match.start("check"):match.end("check")].split(": ")[0]', 'truncate complete run name at first colon'),
 ('D06', 'match.end("check") + 2, reported)', 'match.end("check") + 2, False)', 'give asserted run observed field names'),
 ('D07', 'match.end("check") + 2, reported)', 'match.end("check"), reported)', 'include name colon in attribution suffix'),
 ('D08', 'return None\n\n    # Fixed framing', 'return ("invented", 0, False)\n\n    # Fixed framing', 'accept unrecognised run suffix'),
 ('D09', 'check = run_field(line)\n                assert check', 'check = None\n                assert check', 'remove displayed full-name extraction'),
 ('D10', 'residual = "- **Tested:** <check>" + residual[len("- **Tested:** ") + len(check_frame):]', 'residual = "- **Tested:** <check>: <value>; isolation <value>; 0.0 seconds."', 'discard appended run detail'),
 ('D11', 'run = run_field(line) if family == "record" else None', 'run = None', 'remove positioned full-name extraction'),
 ('D12', 'outside_spans = " " * run[1] + outside_spans[run[1]:]', 'pass', 'scan run-name text as extension labels'),
 ('D13', 'text = run[0]', 'text = run[0].split(": ")[0]', 'truncate positioned full-name field'),
 ('D14', 'tokens = [t for t in tokens if t[0] >= run[1]]', 'pass', 'include inner name tokens as verdict fields'),
 ('D15', 'if run and run[2] else', 'if False else', 'always select observed run form'),
 ('D16', 'structural = re.sub(span_pattern, "<value>", raw[run[1]:])', 'structural = re.sub(span_pattern, "<value>", raw)', 'let run name enter attribution form'),
 ('D17', 'if enclosing and structural.startswith(enclosing):', 'if False:', 'remove enclosing attribution forms'),
 ('D18', 'structural[len(enclosing):]', 'structural', 'match assertion before enclosing record prefix'),
 ('D19', 'if extension:\n            return extension[1].lower().startswith("reported ")', 'if False:\n            return extension[1].lower().startswith("reported ")', 'remove matched extension attribution'),
 ('D20', 'return extension[1].lower().startswith("reported ")', 'return True', 'attribute every digest extension'),
 ('D21', 'r"[^;\\n]*?(?=[;.](?:\\s|$)|$)", r"\\1<value>", structural)', 'r"[^;\\n]*?(?=[;.](?:\\s|$)|$)", r"\\1<value>", structural) if False else structural', 'remove masking of all plain values'),
 ('D22', 'return bool(re.match(r"(?:- |  - )(?:Reported [^:;]+:|"\n                             r"The agent\'s reported reason for leaving the code unchanged:|"\n                             r"[Tt]he agent reports (?:review results;|probe results;|<value>|\\d+ passed))",\n                             structural))', 'return bool(re.search(r"reported|reports|G6 did not run it", structural, re.I))', 'restore unanchored broad attribution search'),
 ('D23', 'return bool(re.fullmatch(\n                r"the agent reports', 'return bool(re.search(\n                r"the agent reports', 'allow preceding text in run assertion suffix'),
 ('D24', 'if not run:\n                return False', 'if not run:\n                return True', 'attribute unparsed Tested records'),
 ('D25', 'return bool(re.fullmatch(\n                r"the agent reports', 'return bool(True or re.fullmatch(\n                r"the agent reports', 'accept every parsed run attribution suffix'),
]
MUTATIONS = prior.MUTATIONS + NEW
MODULES = (*prior.MODULES, cfr5, r1)
META = prior.META | {'test_real_two_masked_reviews_are_accepted'}


@pytest.mark.parametrize('mid,old,new,description', MUTATIONS, ids=[m[0] for m in MUTATIONS])
def test_mutation_audit(mid, old, new, description):
    result = dict(id=mid, description=description, status='anchor removed', killed_by=None)
    if old in SOURCE:
        source = SOURCE.replace(old, new)
        path = ROOT / '.review/mut' / (mid + '-fu2r2.py')
        path.write_text(source, encoding='utf-8')
        mutant = ModuleType('method_' + mid)
        mutant.__file__ = str(path)
        try:
            exec(compile(source, str(path), 'exec'), vars(mutant))
        except SyntaxError as exc:
            result.update(status='invalid', error=str(exc))
        else:
            result.update(status='survived', line=SOURCE[:SOURCE.index(old)].count('\n') + 1)
            for module in (mutant, *MODULES):
                for name, fn, params in prior.cases(module):
                    if name in META or (module is mutant and name not in (
                        'test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer',
                        'test_cf3_parity_checks_detail_location_fencing_and_attribution')):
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
                            result.update(status='killed', killed_by=module.__name__ + '::' + name + repr(params),
                                          error=type(exc).__name__ + ': ' + str(exc).splitlines()[0])
                    if result['killed_by']:
                        break
                if result['killed_by']:
                    break
    (ROOT / '.review/mut' / (mid + '-fu2r2-result.json')).write_text(json.dumps(result, indent=2), encoding='utf-8')
    print(json.dumps(result))


CONTROLS = [(module, name, fn, params) for module in (prior.cfr4, cfr5) for name, fn, params in prior.cases(module)]


@pytest.mark.parametrize('module,name,fn,params', CONTROLS, ids=[m.__name__ + '::' + n + str(p) for m, n, _, p in CONTROLS])
def test_lane_controls_reach_real_renderer(monkeypatch, module, name, fn, params):
    reached = set()
    previous = sys.getprofile()
    def profile(frame, event, arg):
        path = frame.f_code.co_filename.replace('\\', '/')
        if event == 'call' and path.endswith('src/g6/harness/patch_report.py') and frame.f_code.co_name in ('render', 'completion_report'):
            value = frame.f_locals.get('assessment', frame.f_locals.get('loop', {}))
            reached.add(value.get('evidence_status'))
    sys.setprofile(profile)
    try:
        fn(**dict(params, monkeypatch=monkeypatch))
    finally:
        sys.setprofile(previous)
    assert reached == {'asserted', 'observed_by_g6'}, (name, params, reached)
