"""Local pytest temporary directories, without ACL changes or external writes."""
from pathlib import Path
import json
import uuid

import pytest

REPORTS = []


@pytest.fixture(scope="session")
def tmp_path_factory():
    class Factory:
        root = Path(__file__).parent / "runtime" / uuid.uuid4().hex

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
        if Path(module.__file__).parent.name == "_review_certk_p0r2":
            folder = Path(__file__).parent / "review2_baseline"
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
    review = any("_review_certk_p0r3/" in item["node"] for item in REPORTS)
    filename = "review3_results.json" if review else "baseline_results.json"
    result = {"exitstatus": int(exitstatus), "tests": REPORTS,
              "counts": {outcome: sum(item["outcome"] == outcome for item in REPORTS)
                         for outcome in ("passed", "failed", "skipped")}}
    (Path(__file__).parent / filename).write_bytes(json.dumps(
        result, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8"))
