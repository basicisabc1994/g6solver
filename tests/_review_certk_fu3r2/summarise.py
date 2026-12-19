"""Print a short summary of results/<suite>-<rev8>.json: counts, then each failed node and its last failure line."""
from pathlib import Path
import json
import sys

HERE = Path(__file__).resolve().parent
for name in sys.argv[1:]:
    data = json.loads((HERE / 'results' / f'{name}.json').read_text(encoding='utf-8'))
    for item in data['files']:
        tail = [line for line in item['output_tail'].splitlines() if line.strip()]
        print(f"== {name} {item['file'].rsplit('/', 1)[-1]} exit={item['exitstatus']} :: {tail[-1] if tail else ''}")
        for report in item['reports']:
            if report['outcome'] == 'failed':
                lines = [ln for ln in report['failure'].splitlines() if ln.strip()]
                last = next((ln for ln in reversed(lines) if ln.startswith('E ')), lines[-1] if lines else '')
                print(f"  FAIL {report['node'].split('::', 1)[-1]} [{report['phase']}] {last.strip()[:230]}")
