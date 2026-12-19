# SPDX-License-Identifier: Apache-2.0
"""Test receipts: G6's own record that it ran a repository's tests, confined, on the files it names (plan Step 2,
amendment A6).

``repo_tests.run(..., receipt=True)`` writes one receipt after a confined run that started, and only then: never for
a run without an operating-system boundary (whoever allowed it), one that could not start, a mutant's, or one beside
a git-ignored file that could change the run (``repo_tests.ignored_inputs``: an ignored ``conftest.py``,
``pytest.toml``, ``.pytest.toml``, ``pytest.ini``, ``.pytest.ini``, ``setup.cfg``, ``tox.ini``, ``pyproject.toml``,
``sitecustomize.py``,
``usercustomize.py`` or ``.pth`` file, a test-named file, a Python file named like a tracked module, which could
shadow it, bytecode outside ``__pycache__``, a compiled extension module, a link, or package metadata declaring a
pytest plugin), or when that scan stopped at its limit: git's view, which the digest covers, leaves ignored files out.
Every other ignored Python file (a generated ``_version.py``, say) is bound into the receipt instead, path to SHA-256,
as ``ignored_inputs``. A receipt says what ran (the interpreter, with the SHA-256 of its file; the tests asked for,
collected and left out), on what (the digest of git's view of the repository before and after the run, the digest the
patch review calls ``artifact_digest``, and the commit checked out), how (the run's isolation record) and what pytest
found. Each goes into an append-only, hash-chained store, ``$G6_HOME/evidence/test_receipts.jsonl``; its id is the
SHA-256 of its body. ``check`` says ``matched`` only when the store's chain checks out, the body still hashes to its
id, and the run began on the artifact named. The coding-agent gate counts an evidence item as G6-observed only through
it, and only for the artifact digest its host bound it to, never one a caller sends.

What a receipt shows: G6 ran these tests on these files in that environment, and what pytest reported. It does not
show that the code is correct or that the tests are good ones, and the tests share their process with pytest's
report, so code under test could still bend what pytest reports. Nothing binds what the run loaded from outside git's
view and the scan above: the packages and pytest plugins installed in the interpreter's environment (the
repository's own ``.venv`` included, when its interpreter runs the tests; a plugin installed there can still change
results), stale bytecode (``__pycache__``) left beside the sources, and ignored files that are not Python (data the
tests read, say), which the scan neither judges nor binds.

Known limits, deferred: every ``check`` reads and rehashes the whole store; a receipt records the run's command as a
short summary and does not record the environment variables or installed packages.

The limit: the store is a file on this computer, owned by the same user as G6. It defends against JSON a caller sends
(an evidence item cannot make itself G6-observed by naming an id, a digest or a receipt's body), not against code
running as that user, which can write the file, or call ``_record``, itself.

Coding outcome learning also retains ``g6.observation_receipt/1`` records for G6's confined observation runner.
These bind its bootstrap, input observation and check text, and are never counted as passing stated pytest checks
by ``counts_as_pass``. They only support reuse of proposed counterexamples, including observed differences.

Evidence custody (``g6.workforce.custody_runs``, read by ``g6.evidence.custody``): a confined run's receipt also
holds ``observed``, each check it ran with the SHA-256 of its code and its body's result, and the run's environment
digest; a copied run G6 ran, and a confirmed check's run, keep the same as a ``g6.observed_run/1`` record, and G6's
formal checker its decision as a ``g6.checker_run/1`` record. Those two schemas are custody only: ``check`` reads them
as ``unknown`` unless custody asks (``_custody``), so they never count as a test receipt.

A copied run's receipt has an empty ``base_commit``; its source binding is ``source_before``.
Idempotent recording reads the whole receipt ledger on each record; not measured on a large store.

A store whose chain does not check out (a torn last line after a crash, an edit) is ``store_unreadable`` to every
check, and takes no more receipts. To recover, move the file aside: G6 starts a new store, and the receipts in the
old one no longer count.
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import sys
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from time import monotonic, sleep

from g6.core.ledger import LedgerError, ChainLedger, digest
from g6.core.outside import find_program
from g6.core.storage import state_path
from g6.core.component_process import ContainmentFailure, ExecutionInterrupted

LETS_THROUGH = (ExecutionInterrupted, ContainmentFailure)

SCHEMA = "g6.test_receipt/1"
OBSERVATION_SCHEMA = 'g6.observation_receipt/1'
#: Custody-only records (``g6.workforce.custody_runs``): never a test receipt, read only when custody asks.
RUN_SCHEMA, CHECKER_SCHEMA = "g6.observed_run/1", "g6.checker_run/1"
#: What a learning binding may add beside a receipt (``repo_tests._learning_binding``): ``readings`` is the live
#: reader's result for each requested id, with its ``collection`` qualifier (a bare result string only in a binding
#: written before qualifiers). Per-node ``test_outcomes`` belongs only to the receipt body, never a sidecar.
LEARNING = ('repository_id', 'check_digests', 'readings', 'probe_observations')
KIND = "test-receipt"
#: Why an evidence item that cites a receipt is, or is not, G6-observed (``check``). Not "verified": that word is a
#: reliability state, and the door rewrites it wherever it appears in a result.
MATCHED, UNKNOWN, ARTIFACT_MISMATCH, STORE_UNREADABLE = "matched", "unknown", "artifact_mismatch", "store_unreadable"
#: How to recover from ``STORE_UNREADABLE``.
RECOVERY = ("move $G6_HOME/evidence/test_receipts.jsonl aside: G6 starts a new store, and the receipts in the old one "
            "no longer count")


def store_path() -> Path:
    """The store: ``$G6_HOME/evidence/test_receipts.jsonl``."""
    return state_path("evidence", "test_receipts.jsonl")


def repository_id(root: Path) -> str:
    """SHA-256 of sorted root commit ids; no path, URL or uncommitted repository identity."""
    from g6.workforce import repo_tests

    try:
        roots = sorted(repo_tests._git(root, 'rev-list', '--max-parents=0', 'HEAD').decode('ascii').splitlines())
        if not roots or any(len(one) not in (40, 64) or any(c not in '0123456789abcdef' for c in one) for one in roots):
            return ''
        return hashlib.sha256('\n'.join(roots).encode('ascii')).hexdigest()
    except LETS_THROUGH:
        raise
    except (OSError, ValueError, repo_tests.RepoRefused):
        return ''


def receipt_id(body: dict) -> str:
    """A receipt's id: the SHA-256 hex of its body's canonical JSON (sorted keys, no spaces, strict JSON)."""
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":"),
                                     allow_nan=False).encode("utf-8")).hexdigest()


def _mkdir_guarded(path: Path, guard: Callable[[], object], mode: int = 0o777) -> None:
    missing, directory = [], path
    while not directory.is_dir():
        missing.append(directory)
        if directory.parent == directory:
            break
        directory = directory.parent
    for directory in reversed(missing):
        guard()
        directory.mkdir(mode=mode if directory == path else 0o777, exist_ok=True)


@contextmanager
def _locked(path: Path, guard: Callable[[], object] | None = None) -> Iterator[None]:
    """One writer at a time across processes (``action_gating.operation_budget``'s sidecar lock)."""
    if guard is None:
        path.parent.mkdir(parents=True, exist_ok=True)
    else:
        _mkdir_guarded(path.parent, guard)
    if guard is not None:
        guard()
    with path.with_name(path.name + ".lock").open("a+b") as handle:
        deadline = monotonic() + 5
        while True:
            try:
                if os.name == "nt":
                    import msvcrt
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if monotonic() >= deadline:
                    raise TimeoutError("record lock wait expired") from None
                sleep(0.01)
        try:
            if guard is not None:
                guard()
            yield
        finally:
            if os.name == "nt":
                import msvcrt
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def _record(body: dict, *, learning: dict | None = None) -> str:
    """Append ``body`` to the store and return its id. Private by convention: only G6's own runners call it, after a
    confined run they watched (``repo_tests.run``, and ``custody_runs`` for copies, confirmed checks and the formal
    checker); readers tell the schemas apart before granting anything. Raises ``OSError`` or ``ValueError`` (``g6.core.ledger.LedgerError``) when the receipt
    cannot be written; a store whose chain does not check out takes nothing further.
    reads the whole receipt ledger on each record; not measured on a large store
    """
    ident = receipt_id(body)
    path = store_path()
    with _locked(path):
        try:
            ledger = ChainLedger(path)
            # The receipt id binds the whole body. Reusing the same observed run is harmless;
            # it must not turn a retained base control into an execution error.
            if not any(e['kind'] == KIND and e['id'] == ident for e in ledger.entries()):
                ledger.append(KIND, ident, body)
        except (RecursionError, MemoryError):
            raise LedgerError("a stored JSON record exceeds decoder limits") from None
    if learning is not None:
        binding = {'receipt': ident, **{key: learning[key] for key in LEARNING if key in learning}}
        sidecar = state_path('evidence', 'test_learning_bindings.jsonl')
        with _locked(sidecar):
            try:
                ledger = ChainLedger(sidecar)
                key = digest(binding)
                if not any(e['id'] == key for e in ledger.entries()):
                    ledger.append('test-learning-binding', key, binding)
            except (RecursionError, MemoryError):
                raise LedgerError("a stored JSON record exceeds decoder limits") from None
    return ident


def check(receipt: str, *, artifact_digest: str, _observations: bool = False,
          _custody: bool = False) -> tuple[str, dict | None]:
    """``("matched", body)`` when the store holds a receipt with this id, in a chain that checks out, whose body still
    hashes to the id and whose run began on ``artifact_digest`` (its ``source_before``); ``("artifact_mismatch",
    None)`` when it holds such a receipt but ``artifact_digest`` is empty or another; ``("store_unreadable", None)``
    when the store is there but its chain does not check out (``RECOVERY``); ``("unknown", None)`` for anything else, a
    missing store or an edited body included, and a custody-only record unless ``_custody``. Reads only, never writes;
    raises only an operator stop or unconfirmed cleanup (``LETS_THROUGH``)."""
    try:
        path = store_path()
        if not (isinstance(receipt, str) and receipt and path.is_file()):
            return UNKNOWN, None
        ledger = ChainLedger(path)   # opening the ledger checks its whole chain
    except LETS_THROUGH:
        raise
    except Exception:  # a store that cannot be read vouches for nothing
        return STORE_UNREADABLE, None
    try:
        body = ledger.get(KIND, receipt)
    except LETS_THROUGH:
        raise
    except Exception:
        return UNKNOWN, None
    if receipt_id(body) != receipt:
        return UNKNOWN, None
    if body.get('schema') == OBSERVATION_SCHEMA and not _observations:
        return UNKNOWN, None
    if body.get('schema') in (RUN_SCHEMA, CHECKER_SCHEMA) and not _custody:
        return UNKNOWN, None
    if not (isinstance(artifact_digest, str) and artifact_digest) or body.get("source_before") != artifact_digest:
        return ARTIFACT_MISMATCH, None
    return MATCHED, body


def lookup(receipt_id: str, *, artifact_digest: str, _observations: bool = False) -> dict | None:
    """The stored receipt with this id when it binds ``artifact_digest`` (``check``'s ``matched``), else None."""
    return check(receipt_id, artifact_digest=artifact_digest, _observations=_observations)[1]


def lookup_learning(receipt_id: str, *, artifact_digest: str, _observations: bool = False) -> dict | None:
    """Learning-only view: readings must agree with receipt-owned per-node phase dispositions.

    Older pytest receipts without per-node dispositions teach nothing. Observation receipts have their own schema.
    """
    body = lookup(receipt_id, artifact_digest=artifact_digest, _observations=_observations)
    if body is None:
        return None
    if body.get('schema') == OBSERVATION_SCHEMA:
        return body
    if body.get('repository_id'):
        binding = body
    else:
        try:
            entries = ChainLedger(state_path('evidence', 'test_learning_bindings.jsonl')).entries()
        except LETS_THROUGH:
            raise
        except (OSError, ValueError, RecursionError, MemoryError):
            return None
        bindings = [e['body'] for e in entries if e['kind'] == 'test-learning-binding'
                    and e['id'] == digest(e['body']) and e['body'].get('receipt') == receipt_id]
        if len(bindings) != 1:
            return None
        binding = bindings[0]
    from g6.workforce.repo_tests import report_covers

    # A sidecar can qualify the original run, never invent a collected node or change its outcome.
    tests, result = body.get('tests', {}), body.get('result', {})
    readings = binding.get('readings', {})
    if not isinstance(readings, dict):
        return None
    outcomes = body.get('test_outcomes')
    if not isinstance(outcomes, dict):
        return None
    admitted = {}
    for node, reading in readings.items():
        if not any(report_covers(requested, node) for requested in tests.get('requested', [])):
            continue
        verdict = reading.get('result') if isinstance(reading, dict) else reading
        if verdict not in ('passed', 'failed'):
            admitted[node] = reading
            continue
        covered = [leaf for leaf in tests.get('collected', []) if report_covers(node, leaf)]
        phases = [outcomes.get(leaf) for leaf in covered]
        if (not covered or any(report_covers(node, leaf) for leaf in tests.get('omitted', []))
                or result.get('degraded') not in (None, False) or type(result.get('completed')) is not bool
                or result.get('verdict') != verdict
                or (verdict == 'failed') != any(leaf in result.get('failed_ids', []) for leaf in covered)
                or not all(isinstance(record, dict) and all(record.get(phase) in
                    ('passed', 'failed', 'skipped', 'error', 'not_run') for phase in ('setup', 'call', 'teardown'))
                    for record in phases)
                or (verdict == 'failed' and not any(record['setup'] == 'passed' and record['call'] == 'failed'
                                                   for record in phases))
                or (verdict == 'passed' and not all(all(record[phase] == 'passed'
                    for phase in ('setup', 'call', 'teardown')) for record in phases))
                or (verdict == 'passed' and (result['completed'] is not True
                    or (any(leaf != node for leaf in covered) and result.get('not_passed') != 0)))):
            continue
        admitted[node] = reading
    return {**body, **{key: binding[key] for key in LEARNING if key in binding}, 'readings': admitted}


def _executable(python: str) -> dict:
    """The interpreter that ran the tests: its path as run; its version, G6's own when it is the interpreter running
    G6, else as its virtual environment's ``pyvenv.cfg`` records it (it is never started to ask: "" when neither
    says); and the SHA-256 of its file ("" when that cannot be read)."""
    exe = python if os.path.isabs(python) else (find_program(python) or python)   # "python" in a frozen build
    real = os.path.realpath(exe)
    version = ""
    if os.path.normcase(real) == os.path.normcase(os.path.realpath(sys.executable)):
        version = platform.python_version()
    else:
        for cfg in (Path(exe).parent / "pyvenv.cfg", Path(exe).parent.parent / "pyvenv.cfg"):
            try:
                lines = cfg.read_text(encoding="utf-8").splitlines()
            except OSError:
                continue
            settings = {key.strip(): value.strip() for key, sep, value in (line.partition("=") for line in lines) if sep}
            version = settings.get("version") or settings.get("version_info", "")
            break
    sha = hashlib.sha256()
    try:
        with open(real, "rb") as handle:
            for block in iter(lambda: handle.read(1 << 20), b""):
                sha.update(block)
    except OSError:
        return {"path": python, "version": version, "sha256": ""}
    return {"path": python, "version": version, "sha256": sha.hexdigest()}


def _body(*, started_at: str, finished_at: str, before: dict, after: dict, base_commit: str, python: str,
          requested: list[str], found: dict, ignored: dict[str, str] | None = None,
          observed: dict | None = None) -> dict:
    """A receipt's body (schema ``g6.test_receipt/1``) for one confined run: ``before`` and ``after`` are the run's
    ``repo_tests.snapshot`` before and after it, digested as the patch review digests its ``artifact_digest``;
    ``found`` is the run's result; ``ignored`` the git-ignored Python files G6 did not judge, path to SHA-256
    (``repo_tests.Ignored.other``), bound here because the digest leaves them out. ``test_outcomes`` records every
    collected node's setup, call and teardown dispositions as G6 read them, including phases not run. ``repo_env``: each variable
    ``G6_REPO_ENV`` gave the tests, with the SHA-256 of its value, never the value; ``env_set_by_g6``: the variables G6
    set itself (the folder Hypothesis keeps its database in). ``observed``: the run's custody observation
    (``custody_runs.observation``), kept beside the rest when there is one."""
    from g6 import __version__
    from g6.workforce.repo_tests import read_report

    report = read_report(found)
    if not report.valid:
        raise ValueError("G6_E_TEST_REPORT_UNKNOWN: the runner report is unknown")
    found = report.wire()

    return {"schema": SCHEMA, "execution_id": uuid.uuid4().hex, "started_at": started_at, "finished_at": finished_at,
            "g6_version": __version__, "source_before": digest(before), "source_after": digest(after),
            "base_commit": base_commit, "executable": _executable(python),
            "tests": {"requested": list(requested), "collected": list(found.get("collected_ids") or []),
                      "deselected": int(found.get("deselected") or 0), "omitted": list(found.get("omitted_ids") or [])},
            "test_outcomes": report.dispositions(),
            "command": found.get("command", ""), "isolation": dict(found.get("isolation") or {}),
            "ignored_inputs": dict(sorted((ignored or {}).items())),
            "repo_env": dict(found.get("repo_env") or {}), "env_set_by_g6": list(found.get("env_set_by_g6") or []),
            "result": {key: found.get(key) for key in ("verdict", "passed", "failed", "not_passed", "total",
                                                       "failed_ids", "completed", "degraded")},
            **({"observed": observed} if observed is not None else {})}


def counts_as_pass(body: dict) -> bool:
    """Whether a receipt's run is a pass: pytest's verdict ``passed`` with at least one test, nothing skipped or left
    unrun, the run complete and not degraded (the patch review's rule). "1 passed, 50 skipped" is not a pass."""
    # An observation is learning evidence only, never a passing stated pytest requirement or gate check.
    if body.get('schema') == OBSERVATION_SCHEMA:
        return False
    result = body.get("result") if isinstance(body.get("result"), dict) else {}
    return (result.get("verdict") == "passed" and isinstance(result.get("total"), int) and result["total"] > 0
            and result.get("not_passed") == 0 and result.get("completed") is True and not result.get("degraded"))


def _record_observation(root: Path, node: str, source, ran: dict) -> str:
    """Receipt for G6's own confined observation runner, kept separate from pytest-pass authority."""
    from g6.harness.behaviour_runner import ExecutableSource
    from g6.workforce import repo_tests

    found = repo_tests.read_observation(ran)
    if (type(source) is not ExecutableSource or found is None or not found.get('source_before')
            or not found.get('isolation', {}).get('backend')):
        return ''
    reading = found['g6_observation']
    body = {'schema': OBSERVATION_SCHEMA, 'execution_id': uuid.uuid4().hex,
            'repository_id': repository_id(root), 'source_before': found['source_before'],
            'source_after': found['source_before'], 'bootstrap_sha256': found.get('bootstrap_sha256', ''),
            'check_digests': {node.partition('::')[0]: hashlib.sha256(source.encode('utf-8')).hexdigest()},
            'observation_digest': digest(source.observation), 'tests': {'requested': [node], 'collected': [node]},
            'isolation': found['isolation'], 'result': {'verdict': found['verdict'],
                'completed': reading['result'] in {'passed', 'failed'}, 'degraded': reading['result'] == 'error',
                'observations': reading.get('observations')}}
    return _record(body)


__all__ = ["ARTIFACT_MISMATCH", "CHECKER_SCHEMA", "KIND", "MATCHED", "RECOVERY", "RUN_SCHEMA", "SCHEMA",
           "STORE_UNREADABLE", "UNKNOWN", "check",
           "counts_as_pass", "lookup", "receipt_id", "store_path"]
