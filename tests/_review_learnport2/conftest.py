"""Optional mutation harness; load exactly one review-owned copy, never edit src."""
import importlib
import json
import os
from pathlib import Path

if os.environ.get('G6_REVIEW_MUTANT'):
    root = Path(__file__).resolve().parents[2]
    manifest = json.loads((root / '.review/mut/manifest.json').read_text(encoding='utf-8'))
    selected = manifest[os.environ['G6_REVIEW_MUTANT']]
    path = root / selected['copy']
    assert path.resolve().is_relative_to((root / '.review/mut').resolve())
    module = importlib.import_module(selected['module'])
    exec(compile(path.read_text(encoding='utf-8'), str(path), 'exec'), module.__dict__)
