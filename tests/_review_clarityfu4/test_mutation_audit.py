"""Run defined method mutants against committed semantic controls, with result artifacts."""
import json
from pathlib import Path
from types import ModuleType

import pytest

from tests._review_clarityfu2.test_mutation_audit import MUTANTS as OLD, cases
from tests._review_clarityfu3.test_direct_audit import MUTANTS as REWRITTEN
from tests.harness import test_asserted_report as original
from tests.harness import test_clarity_parity_method as controls
from tests.harness import test_clarity_parity_identity as identity
from tests._review_clarityfu1 import test_parity_gaps as fu1
from tests._review_clarity4 import test_parity_method as c4
from tests._review_clarityfu2 import test_method_gaps as fu2
from tests._review_clarityfu3 import test_method_gaps as fu3

ROOT = Path(__file__).resolve().parents[2]
SOURCE = (ROOT / 'tests/harness/test_asserted_report.py').read_text(encoding='utf-8')
MUTANTS = [row for row in OLD if row[0] not in ('M15', 'M16', 'M21', 'M26')]
MUTANTS += REWRITTEN
MUTANTS += [(mid + 'S', old, new, 'CFR3 successor ' + control)
            for mid, old, new, control, args in identity.MUTATIONS if mid in ('M13', 'M17', 'N10')]
MUTANTS += [
    ('I01', 'set_count += 1', 'set_count = 1', 'collapse scout occurrence'),
    ('I02', 'and not summary_seen', '', 'permit repeated summary'),
    ('I03', 'and not critic_seen', '', 'permit repeated critic'),
    ('I04', 'candidates = tuple(frame for frame in candidates if framing_position(record, section, line, frame))', 'candidates = tuple(candidates)', 'remove structural framing guard'),
    ('I05', 'if key in framing_occurrences and not line.startswith("  "):', 'if False:', 'allow repeated framing'),
    ('I06', 'assert record in asserted_clauses,', 'assert True,', 'remove record existence assertion'),
    ('I07', 'assert matching,', 'assert True,', 'remove field presence assertion'),
    ('I08', 'assert any(entry[1] for entry in matching),', 'assert True,', 'remove field fence assertion'),
    ('I09', 'counterparts_at_field = counterparts.get(field, [])', 'counterparts_at_field = [entry for entries in counterparts.values() for entry in entries]', 'search every field'),
    ('I10', 'tail.split(".", 1)[0]', 'tail.rstrip(".")', 'do not truncate dotted detail'),
    ('I11', 'for detail, _, _ in entries:', 'for detail, _, _ in []:', 'remove field comparison'),
    ('I12', 'assert record != "loop" or any(re.search', 'assert True or any(re.search', 'remove field attribution assertion'),
]


@pytest.mark.parametrize('mid,old,new,description', MUTANTS, ids=[row[0] for row in MUTANTS])
def test_method_mutants_against_committed_tests(mid, old, new, description):
    result = {'id': mid, 'description': description, 'killed_by': None, 'error': None}
    if old not in SOURCE:
        result['status'] = 'anchor removed'
    else:
        result['line'] = SOURCE[:SOURCE.index(old)].count('\n') + 1
        source = SOURCE.replace(old, new)
        path = ROOT / '.review/mut' / (mid + '-fu4.py')
        path.write_text(source, encoding='utf-8')
        mutant = ModuleType('method_' + mid)
        mutant.__file__ = str(path)
        exec(compile(source, str(path), 'exec'), vars(mutant))
        for module in (mutant, controls, identity, fu1, c4, fu2, fu3):
            for name, fn, params in cases(module):
                if module is mutant and name not in (
                    'test_cr3_asserted_records_keep_every_detail_shown_by_observed_renderer',
                    'test_cf3_parity_checks_detail_location_fencing_and_attribution'):
                    continue
                # Meta-mutants and fixture-copy tests are not semantic controls of this copy.
                if name in ('test_cfr3_non_equivalent_method_mutants_are_killed',
                            'test_real_two_masked_reviews_are_accepted'):
                    continue
                with pytest.MonkeyPatch.context() as mp:
                    if module is not mutant:
                        mp.setattr(module, 'lane', mutant)
                    args = dict(params)
                    if 'monkeypatch' in fn.__code__.co_varnames[:fn.__code__.co_argcount]:
                        args['monkeypatch'] = mp
                    try:
                        fn(**args)
                    except (KeyboardInterrupt, SystemExit):
                        raise
                    except BaseException as exc:
                        result['killed_by'] = module.__name__ + '::' + name + repr(params)
                        result['error'] = type(exc).__name__ + ': ' + str(exc).splitlines()[0]
                if result['killed_by']:
                    break
            if result['killed_by']:
                break
        result['status'] = 'killed' if result['killed_by'] else 'survived'
    (ROOT / '.review/mut' / (mid + '-fu4-result.json')).write_text(json.dumps(result, indent=2), encoding='utf-8')
    print(json.dumps(result))
