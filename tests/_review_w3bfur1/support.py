"""Receipt/ledger and runner fixtures; no agent or network is invoked."""
import hashlib
from types import SimpleNamespace

from g6.core.ledger import ChainLedger, digest
from g6.harness import outcome_history as h
from g6.harness import verification_search as vs
from g6.workforce import receipt_store, repo_tests

REPOSITORY = "a" * 64
SOURCE = "from calc import added\n\ndef test_added():\n    assert added() == 1\n"


def row(**fields):
    return {"schema": h.SCHEMA, "repository_id": REPOSITORY, "classification": "defect_detected",
            "finding": "R", "method": "review", "modules": ["calc.py"],
            "node": "test_added.py::test_added", "check": {"file": "test_added.py", "source": SOURCE,
                "test": "test_added", "sha256": hashlib.sha256(SOURCE.encode()).hexdigest()}, **fields}


def store(root, value):
    artifact = "d" * 64
    body = {"schema": receipt_store.SCHEMA, "repository_id": REPOSITORY,
            "source_before": artifact, "source_after": artifact,
            "check_digests": {value["check"]["file"]: value["check"]["sha256"]},
            "tests": {"requested": [value["node"]], "collected": [value["node"]]},
            "readings": {value["node"]: {"result": "failed", "collection": False}},
            "test_outcomes": {value["node"]: {"setup": "passed", "call": "failed", "teardown": "passed"}},
            "result": {"verdict": "failed", "completed": False, "degraded": False,
                       "failed_ids": [value["node"]]}}
    value.update(receipt=receipt_store._record(body), artifact_digest=artifact, source_after=artifact)
    assert h._admitted(value, REPOSITORY)
    path = h.store_path(REPOSITORY)
    path.parent.mkdir(parents=True, exist_ok=True)
    ChainLedger(path).append(h.KIND, digest(value), value)
    assert value in h.read(root).rows
    return value


def change(root, files=("calc.py",)):
    return SimpleNamespace(repo=root, files=list(files), base_commit="b" * 40)


def report(node, message="", *, verdict="collection_error", **extra):
    return {"verdict": verdict, "said": "", "output": "", "rootdir": "",
            "test_outcomes": {}, "collected_ids": [], "failed_ids": [], "setup_errors": {},
            "omitted_ids": [], "completed": False, "seconds": 0.1,
            "isolation": {"backend": "review-followup-fixture"},
            "failure_messages": {node.partition("::")[0]: message}, **extra}


def prepare(root, value=None):
    store(root, value if value is not None else row())
    changed = change(root)
    checks, origins, skipped = h.retained_checks(changed, "R")
    assert len(checks) == 1 and not skipped, skipped
    placed = vs.placements(root, checks)
    node = vs._node(checks[0], placed[checks[0].id])
    return changed, checks, origins, placed, node


def search_pair(monkeypatch, root, reports, value=None, *, roots=(), guarded=()):
    changed, checks, origins, placed, node = prepare(root, value)
    calls = []

    def run(*args, at_base, **kwargs):
        ran = reports(node, at_base)
        assert repo_tests.read_report(ran).valid, ran
        artifact = digest(["review-followup-run", at_base, ran])
        ran["source_before"] = artifact
        binding = repo_tests._learning_binding(ran, [node], repository=REPOSITORY,
                    check_digests={node.partition("::")[0]: hashlib.sha256(checks[0].source.encode()).hexdigest()})
        ran["receipt"] = receipt_store._record({"schema": receipt_store.SCHEMA,
            "source_before": artifact, "source_after": artifact,
            "tests": {"requested": [node], "collected": ran["collected_ids"]},
            "result": dict(ran), **binding})
        calls.append(at_base)
        return ran

    monkeypatch.setattr(vs, "_run_check", run)
    monkeypatch.setattr(vs, "_loaded_elsewhere", lambda c, ran:
                        "calc loaded outside the tested tree" if calls[-1] in guarded else "")
    done = vs.search(changed, checks, placed, deadline=vs._clock() + 60,
                     artifact="d" * 64, origins=origins, roots=roots)
    assert calls == [True, False]
    return done
