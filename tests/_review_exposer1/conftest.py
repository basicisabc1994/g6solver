"""Avoid pytest's mode-0700 temporary directories, inaccessible under this Windows sandbox."""
from pathlib import Path
from uuid import uuid4
import socket
import subprocess
import pytest


class LocalTemps:
    def mktemp(self, basename, **kwargs):
        path = Path(__file__).resolve().parents[2] / "review_tmp" / (basename + "_" + uuid4().hex[:10])
        path.mkdir(parents=True, mode=0o777)
        return path


@pytest.fixture(scope="session")
def tmp_path_factory():
    return LocalTemps()


@pytest.fixture
def tmp_path(tmp_path_factory, request):
    return tmp_path_factory.mktemp(request.node.name.split("[")[0][:45])


@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "g6"))
    monkeypatch.setenv("G6_DISABLE_LLM", "1")
    monkeypatch.delenv("ACTION_GATING_STORE_PATH", raising=False)
    def forbidden(*args, **kwargs):
        raise AssertionError("Review forbids real network and child processes")
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(socket.socket, "connect_ex", forbidden)
    monkeypatch.setattr(subprocess.Popen, "__init__", forbidden)


# Known limits: each node below fails on purpose and is held strict, so the run fails the moment it passes.
KNOWN_LIMITS = {
    ("test_review.py", "test_retired_detector_is_not_still_advertised_in_component_contract"):
        "known limit (limit-expose-certificate-bound-review-fix): the line is in a certificate-bound file, so the "
        "fix lands when the certificate is next issued",
}


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(config, items):
    here = Path(__file__).parent
    seen = {(item.path.name, getattr(item, "originalname", item.name)) for item in items if item.path.parent == here}
    if seen and all("::" not in argument for argument in config.args):
        missing = {key for key in KNOWN_LIMITS if key[0] in {name for name, _ in seen}} - seen
        if missing:
            raise pytest.UsageError("Missing expected review nodes:\n" + "\n".join(sorted("::".join(k) for k in missing)))
    for item in items:
        reason = KNOWN_LIMITS.get((item.path.name, getattr(item, "originalname", item.name)))
        if item.path.parent == here and reason:
            item.add_marker(pytest.mark.xfail(strict=True, raises=AssertionError, reason=reason))
