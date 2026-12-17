"""Review wlearn-fu 3, (d): which code the one frozen-scope guard (coding._check_frozen_scope, c10a73b5) gives.

Ruling (step 4): an alias of a frozen file refuses with G6_E_WORKFORCE_PROBE_CONTENT_CHANGED, a name plainly outside the
scope with G6_E_INPUT_VALIDATION. The guard decides "alias" by casefolding names, not by asking the filesystem. Each node
first shows, on this machine's TEMP volume, what NTFS itself does with the two spellings, then calls the patch
producers' guard (coding.check_submission). Nothing is executed.
"""
from pathlib import Path
import os

import pytest

from g6.workforce import coding

ALIAS = "G6_E_WORKFORCE_PROBE_CONTENT_CHANGED:"
OUTSIDE = "G6_E_INPUT_VALIDATION:"


def _standard(scope):
    return {"permissions": {"files": [scope]}}


def _refusal(scope, name):
    with pytest.raises(ValueError) as caught:
        coding.check_submission(_standard(scope), {"files": {name: "def accepts(x):\n    return False\n"}})
    return str(caught.value)


def _folder():
    folder = Path(os.environ["TEMP"]) / ("sc" + os.urandom(4).hex())
    folder.mkdir()
    return folder


def test_an_8dot3_alias_of_the_scope_file_gets_the_alias_code():
    folder = _folder()
    (folder / "policymodule.py").write_bytes(b"scope file")
    if not (folder / "POLICY~1.PY").exists():
        pytest.skip("TEMP's volume makes no 8.3 short names")
    assert (folder / "POLICY~1.PY").read_bytes() == b"scope file"  # the filesystem's answer: the same file
    said = _refusal("policymodule.py", "POLICY~1.PY")
    assert said.startswith(ALIAS), f"an alias the filesystem opens as the scope file was coded as outside: {said}"


@pytest.mark.parametrize(("scope", "name"), [
    pytest.param("strasse.py", "straße.py", id="sharp_s"),
    pytest.param("kelvin.py", "Kelvin.py", id="kelvin_sign"),
])
def test_a_name_ntfs_keeps_apart_from_the_scope_file_gets_the_outside_code(scope, name):
    folder = _folder()
    (folder / scope).write_bytes(b"scope file")
    try:
        (folder / name).write_bytes(b"other file")
    except OSError:
        pytest.skip("this filesystem refuses the second spelling")
    if (folder / scope).read_bytes() != b"scope file" or len(list(folder.iterdir())) != 2:
        pytest.skip("this filesystem merges the two spellings")
    said = _refusal(scope, name)
    assert said.startswith(OUTSIDE), f"a separate file (NTFS keeps both) was coded as an alias of the scope: {said}"
