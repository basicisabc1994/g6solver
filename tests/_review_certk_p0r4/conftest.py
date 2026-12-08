"""Redirect temporary files and previous review writes into this review."""
from pathlib import Path
import json
import uuid

import pytest

HERE = Path(__file__).resolve().parent
REPORTS = []


@pytest.fixture(scope="session")
def tmp_path_factory():
    class Factory:
        root = HERE / "runtime" / uuid.uuid4().hex

        def getbasetemp(self):
            self.root.mkdir(parents=True, exist_ok=True)
            return self.root

        def mktemp(self, basename, numbered=True):
            path = self.getbasetemp() / (basename + "-" + uuid.uuid4().hex)
            path.mkdir()
            return path

    return Factory()


@pytest.fixture
def tmp_path(tmp_path_factory, request):
    return tmp_path_factory.mktemp(request.node.originalname or "test")


def pytest_collection_modifyitems(items):
    for item in items:
        module = item.module
        name = Path(module.__file__).parent.name
        if name in {"_review_certk_p0r2", "_review_certk_p0r3"}:
            folder = HERE / (name + "_baseline")
            folder.mkdir(exist_ok=True)
            module.HERE = folder


def pytest_runtest_logreport(report):
    if report.when != "call":
        return
    entry = {"node": report.nodeid.replace("\\", "/"), "outcome": report.outcome}
    if report.failed:
        entry["failure_line"] = report.longrepr.reprcrash.lineno
    REPORTS.append(entry)


def pytest_sessionfinish(session, exitstatus):
    result = {"exitstatus": int(exitstatus), "tests": REPORTS,
              "counts": {outcome: sum(item["outcome"] == outcome for item in REPORTS)
                         for outcome in ("passed", "failed", "skipped")}}
    name = "review4_results.json" if any("_review_certk_p0r4/" in r["node"] for r in REPORTS) else "baseline_results.json"
    (HERE / name).write_text(json.dumps(result, sort_keys=True, separators=(",", ":"), ensure_ascii=True), encoding="utf-8")


@pytest.fixture(autouse=True)
def review_local_temporary_directory(monkeypatch):
    # tempfile.mkdir(mode=0o700) produces inaccessible directories in this
    # sandbox. Change directory allocation only; keep all oracle semantics.
    import tempfile
    class LocalTemporaryDirectory:
        def __init__(self, *args, **kwargs):
            self.path = HERE / "runtime" / ("probe-" + uuid.uuid4().hex)
            self.path.mkdir(parents=True)
        def __enter__(self):
            return str(self.path)
        def __exit__(self, *args):
            return False
    monkeypatch.setattr(tempfile, "TemporaryDirectory", LocalTemporaryDirectory)
