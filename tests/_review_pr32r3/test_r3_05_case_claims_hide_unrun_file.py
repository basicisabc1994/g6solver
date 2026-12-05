# Review 3 of PR #32, finding R3-05: the R2-06 repair claims disk names by casefold on every file system.
# investigator.py 559 and 583-585: a record's path is claimed as ``probe.path.casefold()`` and a new file counts as
# claimed when ``rel.casefold()`` is a claim. On a case-sensitive file system (Linux; macOS volumes set so) a model can
# write two files that differ only by case; the manifest names one; the other is never run and, being "claimed" by the
# first's casefold, gets no "unmanifested probe file; never run" refusal: nothing in the report says it exists.
# The after-inventory below is the one ``_inventory`` (os.walk) gives on such a file system; this Windows file system
# cannot hold both files, so only the manifest's own file is written. ``_admit`` reads only files the manifest names.
from __future__ import annotations

import hashlib
import json


def admit(kit, tmp_path, names_on_disk):
    from g6.harness import investigator as inv

    workspace = tmp_path / "ws"
    (workspace / "tests").mkdir(parents=True)
    record = kit.probe("alpha")       # path tests/test_alpha.py
    (workspace / record["path"]).write_text("def test_probe():\n    assert True\n", encoding="utf-8")
    (workspace / "probes.json").write_text(json.dumps([record]), encoding="utf-8")
    digest = hashlib.sha256(b"x").hexdigest()
    after = {"probes.json": digest, "tests/": "directory", **{name: digest for name in names_on_disk}}
    report = inv.InvestigationReport()
    accepted, edited = inv._admit(workspace, {"tests/": "directory"}, after, report, 1, set(), set())
    return accepted, edited, report.refused


# LEAD NOTE 2026-12-01 (ruling R3-05, stated limit): the samefile rule stays. On a case-insensitive file system (Windows
# by default, as on this machine) tests/test_ALPHA.py names the one file tests/test_alpha.py, so the investigator treats
# them as one file and reports nothing; only in a case-sensitive folder, where the second name is not that file, is it
# reported as never run. This node, renamed from test_finding_a_second_file_differing_only_by_case_is_reported_never_run,
# asserts what the code does on the folder it runs in, and the Limit sentence verbatim after whitespace normalisation.
def test_limit_a_second_name_differing_only_by_case_is_one_file_where_the_filesystem_says_so(kit, tmp_path):
    import os

    from g6.harness import investigator as inv

    accepted, edited, refused = admit(kit, tmp_path, ["tests/test_alpha.py", "tests/test_ALPHA.py"])
    assert [probe.id for probe, _ in accepted] == ["alpha"] and not edited
    tests = tmp_path / "ws" / "tests"
    one_file = (tests / "test_ALPHA.py").exists() and os.path.samefile(tests / "test_ALPHA.py", tests / "test_alpha.py")
    never_run = {"round": 1, "id": "", "path": "tests/test_ALPHA.py", "reason": "unmanifested probe file; never run"}
    assert refused == ([] if one_file else [never_run]), (one_file, refused)
    limit = ("Limit: names that differ only by case are treated as one file when the filesystem says they are the same "
             "file (as on Windows by default); only on a case-sensitive folder is a second such name reported as never "
             "run.")
    assert " ".join(limit.split()) in " ".join((inv.__doc__ or "").split())


def test_control_an_unrelated_unmanifested_file_is_reported_never_run(kit, tmp_path):
    accepted, _, refused = admit(kit, tmp_path, ["tests/test_alpha.py", "tests/test_beta.py"])
    assert [probe.id for probe, _ in accepted] == ["alpha"]
    assert [row["path"] for row in refused] == ["tests/test_beta.py"]


def test_control_one_file_named_as_the_manifest_names_it_has_no_refusal(kit, tmp_path):
    accepted, _, refused = admit(kit, tmp_path, ["tests/test_alpha.py"])
    assert [probe.id for probe, _ in accepted] == ["alpha"] and refused == []
