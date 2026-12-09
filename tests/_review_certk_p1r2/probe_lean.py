"""Harmless grammar conformance probes; no model or network calls."""
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
rev = sys.argv[1] if len(sys.argv) > 1 else '8641787d'
snapshot = next((HERE / 'snapshots').glob(rev + '*'))
sys.dont_write_bytecode = True
sys.path.insert(0, str(snapshot / 'src'))
from g6.completion_certificate.model_term import one_model_term
from g6.lean.screen import screen
program = os.environ.get('G6_LEAN', str(Path.home() / '.elan/toolchains/leanprover--lean4---v4.32.0/bin/lean.exe'))
scratch = HERE / 'runtime/probe'
scratch.mkdir(parents=True, exist_ok=True)
for name in ('TEMP', 'TMP', 'TMPDIR', 'G6_HOME'):
    os.environ[name] = str(scratch)
for name in ('G6_CLAUDE', 'G6_CODEX'):
    os.environ[name] = str(scratch / 'missing-host')
proofs = [
    'by exact (by decide_cbv)',
    'by exact (by decide +cbv)',
    'by exact (by decide (kernel := false))',
    'by exact (by simpa using True.intro)',
    'by exact (by decide (foo := true))',
    'by exact (by decide +revert)',
    'by exact (by decide +kernel)',
]
for proof in proofs:
    text = 'import Std\ntheorem Probe : True := ' + proof + '\n#print axioms Probe\n'
    (scratch / 'Proof.lean').write_text(text, encoding='utf-8')
    run = subprocess.run([program, '--json', 'Proof.lean'], cwd=scratch, capture_output=True,
                         encoding='utf-8', timeout=30)
    print(repr(proof), 'grammar=', one_model_term(proof + '\n'), 'screen=', screen(proof),
          'exit=', run.returncode, run.stdout, run.stderr)
