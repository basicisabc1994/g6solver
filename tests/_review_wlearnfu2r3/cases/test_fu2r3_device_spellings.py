"""Review wlearn-fu2 3, (b): every spelling Windows reads as a device (Python's own PureWindowsPath.is_reserved rule,
which includes superscript digits and CONIN$/CONOUT$), in any case, with extensions, trailing dots or spaces, and as a
directory segment, is refused lexically by the shared selection gate with G6_E_INPUT_VALIDATION."""
import os
from pathlib import PureWindowsPath

import pytest

from g6.workforce import truth

STEMS = ["con", "PRN", "aUx", "nul", "NUL", *[f"com{d}" for d in range(10)], *[f"LpT{d}" for d in range(10)],
         "com¹", "COM²", "lpt³", "conin$", "CONOUT$", "clock$"]
SUFFIXES = ["", ".py", ".tar.gz", ".", " ", " .py", "..py", ". ", ".py."]


@pytest.mark.parametrize("placement", ["{s}", "tests/{s}", "tests/{s}/test_x.py", "a/b/{s}/c.py"])
def test_every_reserved_spelling_is_refused_by_the_shared_gate(placement):
    missed = []
    for stem in STEMS:
        for suffix in SUFFIXES:
            part = stem + suffix
            node = placement.format(s=part) + "::test_x"
            reserved = PureWindowsPath(part).is_reserved() or (os.name == "nt" and part.lower() == "nul")
            said = truth._test_selection_error(node)
            if reserved and not said.startswith("G6_E_INPUT_VALIDATION"):
                missed.append(node)
    assert not missed, missed[:20]
