"""Keep state in this review folder; avoid pytest's platform basetemp machinery."""
import os
from pathlib import Path
import uuid

import pytest

HERE = Path(__file__).resolve().parent


@pytest.fixture
def tmp_path():
    root = HERE / 'cases' / (os.environ['REVIEW_REVISION'][:8] + '-' + uuid.uuid4().hex)
    root.mkdir(parents=True)
    return root
