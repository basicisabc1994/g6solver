"""Lead-adopted repair rules, using recorded runs and local bounded selector fixtures."""

from tests.harness.recorded_assessment import no_base_observations
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys
from types import SimpleNamespace
from uuid import uuid4

import pytest

from g6.bundles import agent_change
from g6.harness import patch_review as review
from g6.workforce import repo_tests as rt, verify
from tests.harness.test_patch_review import result
from tests.workforce.test_tests_touched import fixture_change, loading_report


@pytest.fixture
def scratch():
    folder = Path.cwd() / ".build" / ("selection-repair-" + uuid4().hex)
    folder.mkdir(parents=True)
    yield folder
    assert folder.resolve().is_relative_to((Path.cwd() / ".build").resolve())
    shutil.rmtree(folder)


def write(root, files):
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


@pytest.mark.parametrize("extra", [{}, {"pkg/__init__.py": ""}, {"tests/__init__.py": ""}])
@pytest.mark.parametrize("walk", [False, True])
def test_root_initializer_returns_in_a_bounded_child(scratch, extra, walk):
    files = {"core.py": "VALUE = 1\n", "tests/test_api.py": "import core\n", **extra}
    write(scratch, files)
    expected = verify.test_selection(scratch, ["core.py"], candidates=None if walk else list(files))
    write(scratch, {"__init__.py": ""})
    code = ("import json; from pathlib import Path; from g6.workforce import verify; "
            f"print(json.dumps(verify.test_selection(Path({str(scratch)!r}), ['core.py'], "
            f"candidates={None if walk else [*files, '__init__.py']!r})))")
    ran = subprocess.run([sys.executable, "-B", "-X", "utf8", "-c", code],
                         capture_output=True, text=True, timeout=3, check=True)
    assert json.loads(ran.stdout) == expected


def test_root_initializer_alone_returns_in_a_bounded_child(scratch):
    write(scratch, {"__init__.py": ""})
    code = ("from pathlib import Path; from g6.workforce import verify; "
            f"assert verify.test_selection(Path({str(scratch)!r}), [], candidates=['__init__.py']) == {{}}")
    subprocess.run([sys.executable, "-B", "-X", "utf8", "-c", code], timeout=3, check=True)


@pytest.mark.parametrize("name", ["/__init__.py", "../__init__.py", "../pkg/__init__.py", "drive_absolute"])
def test_escaped_initializer_never_adds_a_root_above_the_repository(scratch, name):
    if name == "drive_absolute":
        if os.name != "nt":
            pytest.skip("Windows absolute drive spelling")
        name = scratch.drive + "/pkg/__init__.py"
    code = ("from pathlib import Path, PurePosixPath\n"
            "from g6.workforce import verify, repo_tests as rt\n"
            "Path.is_file = lambda self: False\n"
            "original = rt._import_names\n"
            "def names(rel, roots):\n"
            "    assert all(not PurePosixPath(root).is_absolute() and not Path(root).drive "
            "and '..' not in PurePosixPath(root).parts "
            "for root in roots)\n"
            "    return original(rel, roots)\n"
            "rt._import_names = names\n"
            f"assert verify.test_selection(Path({str(scratch)!r}), [], candidates=[{name!r}]) == {{}}\n")
    subprocess.run([sys.executable, "-B", "-X", "utf8", "-c", code], timeout=3, check=True)


def test_only_ancestor_roots_are_tried_without_changing_any_import_name(scratch, monkeypatch):
    files = {"pkg/__init__.py": "", "pkg/nested/__init__.py": "",
             "pkg/nested/api.py": "", "src/ns/core.py": "", "custom/part/core.py": "",
             "loose/test_api.py": "", "tests/deep/test_api.py": ""}
    write(scratch, files)
    roots = {".", "src", "custom", "loose", "tests/deep"}
    original = rt._import_names
    seen = {}

    def names(rel, candidates):
        candidates = tuple(candidates)
        seen[rel] = (original(rel, candidates), candidates)
        return seen[rel][0]

    monkeypatch.setattr(rt, "_import_names", names)
    verify.test_selection(scratch, [], candidates=list(files), roots=("custom",))
    assert set(seen) == set(files)
    for rel, (aliases, candidates) in seen.items():
        assert aliases == original(rel, roots)
        assert all(root == "." or PurePosixPath(rel).is_relative_to(root) for root in candidates)


def test_top_initializer_keeps_all_nested_and_namespace_import_names(scratch):
    files = {"__init__.py": "", "pkg/__init__.py": "", "pkg/nested/__init__.py": "",
             "pkg/nested/api.py": "", "src/ns/core.py": "", "custom/part/core.py": "",
             "loose/test_api.py": "", "tests/deep/test_api.py": ""}
    write(scratch, files)
    roots = {".", "src", "custom", "loose", "tests/deep"}
    expected = {rel: sorted(rt._import_names(rel, roots)) for rel in files}
    code = ("import json\nfrom pathlib import Path\nfrom g6.workforce import verify, repo_tests as rt\n"
            "original = rt._import_names\nseen = {}\n"
            "def names(rel, roots):\n    seen[rel] = sorted(original(rel, roots))\n    return set(seen[rel])\n"
            "rt._import_names = names\n"
            f"verify.test_selection(Path({str(scratch)!r}), [], candidates={list(files)!r}, roots=('custom',))\n"
            "print(json.dumps(seen))\n")
    ran = subprocess.run([sys.executable, "-B", "-X", "utf8", "-c", code],
                         capture_output=True, text=True, timeout=3, check=True)
    assert json.loads(ran.stdout) == expected


def test_selection_expiration_discards_partial_results(scratch, monkeypatch):
    files = {"core.py": "", "tests/test_a.py": "import core\n", "tests/test_b.py": "import core\n"}
    change = fixture_change(scratch, monkeypatch, files, changed=("core.py",))
    reads = []
    selected, more = rt.derive_tests(change, time_up=lambda: len(reads) == 2,
                                     read_file=lambda p: reads.append(p) or p.read_text(encoding="utf-8"))
    assert selected == [] and more == 0
    assert selected.completed is False
    assert len(reads) == 2


def test_expired_selection_never_starts_a_default_walk(monkeypatch):
    def unexpected(*a, **kw):
        raise AssertionError("an expired selection must not walk")

    monkeypatch.setattr(Path, "rglob", unexpected)
    assert verify.test_selection(Path.cwd(), [], time_up=lambda: True) is None


def test_selection_checks_the_clock_between_default_walk_files(scratch, monkeypatch):
    walked = []

    def listing(root, pattern):
        for name in ("a.py", "b.py", "c.py"):
            walked.append(name)
            yield root / name

    monkeypatch.setattr(Path, "rglob", listing)
    assert verify.test_selection(scratch, [], time_up=lambda: len(walked) >= 2) is None
    assert walked == ["a.py", "b.py"]


def test_unreadable_and_large_files_are_named_after_ceiling_without_reading_large_files(scratch, monkeypatch):
    files = {"core.py": "", "middle.py": "import core\n", "tests/test_large.py": "#" * 1_000_001,
             "tests/test_a.py": "import core\n", "tests/test_b.py": "import core\n",
             "tests/test_indirect.py": "import middle\n"}
    change = fixture_change(scratch, monkeypatch, files, changed=("core.py", "tests/test_large.py"))
    read = []

    def reader(path):
        read.append(path.relative_to(scratch).as_posix())
        assert path.name != "test_large.py"
        if path.name == "middle.py":
            raise OSError("synthetic unreadable file")
        return path.read_text(encoding="utf-8")

    selected, more = rt.derive_tests(change, limit=1, read_file=reader)
    assert selected == ["tests/test_large.py"]
    assert more == 2 and selected.unreached == ["tests/test_a.py", "tests/test_b.py"]
    notes = rt.selection_notes(selected)
    assert all("safety ceiling" in line for line in notes[1:3])
    assert any("middle.py" in line and "could not read" in line for line in notes[3:])
    assert any("tests/test_large.py" in line and "1000000 bytes" in line for line in notes[3:])
    assert set(read) == set(files) - {"tests/test_large.py"}


def test_other_reader_refusals_still_stop_selection(scratch, monkeypatch):
    change = fixture_change(scratch, monkeypatch, {"core.py": ""}, changed=("core.py",))

    def reader(path):
        raise rt.RepoRefused("G6_E_INPUT_VALIDATION", "a stricter reader refused this file")

    with pytest.raises(rt.RepoRefused, match="stricter reader"):
        rt.derive_tests(change, read_file=reader)


def test_candidate_metadata_oserror_is_named_without_stopping_selection(scratch, monkeypatch):
    files = {"core.py": "", "locked.py": "", "tests/test_core.py": "import core\n"}
    change = fixture_change(scratch, monkeypatch, files, changed=("core.py",))
    is_file = Path.is_file

    def checked(path):
        if path.name == "locked.py":
            raise PermissionError("synthetic metadata refusal")
        return is_file(path)

    monkeypatch.setattr(Path, "is_file", checked)
    tests, more = rt.derive_tests(change)
    assert tests == ["tests/test_core.py"] and more == 0
    assert any("locked.py" in note and "PermissionError" in note for note in rt.selection_notes(tests))


@pytest.mark.parametrize("size", [999_999, 1_000_000, 1_000_001])
def test_selection_reads_through_the_byte_cap_but_never_above_it(scratch, size):
    write(scratch, {"sample.py": "#" * size})
    read = []
    verify.test_selection(scratch, [], candidates=["sample.py"],
                           read_file=lambda p: read.append(p.name) or p.read_text(encoding="utf-8"))
    assert read == (["sample.py"] if size <= 1_000_000 else [])


def test_bom_is_removed_at_the_parser_for_a_callers_reader(scratch):
    files = {"core.py": "", "api.py": "import core\n", "tests/test_api.py": "import api\n"}
    write(scratch, files)
    expected = verify.test_selection(scratch, ["core.py"], candidates=list(files))
    actual = verify.test_selection(scratch, ["core.py"], candidates=list(files),
                                   read_file=lambda p: "\ufeff" + p.read_text(encoding="utf-8"))
    assert actual == expected
    assert actual["tests/test_api.py"] == [{"rule": "imports", "distance": 2}]


def test_non_test_text_is_released_after_parsing(scratch):
    files = {f"module_{i}.py": "VALUE = 1\n" for i in range(10)}
    write(scratch, files)
    counts = {"live": 0, "peak": 0, "read": 0}

    class Text(str):
        def __new__(cls):
            counts["read"] += 1
            counts["live"] += 1
            counts["peak"] = max(counts["peak"], counts["live"])
            return super().__new__(cls, "VALUE = 1\n")

        def __del__(self):
            counts["live"] -= 1

    verify.test_selection(scratch, [], candidates=list(files), read_file=lambda p: Text())
    assert counts["read"] == 10
    assert counts["peak"] <= 2


def test_escaped_candidate_is_never_read_or_selected(scratch):
    outside = scratch / "test_outside.py"
    outside.write_text("import core\n", encoding="utf-8")
    root = scratch / "root"
    root.mkdir()
    read = []
    assert verify.test_selection(root, ["core.py"], candidates=["../test_outside.py"],
                                 read_file=lambda p: read.append(p) or outside.read_text(encoding="utf-8")) == {}
    assert read == []


@pytest.mark.parametrize("statement, expected", [("from . import core", True), ("from .. import core", False)])
def test_relative_import_at_top_package_boundary(scratch, statement, expected):
    files = {"pkg/__init__.py": "", "pkg/core.py": "", "pkg/api.py": statement,
             "tests/test_api.py": "import pkg.api\n"}
    write(scratch, files)
    selection = verify.test_selection(scratch, ["pkg/core.py"], candidates=list(files))
    assert ("tests/test_api.py" in selection) is expected


@pytest.mark.skipif(os.name == "nt", reason="POSIX symbolic-link twin; Windows uses the acceptance junction test")
def test_derived_test_below_an_external_symbolic_link_is_excluded(scratch, monkeypatch):
    root, outside = scratch / "root", scratch / "outside"
    root.mkdir()
    write(outside, {"test_out.py": "import core\n"})
    link = root / "linked"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"symbolic links unavailable: {exc}")
    try:
        monkeypatch.setattr(rt, "_git", lambda *a, **kw: b"linked/test_out.py\0")
        change = rt.Change(root, "HEAD", "a" * 40, "a" * 40, ("core.py", "linked/test_out.py"),
                           {}, {}, ("core.py",), ())
        tests, more = rt.derive_tests(change)
        assert tests == [] and more == 0 and tests.unreached == []
    finally:
        link.unlink()


def test_derived_test_classified_outside_is_never_read_or_selected(scratch, monkeypatch):
    path = "tests/test_out.py"
    change = fixture_change(scratch, monkeypatch, {path: "import core\n"}, changed=(path,))
    # Exercise admission of a path the platform classifier rejected, without needing a junction privilege.
    monkeypatch.setattr(rt, "links_outside", lambda root, rel: rel == path)
    read = []
    selected, more = rt.derive_tests(change, read_file=lambda p: read.append(p) or p.read_text(encoding="utf-8"))
    assert selected == [] and more == 0 and selected.unreached == []
    assert read == []


def test_per_file_timeout_is_whole_seconds_left_capped_at_the_maximum(monkeypatch):
    monkeypatch.setattr(rt, "time", SimpleNamespace(monotonic=lambda: 10.25))
    calls = []
    def execute(ids, timeout_s):
        calls.append((ids, timeout_s))
        return {}
    list(rt.run_selection(None, ["test_a.py"], deadline=13.9, execute=execute))
    list(rt.run_selection(None, ["test_b.py"], deadline=10_000, execute=execute))
    assert calls == [(["test_a.py"], 3), (["test_b.py"], rt.MAX_TIMEOUT_S)]


def test_test_only_change_audits_the_edited_test():
    path = "tests/test_name.py"
    change = rt.Change(Path.cwd(), "HEAD", "a" * 40, "a" * 40, (path,), {}, {path: ""}, (), ())
    raw = loading_report({"test_name": path})
    assert rt.changed_modules(change) == (path,)
    assert rt.tests_change(change, raw)
    assert rt.selection_audit(change, {path: raw}) == []


def test_incomplete_inside_inventory_is_unknown(scratch):
    path = scratch / "loaded.json"
    path.write_text(json.dumps({"complete": False, "inside": {}}), encoding="utf-8")
    assert rt._loaded_inside(path) is None


PATH = "tests/harness/test_selection_repair1.py"
NODE = PATH + "::test_stated"
REAL_LEFT = review._left


def assessment(monkeypatch, selected, raw, *, replay=None, spend_after=None, expired=False):
    from g6.harness import change_map, library_review_gate
    from g6.harness.workflow import evidence

    calls = []
    def execute(root, ids, *, change=None, **kw):
        calls.append(("base" if change is not None else "patch", list(ids)))
        if change is not None:
            return {ids[0]: replay}
        return result([NODE]) if ids == [NODE] else raw

    for name, value in {"related_texts": ({}, {}), "test_related": [], "loadable_changes": {},
                        "ignored_inputs": rt.Ignored((), {}, True), "diff_text": ""}.items():
        monkeypatch.setattr(rt, name, lambda *a, _value=value, **kw: _value)
    if callable(selected):
        monkeypatch.setattr(rt, "derive_tests", selected)
    else:
        monkeypatch.setattr(rt, "derive_tests", lambda *a, **kw: (selected, len(getattr(selected, "unreached", []))))
    monkeypatch.setattr(library_review_gate, "apply_review", lambda *a: None)
    monkeypatch.setattr(evidence, "capture_sources", lambda *a: {})
    monkeypatch.setattr(review, "_check_shas", lambda *a: {NODE: "c" * 64})
    monkeypatch.setattr(review, "_execute", execute)
    monkeypatch.setattr(review, "_at_base", no_base_observations)
    monkeypatch.setattr(review, "_run_again", lambda *a: {})
    monkeypatch.setattr(review, "_closing", lambda *a, **kw: ({NODE: False}, [], {}))
    monkeypatch.setattr(review, "_gate", lambda *a: {"receipts": [], "findings": []})
    monkeypatch.setattr(review, "_change_neighbourhood", lambda *a, **kw: change_map.empty())
    if spend_after is not None:
        monkeypatch.setattr(review, "_left", lambda deadline: 0 if len(calls) >= spend_after else REAL_LEFT(deadline))
    change = rt.Change(Path.cwd(), "HEAD", "a" * 40, "a" * 40, ("calc.py",), {}, {}, ("calc.py",), ())
    req = review.Requirement(id="R1", text="Keep the sum", checks=[NODE], kind="preserve")
    now = review.time.monotonic()
    got = review._assess(Path.cwd(), change, [req], [NODE], [NODE], {NODE: NODE}, {}, "a" * 64, "sum", "", {},
                         deadline=now - 1 if expired else now + 30, limit=now + 40, started=now)["assessment"]
    return got, calls


def absent(raw):
    return {**raw, "loaded_inside": {}, "loaded_outside": {}, "loaded_complete": True}


def test_no_result_without_loading_still_needs_comparison(monkeypatch):
    got, _ = assessment(monkeypatch, [PATH], absent(result(verdict="no_tests_collected")))
    assert any(r["code"] == "derived_test_not_compared" for r in got["reasons"])


def test_preexisting_failure_without_loading_stays_unknown(monkeypatch):
    got, calls = assessment(monkeypatch, [PATH], absent(result(failed=[PATH + "::test_bad"])),
                            replay={"verdict": "not_run", "baseline": "failed"})
    assert ("base", [PATH]) in calls
    assert got["outcome"] == "supported_within_scope"
    assert any("did not pass at the base commit either" in s for s in got["unknowns"])


def test_no_load_failure_is_compared_with_the_issuer_rewrite_unchanged(monkeypatch):
    # D-5 stops the issuer edit: unknown and failure equally withhold its checked statement.
    got, calls = assessment(monkeypatch, [PATH], absent(result(failed=[NODE])),
                             replay={"verdict": "not_run", "baseline": "failed"})
    seen = got["requirement_evidence"]["observed"]
    assert seen[0]["verdicts"][NODE] == review.NOT_LOADED
    assert ("base", [PATH]) in calls


def test_issuer_distinguishes_no_load_from_a_failure():
    from g6.harness import requirement_evidence

    evaluated = [{"id": "R1", "text": "Keep the sum", "kind": "preserve",
                  "checks": [{"id": NODE, "verdict": "passed", "provenance": "stated"}]}]
    _, _, records = requirement_evidence.records_for(
        evaluated, [], artifact="a" * 64, base_commit="b" * 40, check_sha={NODE: "c" * 64},
        written=lambda check: False, environment={}, observed=[
            {"run": ["derived"], "verdicts": {NODE: "failed"}},
            {"run": ["derived"], "verdicts": {NODE: "changed_code_not_loaded"}}])
    assert [record.result for record in records] == ["pass", "fail", "unknown"]


def test_issuer_no_load_and_failure_equally_withhold_verification(monkeypatch):
    from tests.harness.efu2_cases import NODE as check, FAILED, PASSED, assess_runs, report

    control = assess_runs(monkeypatch, report(FAILED), report(PASSED))
    assert control["requirements"][0]["checked"] is True
    for verdict, code in [("failed", "advisory_check_failed"), (review.NOT_LOADED, "check_result_unknown")]:
        got = assess_runs(monkeypatch, report(FAILED), report(PASSED),
                          observed=[{"run": ["derived"], "verdicts": {check: verdict}}])
        requirement = got["requirements"][0]
        assert got["state"] == "qualified-draft"
        assert requirement["checked"] is False and requirement["refute"] is False
        assert requirement["caveats"] == [check]
        assert requirement["codes"] == [code]


def test_no_load_pass_is_information_only(monkeypatch):
    got, _ = assessment(monkeypatch, [PATH], absent(result([PATH + "::test_ok"])))
    assert got["outcome"] == "supported_within_scope"
    assert got["reasons"] == []
    assert any("did not load the changed code" in s for s in got["unknowns"])


def test_time_leftovers_have_audit_lines_and_never_start(monkeypatch):
    tests = [PATH, "tests/harness/test_selection_followup.py"]
    got, calls = assessment(monkeypatch, tests, result([PATH + "::test_ok"]), spend_after=2)
    assert calls == [("patch", [NODE]), ("patch", [PATH])]
    assert got["reasons"] == []
    assert f"{tests[1]}: not run (time budget)" in got["unknowns"]
    got, calls = assessment(monkeypatch, tests, result([PATH + "::test_ok"]), spend_after=1)
    assert calls == [("patch", [NODE])]
    assert all(f"{rel}: not run (time budget)" in got["unknowns"] for rel in tests)
    assert got["reasons"] == []


def test_selection_error_has_own_reason_and_words(monkeypatch):
    def broken(*a, **kw):
        raise ValueError("synthetic selection failure")

    got, _ = assessment(monkeypatch, broken, result())
    assert any(r["code"] == "selection_not_completed" for r in got["reasons"])
    rows = [r for r in got["scope"]["checks_skipped"] if r["tier"] == 2]
    assert any("selection stopped on an error" in r["reason"] and "no test was selected" in r["reason"] for r in rows)
    assert not any("synthetic selection failure" in r["reason"] for r in rows)


def test_real_review_clock_stops_selection_with_one_time_row(monkeypatch):
    def select(*a, **kw):
        assert kw["time_up"]()
        selected = rt.TestSelection({}, rt.MAX_DERIVED)
        selected.completed = False
        return selected, 0

    got, _ = assessment(monkeypatch, select, result(), expired=True)
    rows = [r for r in got["scope"]["checks_skipped"] if r["tier"] == 2]
    assert rows == [{"tier": 2, "check": "tests that touch the changed modules",
                     "reason": "time budget: selection did not finish"}]
    assert not any(r["code"] == "selection_not_completed" for r in got["reasons"])


def test_empty_selection_after_time_has_a_row(monkeypatch):
    got, _ = assessment(monkeypatch, [], result(), spend_after=1)
    assert {"tier": 2, "check": "tests that touch the changed modules", "reason": "time budget"} in got["scope"]["checks_skipped"]


def test_review_ceiling_names_every_omission_in_rows_and_ledger(monkeypatch):
    selected = rt.TestSelection({PATH: [{"rule": "changed"}], "tests/test_b.py": [{"rule": "names"}],
                                 "tests/test_c.py": [{"rule": "names"}]}, 1)
    got, _ = assessment(monkeypatch, selected, result([PATH + "::test_ok"]))
    for rel in selected.unreached:
        assert any(r["tier"] == 2 and r["check"] == rel and r["reason"] == "safety ceiling 1 files"
                   for r in got["scope"]["checks_skipped"])
        assert rel + ": not run (safety ceiling" in got["report"]


@pytest.mark.parametrize("failed", [False, True])
def test_bundle_counts_established_results_without_loading(monkeypatch, failed):
    from tests.efu4.test_nothing_established_inventory import clean, COUNTED

    counts = {"passed": 0, "failed": 1, "not_passed": 0, "total": 1} if failed else COUNTED
    first = absent(clean("fail" if failed else "pass", **counts))
    out = bundle_out(monkeypatch, first)
    row = next(row for row in out.rows if row["check"] == "Your tests on the change")
    assert row["result"] == ("failed" if failed else "passed")
    assert row["label"] == ("blocked-escalated" if failed else "qualified-draft")
    assert out.completion_state == row["label"]
    if failed:
        assert row["detail"].startswith("1 failed: ")
        assert all(node in row["detail"] for node in first["failed_ids"])
    else:
        assert row["detail"] == "1 passed"
    assert "1 selected files did not load the changed code: test_calc.py" in out.notes


def bundle_out(monkeypatch, first, paths=None):
    from g6 import coding_agent_gate
    from tests.efu4.test_nothing_established_inventory import clean

    path = "test_calc.py"
    change = SimpleNamespace(repo=Path.cwd(), files=("calc.py",), sources=("calc.py",),
                             before={path: "def test_add(): pass\n"}, after={path: "def test_add(): pass\n"},
                             renamed={}, runner_files=())
    monkeypatch.setattr(rt, "checked_repo", lambda *a: Path.cwd())
    monkeypatch.setattr(rt, "change", lambda *a: change)
    monkeypatch.setattr(rt, "diff_text", lambda *a: "")
    monkeypatch.setattr(rt, "derive_tests", lambda *a, **kw: (paths or [path], 0))
    monkeypatch.setattr(rt, "run", lambda *a, **kw: first)
    monkeypatch.setattr(rt, "run_before", lambda *a, **kw: {path: clean("pass")})
    monkeypatch.setattr(agent_change, "_mutations", lambda *a: (
        {"check": "mutations", "result": "not run", "detail": "", "label": "qualified-draft"}, []))
    monkeypatch.setattr(coding_agent_gate, "verify_answer", lambda *a, **kw: SimpleNamespace(
        verdict="accept", findings=[], completion_state="qualified-draft"))
    return agent_change.run({"repo": "recorded", "task": "retain add", "answer": "changed implementation"})


def test_patch_check_keeps_ceiling_and_unread_notes_separate(monkeypatch):
    from g6.code.swe_diagnostics import block

    selected = rt.TestSelection({"tests/test_a.py": [{"rule": "names"}],
                                 "tests/test_b.py": [{"rule": "names"}]}, 1)
    selected.not_read = {"huge.py": "exceeds 1000000 bytes"}
    change = rt.Change(Path.cwd(), "HEAD", "a" * 40, "a" * 40, ("core.py",), {}, {}, (), ())
    monkeypatch.setattr(rt, "checked_repo", lambda *a: Path.cwd())
    monkeypatch.setattr(rt, "change", lambda *a, **kw: change)
    monkeypatch.setattr(rt, "derive_tests", lambda *a, **kw: (selected, 1))
    monkeypatch.setattr(block._roots, "existing", lambda *a, **kw: Path.cwd())
    data = block.SweDiagnosticsInput(op="patch_check", repo=str(Path.cwd()), base="HEAD")
    got = block.patch_check(data, ())
    assert got["tests_not_reached"] == ["tests/test_b.py"]
    assert got["more_tests"] == 1
    said = got["warning_card"]["message"]
    assert "not reached" in said and "tests/test_b.py" in said
    assert "huge.py" not in said


def test_g6check_keeps_no_load_audit_with_no_tested_change(monkeypatch, scratch):
    from validation.v7_swebench import g6check as script
    write(scratch, {"core.py": "VALUE = 1\n"})
    change = rt.Change(scratch, "HEAD", "a" * 40, "a" * 40, ("core.py",), {}, {}, ("core.py",), ())
    monkeypatch.setattr(rt, "checked_repo", lambda *a: scratch)
    monkeypatch.setattr(rt, "change", lambda *a: change)
    monkeypatch.setattr(rt, "diff_text", lambda *a: "")
    monkeypatch.setattr(rt, "derive_tests", lambda *a: (["tests/test_name.py"], 0))
    got = script.check(scratch, run_tests=lambda *a, **kw: loading_report({}))
    assert got["replies"]["selection_audit"] == ["1 selected files did not load the changed code: tests/test_name.py"]
    assert got["replies"]["tested_change"] == []


def test_selection_note_states_both_pytest_default_names():
    note = rt.selection_notes([])[0]
    assert "test_*.py" in note and "*_test.py" in note
    assert "dynamic imports, plugins and importlib" in note


def test_patch_check_does_not_ask_its_confined_reader_for_a_large_candidate(monkeypatch, scratch):
    from g6.code.swe_diagnostics import block
    from g6.code._types import CodeRefused

    change = fixture_change(scratch, monkeypatch, {"core.py": "", "unrelated.py": "#" * 1_000_001},
                             changed=("core.py",))
    change = replace_sources(change)
    monkeypatch.setattr(block._roots, "existing", lambda *a, **kw: scratch)
    monkeypatch.setattr(rt, "checked_repo", lambda *a: scratch)
    monkeypatch.setattr(rt, "change", lambda *a, **kw: change)
    read = []

    def confined_reader(path, cap, **kw):
        read.append(path.name)
        if path.stat().st_size > cap:
            raise CodeRefused("G6_E_CODE_PATH_INVALID", "file exceeds the reader cap")
        return path.read_text(encoding="utf-8")

    monkeypatch.setattr(block._roots, "read_text", confined_reader)
    got = block.patch_check(block.SweDiagnosticsInput(op="patch_check", repo=str(scratch)), ())
    assert read == ["core.py"]
    assert any("unrelated.py" in note and "1000000 bytes" in note for note in got["selection_notes"])


def replace_sources(change):
    # The synthetic change only exercises selection, not the separate changed-file syntax check.
    from dataclasses import replace

    return replace(change, sources=())


def test_bundle_does_not_call_a_partial_run_a_whole_pass(monkeypatch):
    from tests.efu4.test_nothing_established_inventory import clean, COUNTED

    paths = ["test_calc.py", "test_other.py"]
    monkeypatch.setattr(rt, "run_selection", lambda *a, **kw: iter([
        (paths[0], absent(clean("pass", **COUNTED))), (paths[1], rt._not_run_report("time budget"))]))
    out = bundle_out(monkeypatch, absent(clean("pass", **COUNTED)), paths)
    row = next(row for row in out.rows if row["check"] == "Your tests on the change")
    assert row["result"] == "not run"
