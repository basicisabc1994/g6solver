"""Model-free controls for candidate admission and collection comparisons."""
from pathlib import Path
from tests.harness.recorded_assessment import no_base_observations

import pytest

from g6.core.git_name import GitName
from g6.harness import patch_review as review
from g6.workforce import repo_tests as rt, verify
from tests.harness.efu2_cases import PASSED, report
from tests.harness.test_patch_review import result


def test_derivation_never_reads_a_changed_name_rejected_by_the_disk_rule(monkeypatch):
    root = Path.cwd()
    rejected = GitName(b"tests/harness/test_selection_followup2.py")
    admitted = GitName(b"src/g6/workforce/verify.py")
    disk = rt._disk
    monkeypatch.setattr(rt, "_git", lambda *a: admitted.raw + b"\0")
    monkeypatch.setattr(rt, "_disk", lambda repo, rel: None if rel == rejected else disk(repo, rel))
    read = []
    change = rt.Change(root, "HEAD", "a" * 40, "a" * 40, (rejected,), {}, {}, (), ())
    assert rt.derive_tests(change, read_file=lambda path: read.append(path) or "") == ([], 0)
    assert read == [root / admitted]


def test_an_absent_changed_module_remains_an_import_target():
    path = "tests/harness/test_selection_followup2.py"
    selected = verify.test_selection(Path.cwd(), ["removed.py"], candidates=[path],
                                     read_file=lambda _: "import removed\n")
    assert selected[path] == [{"rule": "imports", "distance": 1}, {"rule": "names"}]


@pytest.mark.parametrize("verdict", ["failed", "collection_error"])
@pytest.mark.parametrize("baseline, expected", [
    ("passed", "defect_detected"), ("failed", "supported_within_scope"),
    (None, "insufficient_evidence"),
])
def test_collection_comparison_decides_whether_the_patch_caused_a_defect(monkeypatch, verdict, baseline, expected):
    from g6.harness import change_map, library_review_gate
    from g6.harness.workflow import evidence

    path = "tests/harness/test_selection_followup2.py"
    node = path + "::test_sum"
    broken = result(verdict=verdict, output=f"ERROR collecting {path}\n",
                    messages={path: "ImportError"}, collection_stopped=True)
    replay = {"verdict": "not_run", "said": "recorded comparison", "patched": verdict,
              "output": "", "rootdir": "", "test_outcomes": None, "failed_ids": [],
              "setup_errors": {}, "collected_ids": [], "omitted_ids": []}
    if baseline is not None:
        replay["baseline"] = baseline
    calls = []

    def execute(root, ids, *, change=None, **kw):
        calls.append(("base" if change is not None else "patch", list(ids)))
        if change is not None:
            return {path: replay}
        return report(PASSED, test_outcomes={node: PASSED}, collected_ids=[node]) if ids == [node] else broken

    monkeypatch.setattr(rt, "related_texts", lambda *a: ({}, {}))
    monkeypatch.setattr(rt, "test_related", lambda *a: [])
    monkeypatch.setattr(rt, "loadable_changes", lambda *a: {})
    monkeypatch.setattr(rt, "ignored_inputs", lambda *a: rt.Ignored((), {}, True))
    monkeypatch.setattr(rt, "diff_text", lambda *a: "")
    monkeypatch.setattr(rt, "derive_tests", lambda *a, **kw: ([path], 0))
    monkeypatch.setattr(library_review_gate, "apply_review", lambda *a: None)
    monkeypatch.setattr(evidence, "capture_sources", lambda *a: {})
    monkeypatch.setattr(review, "_check_shas", lambda *a: {node: "c" * 64})
    monkeypatch.setattr(review, "_execute", execute)
    monkeypatch.setattr(review, "_at_base", no_base_observations)
    monkeypatch.setattr(review, "_run_again", lambda *a: {})
    monkeypatch.setattr(review, "_closing", lambda *a, **kw: ({node: False}, [], {}))
    monkeypatch.setattr(review, "_gate", lambda *a: {"receipts": [], "findings": []})
    monkeypatch.setattr(review, "_change_neighbourhood", lambda *a, **kw: change_map.empty())
    root = Path.cwd()
    change = rt.Change(root, "HEAD", "a" * 40, "a" * 40, ("calc.py",), {}, {}, ("calc.py",), ())
    req = review.Requirement(id="R1", text="The sum is preserved", checks=[node], kind="preserve")
    now = review.time.monotonic()
    assessment = review._assess(root, change, [req], [node], [node], {node: node}, {}, "a" * 64, "sum", "", {},
                                deadline=now + 30, limit=now + 40, started=now)["assessment"]
    assert assessment["outcome"] == expected, assessment["reasons"]
    assert calls == [("patch", [node]), ("patch", [path]), ("base", [path])]
    if baseline == "failed":
        assert any("did not pass at the base commit either" in text for text in assessment["unknowns"])
        assert not any(reason["code"] == "selection_not_tested" for reason in assessment["reasons"])


def test_collection_with_known_absent_loading_still_names_the_loading_gap():
    raw = result(verdict="collection_error", output="ERROR collecting test_sum.py\n",
                 messages={"test_sum.py": "ImportError"}, collection_stopped=True)
    change = rt.Change(Path.cwd(), "HEAD", "a" * 40, "a" * 40, ("calc.py",), {}, {}, ("calc.py",), ())
    raw.update(loaded_complete=True, loaded_inside={}, loaded_outside={})
    assert rt.read_report(raw).valid
    notes = rt.selection_audit(change, {"test_sum.py": raw})
    assert notes == ["1 selected files did not load the changed code: test_sum.py"]
