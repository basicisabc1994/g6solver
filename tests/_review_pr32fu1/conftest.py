"""Load only explicitly requested review mutation copies; no host or model use."""
import os
from pathlib import Path


def pytest_configure(config):
    source = os.environ.get('G6_REVIEW_MUTANT')
    if source:
        path = Path(source).resolve()
        assert path.is_relative_to((Path.cwd() / '.review/mut').resolve())
        if path.name == 'investigator.py':
            from g6.harness import investigator as module
        else:
            from g6.workforce import repo_tests as module
        exec(compile(path.read_text(encoding='utf-8'), str(path), 'exec'), module.__dict__)
