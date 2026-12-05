"""Additional lexical controls for review 2; no filesystem aliases resolved."""
import ctypes
from pathlib import Path
import re
import subprocess
import time
from urllib.parse import quote, unquote
from urllib.request import url2pathname
import pytest
from g6.harness import investigator as inv

ROOT = 'C:/Review/Person Name/project'

def full(text):
    buffer = ctypes.create_unicode_buffer(32768)
    n = ctypes.windll.kernel32.GetFullPathNameW(text, len(buffer), buffer, None)
    assert 0 < n < len(buffer)
    return buffer.value.replace('\\', '/')

@pytest.mark.parametrize('char', ['\t', '\v', '\f', '\x00', '\x01', '\x1f', '\x7f', '\x85', '\u2028'])
@pytest.mark.parametrize('encode', [False, True])
def test_control_file_url_other_prefix_controls(char, encode):
    text = 'file:prefix' + (quote(char, safe='') if encode else char) + 'fooC|/Review/Person Name/project'
    assert full(url2pathname(unquote(text[5:]))) == ROOT
    # LEAD NOTE 2026-12-02 (owner ruling B4R-D): unrelated `file:` text (`file:prefix`) stays visible after exact
    # masking, so the field is withheld whole; the protected path never appears.
    assert inv._public_text(text, (ROOT,), scrub=False) == inv.WITHHELD_FIELD

@pytest.mark.parametrize('prefix', ['///', '/\\/', '\\/\\', '//////'])
def test_control_mixed_three_plus_leading_separators_are_distinct(prefix):
    text = prefix + 'server/share/project'
    assert full(text) == '///server/share/project'
    # LEAD NOTE 2026-12-02 (owner ruling B4R-D): an unrelated rooted path stays visible, so the field is withheld whole.
    assert inv._public_text(text, ('//server/share/project',), scrub=False) == inv.WITHHELD_FIELD

def test_control_namespace_long_runs_scale_linearly():
    # Fixed roots, varied valid and non-drive namespace endings. Measure many
    # repetitions so scheduler noise does not dominate the small case.
    for tail in ['C:/Review/Person Name/project', 'UNC/server/share/project', 'GLOBALROOT/name']:
        timings=[]
        for length in (100_000, 800_000):
            text = '//?' + '/' * length + tail
            rounds=[]
            for _ in range(3):
                started=time.perf_counter()
                for _ in range(8):
                    inv._public_text(text, (ROOT, '//server/share/project'), scrub=False)
                rounds.append(time.perf_counter()-started)
            timings.append(min(rounds))
        assert timings[1] <= 12 * timings[0] + .005, (tail,timings)
        print('namespace long-run timings',repr(tail),timings)

def test_control_actual_contracts_and_all_certificate_manifests():
    import ast
    old=subprocess.run(['git','show','6af954d3:src/g6/harness/investigator.py'],capture_output=True,check=True,encoding='utf-8').stdout
    new=Path('src/g6/harness/investigator.py').read_text(encoding='utf-8')
    names={'Probe','Receipts','ProbeResult','InvestigationBudget','InvestigationReport','RoundRequest'}
    def schemas(text):
        return {node.name:ast.dump(node) for node in ast.parse(text).body if isinstance(node,ast.ClassDef) and node.name in names}
    assert schemas(old)==schemas(new)
    assert re.search(r'^State = .+$',old,re.M).group()==re.search(r'^State = .+$',new,re.M).group()
    assert re.findall(r'G6_E_[A-Z0-9_]+',old)==re.findall(r'G6_E_[A-Z0-9_]+',new)
    assert ast.get_docstring(ast.parse(old))==ast.get_docstring(ast.parse(new))
    changed=subprocess.run(['git','diff','--name-only','6af954d3','add96f5a'],capture_output=True,check=True,encoding='utf-8').stdout.splitlines()
    certs=list(Path('.').glob('**/certificate/certificate.json'))
    assert len(certs)==5
    for cert in certs:
        manifest=cert.read_text(encoding='utf-8')
        for path in changed:
            assert path.removeprefix('src/') not in manifest, (cert,path)

def test_control_nested_url_encoding_is_a_distinct_name_after_one_conversion():
    text = 'file:///C:/Review/Person%2520Name/project'
    assert full(url2pathname(text[5:])) == 'C:/Review/Person%20Name/project'
    assert full(url2pathname(text[5:])) != ROOT
    # LEAD NOTE 2026-12-02 (owner ruling B4R-D): an unrelated rooted path stays visible, so the field is withheld whole.
    assert inv._public_text(text, (ROOT,), scrub=False) == inv.WITHHELD_FIELD
