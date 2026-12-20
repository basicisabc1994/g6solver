# SPDX-License-Identifier: Apache-2.0
"""Evidence custody's host side: G6's own runners record what they observed, and the store says what it holds.

Every run G6 confines and watches records, beside its result, a custody observation: each check it ran, by the SHA-256
of its node id and its file's bytes, with the result its body had there, and the digest of the run's environment
(``observation``). An in-place run keeps it in its test receipt (``receipt_store._body``'s ``observed``); a copied
run, a confirmed check's run and a decision of G6's formal checker keep it as a custody-only record (``record_run``,
``check_propositional``). A run's ``custody_receipt`` names that record. ``held`` is the one reader:
``g6.evidence.custody`` reaches it at run time, through the component registry, and never writes the store.

Who ran it: G6, in the module the record names (``producer``); on which bytes: ``source_before`` (the digest of the
tree the run began on, as the patch review digests its ``artifact_digest``) and each check's code digest; under which
isolation: the record's ``isolation`` and its environment digest. A run that changed the tree, one no operating-system
boundary confined, one whose report establishes nothing and one with no check G6 could read records nothing.

The environment digest names the interpreter, the platform and the boundary's kind, never one run's own container
(on Windows each run has a fresh AppContainer SID and profile), so two runs of one review in one environment name one
environment, as a control and the run it backs must.
"""
from __future__ import annotations

import hashlib
import json
import platform
import sys
import uuid
from collections.abc import Mapping
from pathlib import Path

from g6 import __version__
from g6.core.ledger import ChainLedger, digest
from g6.evidence.custody import FormalRequest, json_request
from g6.workforce import receipt_store
from g6.workforce.receipt_store import CHECKER_SCHEMA, RUN_SCHEMA


def held(receipt_id: str, artifact_sha256: str) -> tuple[dict, int] | None:
    """The custody observation G6's store holds under ``receipt_id`` for a run that began and ended on
    ``artifact_sha256``, and its position in the store; None for anything else. A test receipt is read through its
    ``observed`` part only. Reads only; an unreadable store raises (``g6.evidence.custody.resolve`` abstains)."""
    status, body = receipt_store.check(receipt_id, artifact_digest=artifact_sha256, _custody=True)
    if status != receipt_store.MATCHED or not isinstance(body, dict):
        return None
    schema = body.get("schema")
    if schema not in (RUN_SCHEMA, CHECKER_SCHEMA, receipt_store.SCHEMA) or body.get("source_after") != artifact_sha256:
        return None
    try:
        entry = ChainLedger(receipt_store.store_path()).entry(receipt_store.KIND, receipt_id)
    except (RecursionError, MemoryError):
        raise json.JSONDecodeError("a JSON record exceeds decoder limits", "", 0) from None
    if entry["body_sha256"] != digest(body) or type(entry["seq"]) is not int:
        return None
    if schema == receipt_store.SCHEMA:
        observed = body.get("observed")
        if type(observed) is not dict or set(observed) != {"checks", "environment_sha256"}:
            return None
        body = {"schema": RUN_SCHEMA, "source_before": body["source_before"], "source_after": body["source_after"],
                **observed}
    return body, entry["seq"]


def run_environment(found: Mapping) -> dict:
    """The environment a run's custody names: interpreter, platform, the boundary's kind and network, the variables
    G6 gave the tests (digests only). Not the run's own container identity."""
    isolation = found.get("isolation") if isinstance(found.get("isolation"), Mapping) else {}
    return {"isolation": {"backend": isolation.get("backend"), "network": isolation.get("network")},
            "python": found.get("python"), "repo_env": found.get("repo_env"), "env_set_by_g6": found.get("env_set_by_g6"),
            "host_python_version": platform.python_version(), "platform": platform.platform()}


def record_run(*, artifact: str, environment_sha256: str, checks: dict[str, dict[str, str]],
               producer: str, isolation: Mapping | None = None) -> str:
    """Store one observed run (``g6.observed_run/1``) and return its id. Only G6's own runners call this, after a run
    they confined and watched; ingestion never does."""
    return receipt_store._record({"schema": RUN_SCHEMA, "execution_id": uuid.uuid4().hex, "producer": producer,
                                  "g6_version": __version__, "source_before": artifact, "source_after": artifact,
                                  "environment_sha256": environment_sha256, "checks": checks,
                                  "isolation": dict(isolation or {})})


def observation(repo: Path, before: dict, after: dict, requested: list[str], found: dict) -> dict | None:
    """A pytest run's custody observation, from the runner's typed report (never its console text): each requested
    and collected check with its code's digest and its body's result (``pass``, ``fail``, else ``unknown``), and the
    environment digest. None when the tree changed under the run, no boundary confined it, its report establishes
    nothing (``repo_tests.NO_AUTHORITY``), or no check's file reads."""
    from g6.workforce import repo_tests

    established = repo_tests.established(found, repo=repo)
    if (established.withheld or repo_tests._moved(before, after)
            or not (found.get("isolation") or {}).get("backend")):
        return None
    checks = {}
    for check in sorted({*requested, *established.report.nodes}):
        path = repo_tests._disk(repo, check.partition("::")[0])
        if path is None or not path.is_file() or repo_tests._linked(path):
            continue
        sha = repo_tests._digest(path)
        if len(sha) != 64:
            continue
        checks[check] = {"sha256": digest([check, sha]),
                         "result": {"passed": "pass", "failed": "fail"}.get(established.of(check), "unknown")}
    if not checks:
        return None
    return {"environment_sha256": digest(run_environment(found)), "checks": checks}


def observe_copy(repo: Path, before: dict, after: dict, requested: list[str], found: dict) -> str:
    """A copied run's custody record (``record_run``) bound to the copy's own bytes, or "" when it observed nothing."""
    observed = observation(repo, before, after, requested, found)
    if observed is None:
        return ""
    return record_run(artifact=digest(before), producer="g6.workforce.repo_tests",
                      isolation=found.get("isolation") or {}, **observed)


def check_propositional(statement: str, *, definitions: tuple[str, ...], axioms: tuple[str, ...], subject: str,
                        standard: str, predicates: tuple[str, ...], check_id: str) -> tuple[FormalRequest, str]:
    """Run G6's Boolean satisfiability checker, then store its typed decision and exact inputs in the host store.

    The statement is a Boolean formula, and the scoped question is whether it and the explicit definitions and axioms
    are satisfiable. No code correspondence is inferred."""
    from g6.formal.propositional import check_propositional as _check

    if not all(type(parts) is tuple and all(type(p) is str for p in parts)
               for parts in (definitions, axioms, predicates)):
        raise ValueError("definitions, axioms and predicates are tuples of text")
    check_sha256 = hashlib.sha256(Path(_check.__code__.co_filename).read_bytes()).hexdigest()
    environment_sha256 = digest({"python": sys.version, "executable": sys.executable,
                                 "platform": platform.platform(), "g6_version": __version__,
                                 "checker_sha256": check_sha256})
    request = FormalRequest(statement, "g6.formal.propositional.check_propositional", f"g6 {__version__}",
                            definitions, axioms, "g6.propositional/1", subject, standard, predicates, check_id,
                            check_sha256, environment_sha256)
    got = _check(statement, assertions=(*definitions, *axioms))
    result = "unknown"
    artifact = got.artifact
    if (not got.code and artifact is not None and artifact.solver == "propositional"
            and artifact.solver_version == request.version):
        if got.satisfiable is True:
            result = "pass"
        elif got.satisfiable is False:
            result = "fail"
    body = {"schema": CHECKER_SCHEMA, "execution_id": uuid.uuid4().hex, "producer": "g6.formal.propositional",
            "source_before": subject, "source_after": subject, "environment_sha256": environment_sha256,
            "request": json_request(request), "result": result,
            "checks": {check_id: {"sha256": check_sha256, "result": result}},
            "decision": got.model_dump(mode="json")}
    return request, receipt_store._record(body)


__all__ = ["check_propositional", "held", "observation", "observe_copy", "record_run", "run_environment"]
