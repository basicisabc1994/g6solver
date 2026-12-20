# SPDX-License-Identifier: Apache-2.0
"""The scratch gate accepts local POSIX homes before any filesystem lookup."""
import posixpath
from pathlib import PurePosixPath
from types import SimpleNamespace

import pytest

from g6.research import component
from g6.core import storage


@pytest.mark.parametrize("home", ["/", "/var/state/g6", "/srv/state with spaces/g6"])
def test_posix_absolute_home_reaches_containment(monkeypatch, home):
    calls = []

    def absent(path):
        calls.append(str(path))
        raise FileNotFoundError

    monkeypatch.setattr(component, "os", SimpleNamespace(name="posix", path=posixpath,
                                                       environ={"G6_HOME": home}, lstat=absent))
    monkeypatch.setattr(component, "Path", PurePosixPath)
    monkeypatch.setattr(storage, "g6_home", lambda: PurePosixPath(home))
    monkeypatch.setattr(storage, "contained", lambda root, child: root / child)
    assert component._scratch_folder() == PurePosixPath(home) / "research/scratch"
    assert calls


@pytest.mark.parametrize("home", ["relative/state", "//server/share", "\\\\server\\share", "C:\\state",
                                  "/var/state\x00", "/var/state\n", "/var/../state", "/var/./state"])
def test_posix_nonlocal_or_rewritten_home_refuses_before_io(monkeypatch, home):
    def unexpected(*args):
        pytest.fail("invalid home reached filesystem or home lookup")

    monkeypatch.setattr(component, "os", SimpleNamespace(name="posix", path=posixpath,
                                                       environ={"G6_HOME": home}, lstat=unexpected))
    monkeypatch.setattr(storage, "g6_home", unexpected)
    with pytest.raises(component.PathRefused):
        component._scratch_folder()
