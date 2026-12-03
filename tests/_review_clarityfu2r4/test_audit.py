"""Finite audit of source-copy mutants; semantic controls are committed tests only."""
import json
import hashlib
from pathlib import Path
from types import ModuleType
import sys
import pytest
from tests._review_clarityfu2r2 import test_audit as prior
from tests._review_clarityfu2r2 import test_candidates as r2
from tests._review_clarityfu2r3 import test_candidates as r3
from tests._review_clarityfu2r3 import test_boundaries as b3

ROOT = Path(__file__).resolve().parents[2]
SOURCE = (ROOT / 'tests/harness/test_asserted_report.py').read_text(encoding='utf-8')
EXTRA = [
 ('E01', 'or line.startswith("- **No clean review:** a review failed: ")', '', 'omit fixed-reason error split'),
 ('E02', 'r"- \\*\\*No clean review:\\*\\* a review failed: <value>\\."', 'r"UNKNOWN"', 'reject fixed-reason split grammar'),
 ('E03', '"- **No clean review:** a review failed", "- **No clean review:** a review failed.",', '', 'remove fixed-reason framing'),
 ('E04', 'the test process crashed \\((?P<crashed>\\0+)\\), so this run counts neither way|', 'UNKNOWN \\((?P<crashed>\\0+)\\), so this run counts neither way|', 'reject real crash suffix while preserving group identity'),
 ('E05', 'r"passed by pytest\'s own count, but the process exited with an error afterwards "', 'r"UNKNOWN "', 'reject real inconsistent suffix while preserving group identity'),
 ('E06', '"- **Tested:** <check>: the test process crashed (<value>), so this run counts neither way; "', '"UNKNOWN"', 'omit crash framing'),
 ('E07', '"- **Tested:** <check>: passed by pytest\'s own count, but the process exited with an error afterwards "', '"UNKNOWN"', 'omit inconsistent framing'),
 ('E08', 'line if attribution is None else attribution', '""', 'discard all explicit field attribution'),
 ('E09', 'line if attribution is None else attribution', 'raw', 'use raw line for every field attribution'),
 ('E10', 'inventory.setdefault(group, [(note_attribution, "", section)])', 'pass', 'omit Note inventory attribution seed'),
 ('E11', 'boundary = (not before or before.endswith((";", "."))\n                            or re.search(span_pattern + r"$", before))', 'boundary = True', 'ignore extension structural boundary'),
 ('E12', 'boundary = (not before or before.endswith((";", "."))\n                            or re.search(span_pattern + r"$", before))', 'boundary = False', 'reject every extension boundary'),
 ('E13', 'or re.search(span_pattern + r"$", before)', '', 'omit joined-span extension boundary'),
 ('E14', 'not before or before.endswith((";", "."))', 'not before', 'omit punctuation extension boundary'),
 ('E15', 'raw, attribution)\n                if line[end', 'raw, line)\n                if line[end', 'borrow enclosing line attribution for extension'),
 ('E16', 'if boundary else ""', 'if True else ""', 'ignore boundary flag'),
 ('E17', 'put((*key, count), value, bool(fenced), raw, attribution)', 'pass', 'omit extension field identity'),
 ('E18', 'if family == "note" and re.fullmatch(', 'if False and re.fullmatch(', 'omit Note inheritance'),
 ('E19', 'if family == "note" and re.fullmatch(', 'if family == "note" or re.fullmatch(', 'widen Note inheritance'),
 ('E20', 'if raw == "- The agent reports review results; G6 did not run it."', 'if "Reported" in raw', 'borrow arbitrary reported line as Note seed'),
 ('E21', 'elif family == "record" and line.startswith("- **") and not line.startswith("- **Tested:**"):', 'elif False:', 'omit finding-head inheritance'),
 ('E27', 'raw, attribution)\n        return result', 'raw)\n        return result', 'discard Note/head attribution binding'),
 ('E28', 'assert any(attributed(entry[3]) for entry in matching', 'assert True or any(attributed(entry[3]) for entry in matching', 'remove per-field attribution guard'),
 ('E29', 'assert any(attributed(entry[3]) for entry in matching', 'assert record != "loop" or any(attributed(entry[3]) for entry in matching', 'restore loop-only attribution guard'),
 ('E30', 'any(attributed(entry[3]) for entry in matching', 'any(attributed(entry[2]) for entry in matching', 'use raw original line for attribution'),
 ('E31', 'assert any(attributed(line) for line in lines),', 'assert True,', 'remove final detail attribution guard'),
 ('E32', 'any(attributed(line) for line in lines)', 'any(attributed(line) for line in reported.splitlines())', 'borrow arbitrary record line for final guard'),
 ('E33', 'if entry[1] or inert_counterpart(field, detail, entry)),', 'if entry[1]),', 'omit inert names from field attribution'),
 ('F01', 'ends = list(re.finditer(ending + r"(?= |$)", masked))', 'ends = []', 'disable suffix boundary detection'),
 ('F02', 'if not ends:', 'if True:', 'reject every run boundary'),
 ('F03', 'end = ends[-1].end()', 'end = ends[0].end()', 'take first suffix in name'),
 ('F04', 're.fullmatch(r"- \\*\\*Tested:\\*\\* (?P<check>.+): " + prefix + verdict + ending, masked[:end])', 're.match(r"- \\*\\*Tested:\\*\\* (?P<check>.+): " + prefix + verdict + ending, masked)', 'restore prefix-only suffix matching'),
 ('F05', 'if not reported:\n                    for fixed', 'if False:\n                    for fixed', 'omit exact verdict checks'),
 ('F06', 'if match[fixed] is not None:', 'if False:', 'skip fixed-verdict span identity'),
 ('F07', 'if not span or span[2] != fixed:', 'if False:', 'accept wrong fixed verdict'),
 ('F08', 'span[2] != fixed', 'span[2] == fixed', 'invert exact fixed verdict'),
 ('F09', 'match.end("check") + 2, reported, end)', 'match.end("check") + 2, False, end)', 'give asserted run observed field names'),
 ('F10', 'match.end("check") + 2, reported, end)', 'match.end("check"), reported, end)', 'include name colon in suffix'),
 ('F11', 'match.end("check") + 2, reported, end)', 'match.end("check") + 2, reported, len(line))', 'include extension in run suffix'),
 ('F12', 'raw[run[1]:run[3]]', 'raw[run[1]:]', 'restore unsliced extension attribution'),
 ('F13', 'first = not any(text for', 'first = not any(False for', 'ignore preceding assessment records'),
 ('F14', 'first and continuation and template in framing', 'continuation and template in framing', 'ignore first-head position'),
 ('F15', 'and framing_position(record, section, line, template) and index + 1 < len(accounted)', 'and index + 1 < len(accounted)', 'omit head framing position'),
 ('F16', 'following_section == section and re.fullmatch(form, re.sub(span_pattern, "<value>", following))', 'following.startswith("  - the agent reports ")', 'restore prefix-only neighbour inheritance'),
 ('F17', 'following_section == section and re.fullmatch(form, re.sub(span_pattern, "<value>", following))', 're.fullmatch(form, re.sub(span_pattern, "<value>", following))', 'ignore continuation section'),
 ('F18', 'following_section == section and re.fullmatch(form, re.sub(span_pattern, "<value>", following))', 'following_section == section', 'accept arbitrary continuation form'),
 ('F19', 'attribution = following', 'attribution = line', 'omit head continuation attribution'),
 ('F20', '"static-finding": r" Reported import:', '"unused": r" Reported import:', 'omit static continuation'),
 ('F21', '"confirmed-reproduction": r" Reported file:', '"unused": r" Reported file:', 'omit confirmed continuation'),
 ('F22', '"proposed-reproduction": r" Reported file:', '"unused": r" Reported file:', 'omit proposed continuation'),
 ('F23', '"stated-reproduction": r" reported result', '"unused": r" reported result', 'omit stated continuation'),
 ('F24', '"regression-reproduction": r" reported result', '"unused": r" reported result', 'omit regression continuation'),
 ('F25', 'template in framing', 'True', 'accept arbitrary head template'),
 ('F26', 'r"- (?:(?:Observed|Reported) )?(?:source digest|note digest)(?:: | is )<value>\\.?"', 'r".*"', 'ignore any preceding assessment line'),
 ('F27', 'if previous_section == section and not re.fullmatch(', 'if not re.fullmatch(', 'count preceding other-section lines against head'),
 ('F28', 're.fullmatch(form, re.sub(span_pattern, "<value>", following))', 're.match(form, re.sub(span_pattern, "<value>", following))', 'allow appended continuation prose'),
 ('F29', 'r"G6 did not run it; reported reproduction: <value>\\." + continuation', 'r"G6 did not run it; reported reproduction: <value>\\."', 'omit continuation tail requirement'),
 ('F30', 'masked[:end]', 'masked', 'include appended extension in suffix parse'),
]
MUTATIONS = prior.MUTATIONS + EXTRA
MODULES = (*prior.MODULES, r2, r3, b3)
META = prior.META | {'test_cfr4_non_equivalent_survivors_are_killed'}

@pytest.mark.parametrize('mid,old,new,description', MUTATIONS, ids=[m[0] for m in MUTATIONS])
def test_mutation_audit(mid, old, new, description):
    result = dict(id=mid, description=description, status='retired anchor', killed_by=None)
    if old in SOURCE:
        source = SOURCE.replace(old, new)
        path = ROOT / '.review/mut' / (mid + '-r4.py')
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding='utf-8')
        mutant = ModuleType('method_' + mid)
        mutant.__file__ = str(path)
        try:
            exec(compile(source, str(path), 'exec'), vars(mutant))
        except SyntaxError as exc:
            result.update(status='invalid', error=str(exc))
        else:
            result.update(status='survived', line=SOURCE[:SOURCE.index(old)].count('\n') + 1,
                          occurrences=SOURCE.count(old))
            for module in (mutant, *MODULES):
                for name, fn, params in prior.prior.cases(module):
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
    (ROOT / '.review/mut' / (mid + '-r4-result.json')).write_text(json.dumps(result, indent=2), encoding='utf-8')
    print(json.dumps(result))

CONTROLS = [(module, name, fn, params) for module in MODULES for name, fn, params in prior.prior.cases(module)
            if name not in META]
CONTROLS += [(module, name, fn, params) for module in (prior.prior.cfr4, prior.prior.identity)
             for name, fn, params in prior.prior.cases(module)
             if name in {'test_cfr4_non_equivalent_survivors_are_killed',
                         'test_cfr3_non_equivalent_method_mutants_are_killed'}]

@pytest.mark.parametrize('module,name,fn,params', CONTROLS,
                         ids=[m.__name__+'::'+n+str(p) for m,n,_,p in CONTROLS])
def test_controls_reach_real_renderer(monkeypatch, module, name, fn, params):
    reached = set()
    paths = set()
    previous = sys.getprofile()
    def profile(frame, event, arg):
        path = frame.f_code.co_filename.replace('\\', '/')
        renderer = (path.endswith('src/g6/harness/patch_report.py') or '/.review/mut/' in path)
        if (event == 'call' and renderer and frame.f_code.co_name in ('render', 'completion_report')
                and all(key in frame.f_globals for key in ('_steps', '_assertion', 'RUNS'))):
            value = frame.f_locals.get('assessment', frame.f_locals.get('loop', {}))
            reached.add(value.get('evidence_status'))
            paths.add(path)
    sys.setprofile(profile)
    try:
        fn(**dict(params, monkeypatch=monkeypatch))
    finally:
        sys.setprofile(previous)
    assert reached == {'asserted', 'observed_by_g6'}, (name, params, reached)
    key = module.__name__ + '::' + name + repr(params)
    folder = ROOT / '.review/profiles'
    folder.mkdir(exist_ok=True)
    (folder / (hashlib.sha256(key.encode()).hexdigest() + '.json')).write_text(
        json.dumps(dict(control=key, statuses=sorted(reached), renderer_paths=sorted(paths))), encoding='utf-8')
