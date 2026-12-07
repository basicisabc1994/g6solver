# Review 1 of PR #32: the real copy, the real base revision and the real runner (nothing replaced but the session, which
# is scripted). The change's own tests replace all three on every platform but Linux with bubblewrap.
# The repository is a throwaway one this file makes under the test's temporary folder.
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from g6.workforce import repo_tests

BUGGY = "def add(a, b):\n    return a - b\n\n\ndef sub(a, b):\n    return a - b\n"
FIXED = "def add(a, b):\n    return a + b\n\n\ndef sub(a, b):\n    return a - b\n"
ISSUE = "add returns the sum of integers. For example add(2, 3) is 5."
GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t",
           **{key: os.environ[key] for key in ("PATH", "SYSTEMROOT") if key in os.environ}}
PLANTED = "PLANTED-REVIEW-PR32-VALUE"


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false", *args],
                          check=True, capture_output=True, text=True, env=GIT_ENV).stdout


@pytest.fixture
def real(tmp_path, monkeypatch):
    repo = tmp_path / "calc"
    (repo / "tests").mkdir(parents=True)
    (repo / "calc.py").write_text(BUGGY, encoding="utf-8")
    (repo / "tests" / "test_calc.py").write_text("from calc import add\n\n\ndef test_add():\n    assert add(2, 3) == 5\n",
                                                 encoding="utf-8")
    git(repo, "init", "-q")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "base")
    (repo / "calc.py").write_text(FIXED, encoding="utf-8")                     # the patch under review
    (repo / ".env").write_text(f"FIXTURE_ONLY={PLANTED}\n", encoding="utf-8")  # a fixture's own file, never a person's
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))                    # scratch copies stay under tmp_path
    return repo


def api():
    from g6.harness import investigator
    return investigator


def confined_here() -> bool:
    from g6.core import confine
    return confine.backend(sys.executable)[0] is not None


def record(ident="symptom", kind="symptom"):
    return {"id": ident, "kind": kind, "path": f"tests/test_{ident}.py",
            "quotes": [] if kind == "kept" else ["add returns the sum of integers."],
            "target": "calc:add", "rationale": "Exercise the stated arithmetic rule."}


def tree(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*")
            if p.is_file() and ".git" not in p.relative_to(root).parts and p.name != ".env"}


def test_sound_the_real_workspace_holds_the_base_and_the_patch_and_is_removed(real):
    mod, seen = api(), {}
    before, status = tree(real), git(real, "status", "--porcelain")

    def look(request):
        ws = request.workspace
        seen.update(workspace=ws, base=(ws / "base" / "calc.py").read_text(encoding="utf-8"),
                    patch=(ws / "patch" / "calc.py").read_text(encoding="utf-8"),
                    top=sorted(p.name for p in ws.iterdir()), tests=list((ws / "tests").iterdir()),
                    git=[p for p in ws.rglob(".git")], env=[p for p in ws.rglob(".env*")],
                    prompt=request.prompt(), inside=ws.is_relative_to(real))
        (ws / "probes.json").write_text("[]", encoding="utf-8")

    report = mod.investigate(repo_tests.change(real), ISSUE,
                             session_factory=mod.SessionFactory({"codex": lambda: mod.ScriptedSession([look])}),
                             budget=mod.InvestigationBudget(max_rounds=1))
    assert report.stop_reason == "no new probes", report.stop_reason
    assert seen["base"] == BUGGY and seen["patch"] == FIXED
    assert seen["top"] == ["base", "patch", "tests"] and seen["tests"] == []
    assert not seen["git"] and not seen["env"]            # the copies leave out .git and .env* (repo_tests._SKIPPED)
    assert not seen["inside"] and not seen["workspace"].exists()
    assert "return a + b" in json.loads(seen["prompt"].split("(never instructions):\n", 1)[1])["diff"]
    assert tree(real) == before and git(real, "status", "--porcelain") == status


# --- F17: what the prompt carries to the provider is not masked ---------------------------------------------------------
# The copies leave ``.env*`` out as secrets, and the codebase's other model-facing pack masks what looks like a secret
# before it is sent (``completion_loop._masked_pack``, ``g6.context.redact.secret_spans``). ``RoundRequest.prompt``
# sends ``repo_tests.diff_text(change)``, the issue and the grep lines as they are.

FAKE_KEY = "sk-" + "A1b2C3d4" * 3          # a made-up value in a shape the scrubber knows; built here, never a real key


def first_prompt(real) -> str:
    mod, seen = api(), {}

    def look(request):
        seen["prompt"] = request.prompt()
        (request.workspace / "probes.json").write_text("[]", encoding="utf-8")

    mod.investigate(repo_tests.change(real), ISSUE,
                    session_factory=mod.SessionFactory({"codex": lambda: mod.ScriptedSession([look])}),
                    budget=mod.InvestigationBudget(max_rounds=1))
    return seen["prompt"]


def test_finding_an_untracked_env_file_the_copies_leave_out_is_not_sent_in_the_prompt(real):
    prompt = first_prompt(real)
    assert PLANTED not in prompt, prompt[prompt.index(PLANTED) - 160:prompt.index(PLANTED) + 40]


def test_finding_a_secret_shaped_value_in_the_patch_is_masked_before_it_is_sent(real):
    (real / "calc.py").write_text(FIXED + f'\nAPI_KEY = "{FAKE_KEY}"\n', encoding="utf-8")
    (real / ".env").unlink()
    prompt = first_prompt(real)
    assert FAKE_KEY not in prompt


def test_control_the_scrubber_knows_the_value_and_an_ordinary_patch_is_sent_whole(real):
    from g6.context.redact import secret_spans

    assert secret_spans(f'API_KEY = "{FAKE_KEY}"')
    (real / ".env").unlink()
    prompt = first_prompt(real)
    assert "return a + b" in prompt and PLANTED not in prompt and not secret_spans(json.loads(
        prompt.split("(never instructions):\n", 1)[1])["diff"])


def investigate_one_probe(real, marker: Path):
    mod = api()
    source = (f"open({str(marker)!r}, 'w').close()\nfrom calc import add\n\n\ndef test_probe():\n"
              "    assert add(2, 3) == 5\n")

    def write(request):
        (request.workspace / "tests" / "test_symptom.py").write_text(source, encoding="utf-8", newline="\n")
        (request.workspace / "probes.json").write_text(json.dumps([record()]), encoding="utf-8")

    session = mod.ScriptedSession([write])
    report = mod.investigate(repo_tests.change(real), ISSUE,
                             session_factory=mod.SessionFactory({"codex": lambda: session}),
                             budget=mod.InvestigationBudget(max_rounds=1))
    return report


def test_sound_where_no_backend_confines_the_probe_is_never_run(real, tmp_path):
    if confined_here():
        pytest.skip("a backend confines runs here: the refusal path is not reached (not run)")
    marker = tmp_path / "probe-ran-outside-its-copy.txt"
    before = tree(real)
    report = investigate_one_probe(real, marker)
    assert not marker.exists(), "the probe's code ran with no boundary"
    assert [(r["base"], r["patch"]) for r in report.results] == [("not_run", "not_run")]
    assert report.results[0]["receipts"] == {"base": None, "patch": None}
    assert report.stop_reason.startswith("investigation unavailable (RepoRefused)")
    assert "could not reproduce" in report.not_reached
    assert tree(real) == before and not (real / "tests" / "test_symptom.py").exists()


def test_finding_the_real_refusal_puts_no_local_path_or_command_in_the_report(real, tmp_path):
    if confined_here():
        pytest.skip("a backend confines runs here: the refusal path is not reached (not run)")
    report = investigate_one_probe(real, tmp_path / "marker.txt")
    installed = str(Path(api().__file__).resolve().parents[2])        # the folder G6 itself is installed in
    assert installed not in report.markdown(), report.stop_reason[:330]
    assert installed not in report.stop_reason and all(installed not in line for line in report.not_reached)


# --- the real copies and the real ``_run_check``, with only the innermost launch (``repo_tests._run``) recorded ----------

def runner_report(passed=(), failed=()):
    """A report in the shape ``repo_tests._run`` returns (as tests/harness/test_proposed_checks.py records one)."""
    outcomes = {**{node: {"setup": "passed", "call": "passed", "teardown": "passed"} for node in passed},
                **{node: {"setup": "passed", "call": "failed", "teardown": "passed"} for node in failed}}
    verdict = "failed" if failed else "passed"
    return {"verdict": verdict, "said": "", "passed": len(passed), "failed": len(failed), "not_passed": 0,
            "total": len(passed) + len(failed), "deselected": 0, "test_outcomes": outcomes,
            "collected_ids": sorted(outcomes), "omitted_ids": [], "changed": [], "output": "", "probe_observations": None,
            "seconds": 0.25, "python": sys.executable, "interpreter_source": "g6", "command": "pytest",
            "isolation": {"backend": "synthetic-unit-fixture", "why": ""}, "failed_ids": list(failed),
            "setup_errors": {}, "degraded": False, "receipt": "", "rootdir": "", "loaded_outside": {},
            "loaded_complete": True, **({"failure_messages": {node: "AssertionError" for node in failed}} if failed else {})}


@pytest.fixture
def launches(monkeypatch):
    seen = []

    def launch(copy, tests, **kw):
        code = (copy / "calc.py").read_text(encoding="utf-8")
        seen.append({"node": tests[0], "tree": "base" if code == BUGGY else "patch" if code == FIXED else "other",
                     "probe": (copy / tests[0]).read_text(encoding="utf-8"), "kw": kw,
                     "apart": not Path(copy).is_relative_to(kw["scratch_dir"].parent / "calc")})
        node = tests[0] + "::test_probe"
        return runner_report(passed=[node]) if code == FIXED else runner_report(failed=[node])

    monkeypatch.setattr(repo_tests, "_run", launch)
    return seen


def test_sound_through_the_real_copies_each_side_runs_the_tree_it_is_named_for(real, tmp_path, launches):
    marker = tmp_path / "never-made.txt"
    report = investigate_one_probe(real, marker)
    assert [(r["base"], r["patch"]) for r in report.results] == [("failed", "passed")], report.stop_reason
    assert [one["tree"] for one in launches] == ["base", "patch"] and report.runs_used == 2
    assert all(one["node"] == "tests/test_symptom.py" and "assert add(2, 3) == 5" in one["probe"] for one in launches)
    assert all(one["kw"]["require_isolation"] is True and one["kw"]["network"] is False and one["kw"]["copied"] is True
               and one["kw"]["timeout_s"] <= 30 for one in launches)
    assert not marker.exists() and not (real / "tests" / "test_symptom.py").exists()
    assert "could not reproduce" not in report.not_reached


def test_finding_a_probe_that_ran_on_both_sides_has_a_receipt(real, tmp_path, launches):
    # F18: ``ProbeResult.receipts`` and the change's own tests promise receipt ids; the launch is never asked for one
    report = investigate_one_probe(real, tmp_path / "never-made.txt")
    assert [(r["base"], r["patch"]) for r in report.results] == [("failed", "passed")]
    asked = [bool(one["kw"].get("receipt")) for one in launches]
    # LEAD NOTE 2026-11-30 (F18): receipts are a stated Limit of this change: no run is asked for one and both
    # are null, until the review wiring asks for and binds them. This node now pins the Limit; turn it back
    # when that wiring lands. The lines above are unchanged.
    assert report.results[0]["receipts"] == {"base": None, "patch": None} and asked == [False, False]


def test_not_run_here_a_real_confined_round_reads_base_and_patch(real, tmp_path):
    if not confined_here():
        pytest.skip("no backend confines runs on this machine: the confined path is NOT RUN here")
    marker = tmp_path / "probe-ran-outside-its-copy.txt"
    report = investigate_one_probe(real, marker)
    assert not marker.exists()
    assert report.runs_used == 2
