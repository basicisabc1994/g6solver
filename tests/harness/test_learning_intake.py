# SPDX-License-Identifier: Apache-2.0
"""Learning intake (1.0 wave 3, part W3b): a reproduced defect a review ran becomes one failure record, once.

What these tests replace: G6's confined runs (``verification_search._run_check`` gives a recorded result and its
receipt) and the typed event writer (events are validated against the registered schema and kept in memory). They say
nothing about confinement. The outcome chain, the receipt store and the failure ledger are the real ones, in a
temporary ``G6_HOME``. No model is called.
"""
from __future__ import annotations

import dataclasses
import hashlib
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.core.git_name import GitName
from g6.core.ledger import ChainLedger, LedgerError, digest
from g6.distill.intake import FailureIntake
from g6.distill.ledger import Stores, failure_writer
from g6.distill.records import FailureRecord
from g6.harness import outcome_history as h
from g6.harness import review_memory as rm
from g6.harness import session_frame as sf
from g6.harness import verification_search as vs
from g6.harness.workflow import typed_schema
from g6.harness.workflow.typed_writer import WriteResult
from g6.harness.workflow_boundary import EventBoundary
from g6.workforce import receipt_store, repo_tests
from tests.harness.test_proposed_checks import result

TASK, PROJECT = "a" * 64, "b" * 64
CALC = ("def scale(value, factor=2):\n    total = value * factor\n    if total > 100:\n        return 100\n"
        "    return total\n\n\ndef add(a, b):\n    return a + b\n")
BUG = CALC.replace("return total\n", "return total + 1  # BUG\n")
OTHER = ("def clamp(value, top=10):\n    total = value * top\n    if total > 100:\n        return 100\n"
         "    return total\n")
SCALE = "from calc import scale\n\n\ndef test_scale():\n    assert scale(2) == 4\n"
ADD = "from calc import add\n\n\ndef test_add():\n    assert add(2, 3) == 5\n"
CLAMP = "from other import clamp\n\n\ndef test_clamp():\n    assert clamp(2) == 20\n"


def check(ident, file, source, *, intent="preserve", test=""):
    return vs.proposed_checks([{"id": ident, "requirement_id": "R", "intent": intent, "file": file,
                                "source": source, **({"test": test} if test else {})}], {"R"})[0]


class Rig:
    """One temporary home, one or more plain folders standing in for repositories, one checked session frame."""

    def __init__(self, tmp_path, monkeypatch):
        self.tmp, self.monkeypatch = tmp_path, monkeypatch
        self.allowed, self.events, self.runs, self.executions = True, [], [], 0
        #: (source, at_base) -> "passed" | "failed" | "error" | "no_receipt"; the default reads the working tree.
        self.outcomes: dict = {}
        monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
        monkeypatch.delenv("G6_LEARNING", raising=False)
        monkeypatch.delenv("G6_LEARNED_ROUTER", raising=False)
        monkeypatch.setattr(h, "repository_id", lambda root: digest(["repository", Path(root).name]))
        monkeypatch.setattr(sf.Frame, "_restore", lambda frame: None)
        monkeypatch.setattr(sf.Frame, "learning_allowed", lambda frame: self.allowed)
        monkeypatch.setattr(sf.Frame, "learning_held", lambda frame: not self.allowed)
        monkeypatch.setattr(sf.Frame, "_events", lambda frame: [
            SimpleNamespace(kind=e.kind, data=e.data, event_id=e.result.event_id, task=TASK) for e in self.events])
        monkeypatch.setattr(sf.typed_writer, "append_typed", self._append)
        monkeypatch.setattr(vs, "_run_check", self._run)
        self.repo = self.repository("repo", {"calc.py": BUG, "other.py": OTHER})
        self.frame = self.session(TASK)

    def session(self, task):
        record = SimpleNamespace(project=PROJECT, events=lambda **kw: ())
        return sf.Frame(EventBoundary(record, task, "c" * 32, PROJECT, "repair"), self.repo, task, client="codex",
                        attachments=())

    def repository(self, name, files):
        root = self.tmp / name
        root.mkdir()
        for rel, text in files.items():
            (root / rel).write_text(text, encoding="utf-8", newline="\n")
        return root

    def _append(self, record, task, run, kind, **kw):
        data = dict(kw["data"], w_version=1, session_id=kw["session_id"], phase=kw["phase"], seq=len(self.events))
        if kw.get("invocation_id"):
            data["invocation_id"] = kw["invocation_id"]
        assert typed_schema.validate(kind, data) == (), (kind, data)
        occurrence = kw.get("occurrence_id") or hashlib.sha256(str(len(self.events)).encode()).hexdigest()
        for event in self.events:
            if event.kind == kind and event.occurrence == occurrence:
                return dataclasses.replace(event.result, status="duplicate")
        found = WriteResult("written", hashlib.sha256((kind + occurrence).encode()).hexdigest(), occurrence,
                            len(self.events))
        self.events.append(SimpleNamespace(kind=kind, data=data, result=found, occurrence=occurrence))
        return found

    def _run(self, change, placed, source, node, *, at_base, **kwargs):
        self.runs.append((node, at_base))
        said = self.outcomes.get((str(source), at_base))
        if said is None:   # the planted bug is in the working tree only; the base commit is sound
            wrong = not at_base and "BUG" in (Path(change.repo) / "calc.py").read_text(encoding="utf-8")
            said = "failed" if wrong and "scale" in source else "passed"
        if said == "error":
            return {"verdict": "collection_error", "said": "the tests could not be collected", "output": "",
                    "seconds": 0.1, "isolation": {"backend": "synthetic-unit-fixture"}}
        ran = result(failed=[node]) if said == "failed" else result([node])
        ran["completed"] = ran["verdict"] == "passed"
        if said == "no_receipt":
            return ran
        self.executions += 1
        artifact = digest({"tree": (Path(change.repo) / "calc.py").read_text(encoding="utf-8"), "base": at_base})
        ran["source_before"] = artifact
        binding = repo_tests._learning_binding(
            ran, [node], repository=h.repository_id(change.repo),
            check_digests={node.partition("::")[0]: hashlib.sha256(str(source).encode()).hexdigest()})
        ran["receipt"] = receipt_store._record({
            "schema": receipt_store.SCHEMA, "execution_id": self.executions, "source_before": artifact,
            "source_after": artifact, "tests": {"requested": [node], "collected": [node]},
            "result": dict(ran), **binding})
        return ran

    def change(self, files=("calc.py",), repo=None):
        # The changed files as a review has them: names git listed, which compare and join paths and never format.
        return SimpleNamespace(repo=repo or self.repo, files=[GitName(rel.encode()) for rel in files], sources=(),
                               base_commit="b" * 40)

    def review(self, proposed=(), files=("calc.py",), *, repo=None, frame=None, scope_manifest=None):
        """The review's own order at its learning seam (``patch_review._assess``): retrieve, rerun the retained
        checks, run the new ones, record every executed check, then ``after_execution``."""
        change = self.change(files, repo)
        with sf.use(frame or self.frame):
            reused = rm.retained(change, None, requirement="R", scope_manifest=scope_manifest)
            search = None
            if reused:
                search = vs.search(change, list(reused), vs.placements(change.repo, list(reused)),
                                   deadline=vs._clock() + 60, artifact="a" * 64, origins=reused.origins,
                                   attempts=reused.attempts)
            if proposed:
                fresh = vs.search(change, list(proposed), vs.placements(change.repo, list(proposed)),
                                  deadline=vs._clock() + 60, artifact="a" * 64)
                if search is None:
                    search = fresh
                else:
                    for field in ("activities", "outcomes"):
                        getattr(search, field).extend(getattr(fresh, field))
            for one, node, patch, base, classification, origin, differs in (search.outcomes if search else ()):
                h.record_check(change, one, node, patch, base, classification, origin=origin,
                               refuted_by_difference=differs)
            rm.after_execution(sf.current(), {"change": change, "search": search, "runs": [], "retrieval": reused,
                                              "task": "keep scale"})
        return SimpleNamespace(change=change, retained=reused, search=search)

    def of(self, kind):
        return [e.data for e in self.events if e.kind == kind]

    def failures(self):
        return Stores().for_model(FailureRecord).list()

    def rows(self, repo=None):
        return h.read(repo or self.repo).rows

    def home_files(self):
        home = self.tmp / "home"
        return sorted(str(p.relative_to(home)) for p in home.rglob("*") if p.is_file()) if home.exists() else []


@pytest.fixture
def rig(tmp_path, monkeypatch):
    return Rig(tmp_path, monkeypatch)


def test_a_reproduced_defect_adds_one_failure_record_with_its_custody(rig):
    """W3 test 1. The record exists when the review returns: intake is not left for a later hook."""
    done = rig.review([check("c-scale", "test_scale_kept.py", SCALE, test="test_scale")])

    [row] = rig.rows()
    assert row["classification"] == "counterexample"
    custody = row["custody"]
    assert custody["origin_task_id"] == TASK and custody["scope_id"] == rm.scope_id()
    assert custody["build_sha256"] == rm.build_sha256() and custody["source_class"] == "executed_public"
    assert [s["qualname"] for s in custody["symbols"]] == ["scale"]

    [record] = rig.failures()
    assert (record.kind, record.source, record.split) == ("missed_defect", "outcome_history", "training")
    assert record.case_ref == digest(row)
    kept = record.provenance["custody"]
    assert kept["row"] == digest(row) and kept["receipt"] == row["receipt"]
    assert kept["origin_task_id"] == TASK and kept["scope_id"] == custody["scope_id"]
    assert record.g6_commit == rm.build_label() and rm.build_sha256()[:16] in record.g6_commit
    assert {e.digest for e in record.evidence} >= {digest(row), row["receipt"], row["base_receipt"]}

    [event] = rig.of("failure_captured")
    assert event["status"] == "saved" and event["failure_sha256"] == record.record_id
    assert event["receipt_sha256"] == row["receipt"] and event["origin_task_id"] == TASK
    assert event["source_class"] == "executed_public" and event["build_sha256"] == rm.build_sha256()
    assert done.search.outcomes[0][4] == "counterexample"


def test_a_passing_check_is_no_failure(rig):
    rig.review([check("c-add", "test_add_kept.py", ADD, test="test_add")])
    assert [row["classification"] for row in rig.rows()] == ["not_refuted"]
    assert rig.failures() == [] and rig.of("failure_captured") == []


@pytest.mark.parametrize("forgery", ["classification", "repository", "receipt", "setup_error", "unbound"])
def test_a_row_its_receipts_do_not_admit_adds_no_entry(rig, forgery):
    """W3 test 2. The stored classification is never trusted alone: each row is read against its receipts again."""
    done = rig.review([check("c-scale", "test_scale_kept.py", SCALE, test="test_scale"), check("c-add", "test_add_kept.py", ADD, test="test_add")])
    good, passed = [next(r for r in rig.rows() if r["classification"] == c)
                    for c in ("counterexample", "not_refuted")]
    forged = dict(good)
    if forgery == "classification":   # a pass relabelled as a reproduced defect
        forged = {**passed, "classification": "defect_detected"}
    elif forgery == "repository":
        forged["repository_id"] = "f" * 64
    elif forgery == "receipt":
        forged["receipt"] = "f" * 64
    elif forgery == "setup_error":
        forged = {**good, "classification": "check_error"}
    elif forgery == "unbound":   # a receipt of another check's run
        forged = {**good, "receipt": passed["receipt"], "artifact_digest": passed["artifact_digest"],
                  "source_after": passed["source_after"]}
    before = rig.failures()
    assert len(before) == 1

    assert rm.intake(forged) == ("rejected", "")
    ChainLedger(h.store_path(good["repository_id"])).append(h.KIND, digest(forged), forged)
    assert digest(forged) not in {digest(r) for r in rig.rows()}
    rig.monkeypatch.setattr(rm, "_state", lambda: {"schema": rm.STATE_SCHEMA, "invocations": 1, "consolidated": 0,
                                                   "pending": [digest(forged)], "tallies": {}})
    with sf.use(rig.frame):   # a later entry reads the chain again and still saves nothing for it
        rm.after_execution(rig.frame, {"change": done.change, "search": None, "runs": [], "retrieval": None})
    assert rig.failures() == before
    assert [e["status"] for e in rig.of("failure_captured")] == ["saved"]


def test_replay_after_a_crash_is_idempotent_and_a_conflicting_event_is_refused(rig):
    """W3 test 7. A duplicate is returned, never replaced; another payload under the same event is refused."""
    done = rig.review([check("c-scale", "test_scale_kept.py", SCALE, test="test_scale")])
    [row] = rig.rows()
    [first] = rig.failures()

    assert rm.intake(row, round_number=9) == ("duplicate", first.record_id)   # a retry at a later round and time
    with sf.use(rig.frame):
        rig.monkeypatch.setattr(rm, "_state", lambda: {"schema": rm.STATE_SCHEMA, "invocations": 1,
                                                       "consolidated": 0, "pending": [digest(row)], "tallies": {}})
        rm.after_execution(rig.frame, {"change": done.change, "search": None, "runs": [], "retrieval": None})
    assert rig.failures() == [first]
    assert [e["status"] for e in rig.of("failure_captured")] == ["saved", "duplicate"]

    record, context = rm.failure_of(row)
    other = FailureRecord(**{**record.model_dump(mode="json", exclude={"record_id"}),
                             "provenance": {"custody": {**record.provenance["custody"], "receipt": "f" * 64}}})
    with pytest.raises(LedgerError, match="conflicting replay"), failure_writer():
        FailureIntake().execution(other, context)
    assert rig.failures() == [first]


def test_with_learning_held_nothing_is_written_and_nothing_is_reused(rig):
    """Brief: with ``learning_allowed()`` false, intake and consolidation write nothing; the review goes on cold."""
    rig.review([check("c-scale", "test_scale_kept.py", SCALE, test="test_scale")])
    files, events, runs = rig.home_files(), len(rig.events), len(rig.runs)

    rig.allowed = False
    done = rig.review([check("c-scale", "test_scale_kept.py", SCALE, test="test_scale")])
    assert list(done.retained) == [] and done.retained.candidates == []
    assert done.search.outcomes[0][4] == "counterexample"   # the review itself ran as a cold one
    assert rig.home_files() == files
    # the run observer still notes each execution; nothing of learning is written
    assert {e.kind for e in rig.events[events:]} <= {"check_recorded"}
    assert len(rig.runs) == runs + 2 and len(rig.rows()) == 1 and len(rig.failures()) == 1

    rig.allowed = True
    rig.monkeypatch.setenv("G6_LEARNING", "off")
    held = rig.review([check("c-scale", "test_scale_kept.py", SCALE, test="test_scale")])
    assert list(held.retained) == [] and rig.home_files() == files
    assert [e.kind for e in rig.events[events:] if e.kind != "check_recorded"] == []
    for off in (True, False):   # consolidation asked for directly is held the same way
        rig.allowed = off
        with sf.use(rig.frame):
            assert rm.consolidate(rig.frame, rig.repo) == {}
    assert rig.home_files() == files and len(rig.failures()) == 1
    assert [e.kind for e in rig.events[events:] if e.kind != "check_recorded"] == []


def test_a_failure_inside_learning_never_reaches_the_review(rig, monkeypatch):
    """A ranking or intake fault falls back to the plain review: no exception, and no regression check is dropped."""
    rig.review([check("c-scale", "test_scale_kept.py", SCALE, test="test_scale")])

    def broken(*args, **kwargs):
        raise OSError("store unreadable")

    monkeypatch.setattr(rm, "_after", broken)
    monkeypatch.setattr(rm, "rank", broken)
    done = rig.review()
    assert len(done.retained) == 1 and done.retained.candidates[0]["match"] == "module"
    assert done.search.outcomes[0][4] == "counterexample"
