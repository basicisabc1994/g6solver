"""Finite mutation audit against committed controls, excluding meta-mutants."""
import json
from pathlib import Path
from types import ModuleType
import sys
import pytest
from tests._review_clarityfu2.test_mutation_audit import cases
from tests._review_clarityfu4.test_mutation_audit import MUTANTS as PREVIOUS
from tests.harness import test_asserted_report as original
from tests.harness import test_clarity_parity_method as method
from tests.harness import test_clarity_parity_identity as identity
from tests.harness import test_clarity_parity_cfr4 as cfr4
from tests._review_clarityfu1 import test_parity_gaps as fu1
from tests._review_clarity4 import test_parity_method as c4
from tests._review_clarityfu2 import test_method_gaps as fu2
from tests._review_clarityfu3 import test_method_gaps as fu3
from tests._review_clarityfu4 import test_method_gaps as fu4

ROOT = Path(__file__).resolve().parents[2]
SOURCE = Path(original.__file__).read_text(encoding='utf-8')
NEW = [
 ('C01', 'value = tail.rstrip().removesuffix(".")', 'value = tail.split(".", 1)[0]', 'restore interior-period truncation'),
 ('C02', 'value = tail.rstrip().removesuffix(".")', 'value = tail.rstrip()', 'keep sentence period in value'),
 ('C03', '"- **Found:** no reviewer\'s test failed on the patch.",', '', 'remove empty nonfinding form'),
 ('C04', '"- **Fixed:** review <number>: <value>; its test passes now.",', '', 'remove Fixed framing'),
 ('C05', '"- **Masked:** G6 put <redaction> in place of <number> value that look like secrets before the reviewer "\n        "read the patch, so none was sent, and none was reviewed.",', '', 'remove singular masking'),
 ('C06', '"did not run again, so nothing shows it is fixed.")', '"UNKNOWN")', 'remove unrun Open tail'),
 ('C07', '"ran, but the case that failed did not pass, so nothing shows it is fixed.",', '"UNKNOWN",', 'remove not-passed Open tail'),
 ('C08', '"ran, but a case could not be judged, so nothing shows it is fixed.",', '"UNKNOWN",', 'remove unjudged Open tail'),
 ('C09', '("established no finding", "its failing cases are notes under the parent rule")', '("UNKNOWN", "UNKNOWN")', 'remove notes-only form'),
 ('C10', '("showed no failure", "a case of its test could not be judged: <value>")', '("UNKNOWN", "UNKNOWN")', 'remove unjudged nonfinding'),
 ('C11', '("showed no failure", "its test passes on the patch")', '("UNKNOWN", "UNKNOWN")', 'remove passing nonfinding'),
 ('C12', '("showed no failure", "it wrote no test")', '("UNKNOWN", "UNKNOWN")', 'remove no-test nonfinding'),
 ('C13', '("showed no failure", "its test showed nothing")', '("UNKNOWN", "UNKNOWN")', 'remove no-evidence nonfinding'),
 ('C14', 'elif frame.startswith(("- **Open:**", "- **Fixed:**",', 'elif frame.startswith(("- **Open:**",', 'remove Fixed position'),
 ('C15', 'names = ["n", "rule"]', 'names = ["n", "file"]', 'wrong Fixed rule identity'),
 ('C16', 'check_frame = re.sub(r"(?<![\\w.-])\\d+(?![\\w.])", "<number>", check_frame)', 'pass', 'omit run-name number normalisation'),
 ('C17', 'if (\n                            "reported verdict:" in plain)', 'if False', 'use observed parser for asserted run'),
 ('C18', 'structural = re.sub(span_pattern, "<value>", raw)', 'structural = raw', 'allow code spans to attribute'),
 ('C19', 'structural = re.sub(r"((?:(?:Observed|Reported) )?(?:source digest|note digest)(?:: | is )).*",\n                            r"\\1<value>", structural, flags=re.I)', 'pass', 'allow plain digest values to attribute'),
 ('C20', 'if structural.startswith("- **Tested:**") and kind == "run":', 'if False:', 'use broad attribution for run name'),
 ('C21', 'return bool(re.search(r"\\breported\\b|\\breports\\b|G6 did not run it", structural, re.I))', 'return True', 'accept every attribution'),
 ('C22', 'return (field == ("run-check", 0) and entry[0] == detail and detail == detail.strip()', 'return (entry[0] == detail and detail == detail.strip()', 'allow inert exception in every field'),
 ('C23', 'and bool(_INERT.fullmatch(detail)))', 'and True)', 'allow unsafe run names unfenced'),
 ('C24', 'and detail == detail.strip()', '', 'allow padded inert exception'),
 ('C25', 'field == ("run-check", 0)', 'False', 'remove inert exception'),
 ('C26', 'and not any(detail in entry[0] and inert_counterpart(field, entry[0], entry)', 'and not any(False and inert_counterpart(field, entry[0], entry)', 'remove record-level inert exception'),
 ('C27', 'assert any(attributed(line) for line in reported.splitlines()),', 'assert True,', 'remove record attribution'),
 ('C28', 'assert any(entry[1] or inert_counterpart(field, detail, entry) for entry in matching),', 'assert True,', 'remove field fence'),
 ('C29', 'assert record != "loop" or any(attributed(entry[2]) for entry in matching if entry[1]),', 'assert True,', 'remove field attribution'),
 ('C30', 'assert any(attributed(line)\n                       or record != "loop"', 'assert any(True\n                       or record != "loop"', 'remove per-detail attribution'),
 ('C31', 'entry[0] == detail and detail == detail.strip()', 'True and detail == detail.strip()', 'omit inert entry equality'),
]
MUTATIONS = list(PREVIOUS) + NEW
MODULES = (method, identity, cfr4, fu1, c4, fu2, fu3, fu4)
META = {'test_cfr3_non_equivalent_method_mutants_are_killed', 'test_cfr4_non_equivalent_survivors_are_killed'}

@pytest.mark.parametrize('mid,old,new,description', MUTATIONS, ids=[m[0] for m in MUTATIONS])
def test_mutation_audit(mid, old, new, description):
    result = dict(id=mid, description=description, status='anchor removed', killed_by=None)
    if old in SOURCE:
        source = SOURCE.replace(old, new)
        path = ROOT / '.review/mut' / (mid + '-fu2r1.py')
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding='utf-8')
        mutant = ModuleType('method_' + mid)
        mutant.__file__ = str(path)
        exec(compile(source, str(path), 'exec'), vars(mutant))
        result.update(status='survived', line=SOURCE[:SOURCE.index(old)].count('\n') + 1)
        for module in (mutant, *MODULES):
            for name, fn, params in cases(module):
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
    (ROOT / '.review/mut' / (mid + '-fu2r1-result.json')).write_text(json.dumps(result, indent=2), encoding='utf-8')
    print(json.dumps(result))


CONTROLS = [row for row in cases(cfr4) if row[0] not in META]

@pytest.mark.parametrize('name,fn,params', CONTROLS, ids=[name+str(p) for name, _, p in CONTROLS])
def test_cfr4_controls_reach_real_renderer(monkeypatch, name, fn, params):
    reached = set()
    previous = sys.getprofile()
    def profile(frame, event, arg):
        path = frame.f_code.co_filename.replace('\\', '/')
        if event == 'call' and path.endswith('src/g6/harness/patch_report.py'):
            if frame.f_code.co_name in ('render', 'completion_report'):
                value = frame.f_locals.get('assessment', frame.f_locals.get('loop', {}))
                reached.add(value.get('evidence_status'))
    sys.setprofile(profile)
    try:
        fn(**dict(params, monkeypatch=monkeypatch))
    finally:
        sys.setprofile(previous)
    assert reached == {'asserted', 'observed_by_g6'}, (name, params, reached)
