"""Offline named-revision review 2 of w4c-fu6.

    python -B tests/_review_w4cfu6r3/run.py REV [--target NAME] [--mutate NAME] [pytest args]

REV is any git revision; production (src/, tests/, docs/) is loaded from a git archive of it. This review's own
files are always copied from this folder, independent of REV. --target picks ONE file per process:
  findings (default)              tests/_review_w4cfu6r3/test_findings.py
  review:<file name>             another file of this review
  restored:<relative test path> an existing test file of REV, e.g. restored:harness/test_improvement_fu6_repair2.py
--mutate NAME applies one named source mutation (see MUTATIONS) to a private copy of the snapshot, to check that a
node really bites. The caller sets TMP/TEMP, G6_HOME, CLAUDE_CONFIG_DIR, CODEX_HOME, G6_CLAUDE/G6_CODEX and
G6_DISABLE_LLM (see run_one.ps1). w4cfu6r3_RUN names a fresh per-run folder (default: _tmp below this folder).
"""
import io
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
from types import ModuleType
import uuid

# name: (file below src/g6, old text, new text). Each reverts one fu6 repair 2 change at 1291ff43.
MUTATIONS = {
    # Review 3: candidate fixes (applied to b5b3efee) to check that a finding's node can pass.
    "fold_every_scope": ("harness/workflow/lifecycle.py",
                         "sha256(os.path.normcase(ident) if scope == \"run\" else ident)",
                         "sha256(os.path.normcase(ident) if scope in (\"run\", \"task\") else ident)"),
    "holds_reraise_inventory": ("harness/workflow/lifecycle.py",
                                "        except (RecordUnreadable, ValueError, TypeError, RecursionError, MemoryError):\n"
                                "            continue  # An unknown session cannot bind an unrelated deletion.",
                                "        except _SessionInventoryUnreadable:\n            raise\n"
                                "        except (RecordUnreadable, ValueError, TypeError, RecursionError, MemoryError):\n"
                                "            continue  # An unknown session cannot bind an unrelated deletion."),
    "receipt_write_guard": ("harness/workflow/lifecycle.py",
                            "        plain(path)\n        plain(path.with_name(path.name + policy.PART))\n",
                            "        pass\n"),
    "receipt_part_guard": ("harness/workflow/lifecycle.py",
                           "        plain(path.with_name(path.name + policy.PART))\n", "        pass\n"),
    "names_check_delete": ("harness/workflow/lifecycle.py",
                           "            _check_session_names(record)\n        except RecordUnreadable as bad:",
                           "            pass\n        except RecordUnreadable as bad:"),
    "names_check_expire": ("harness/workflow/lifecycle.py",
                           "                _check_session_names(record)\n            except (OSError, RecordUnreadable):",
                           "                pass\n            except (OSError, RecordUnreadable):"),
    "session_key_exact": ("harness/workflow/lifecycle.py",
                          "found.setdefault(os.path.normcase(session), (session, path))",
                          "found.setdefault(session, (session, path))"),
    "tasks_exact": ("harness/workflow/record.py",
                    "if _HEX64.match(os.path.normcase(p.name))}.values()))", "if _HEX64.match(p.name)}.values()))"),
    "warning_dedup": ("harness/workflow/lifecycle.py",
                      "    if any(warning[\"part\"] == {\"name\": part, \"root\": \"workflow record\", \"path\": path} "
                      "for warning in warnings):\n        return\n", ""),
    "receipt_silent": ("harness/workflow/lifecycle.py",
                       "                # Unread bytes cannot establish that no receipt is due.\n"
                       "                _expiry_warning(warnings, \"receipts file\", policy.RECEIPTS)\n",
                       "                pass\n"),
    "observe_strict": ("harness/workflow/lifecycle.py",
                       "_receipt_lines(record, observe_only=True)", "_receipt_lines(record)"),
    "run_ident_disk": ("harness/workflow/lifecycle.py",
                       "                    ident = path.name[:-len(policy.RUN_SUFFIX)]\n", "                    pass\n"),
    "store_on_disk_unknown": ("harness/workflow/_store.py",
                              "        raise RecordUnreadable(\"its on-disk name cannot be read\") from None",
                              "        return path"),
}


def main():
    root = Path(__file__).resolve().parent
    repo = root.parents[1]
    commit = subprocess.check_output(["git", "-C", str(repo), "rev-parse", sys.argv[1]], text=True).strip()
    arguments = sys.argv[2:]
    mutation = ""
    if "--mutate" in arguments:
        at = arguments.index("--mutate")
        mutation = arguments[at + 1]
        del arguments[at:at + 2]
    snapshots = Path(os.environ.get("w4cfu6r3_SNAPSHOTS") or (root / "_snapshots"))
    exported = snapshots / commit[:12]
    if not (exported / "src").exists():
        exported.mkdir(parents=True, exist_ok=True)
        archive = subprocess.check_output(["git", "-C", str(repo), "archive", commit, "src", "tests", "docs",
                                           "pyproject.toml"])
        with tarfile.open(fileobj=io.BytesIO(archive)) as packed:
            packed.extractall(exported, filter="data")
    if mutation:
        file, old, new = MUTATIONS[mutation]
        mutated = snapshots / (commit[:12] + "-mut-" + mutation + "-" + uuid.uuid4().hex[:6])
        shutil.copytree(exported, mutated)
        target = mutated / "src" / "g6" / file
        text = target.read_text(encoding="utf-8")
        if text.count(old) != 1:
            raise SystemExit(f"mutation {mutation} does not apply to {commit[:12]}")
        target.write_text(text.replace(old, new), encoding="utf-8", newline="\n")
        exported = mutated
        print(f"Mutation {mutation} applied to {file}", flush=True)
    destination = exported / "tests" / root.name
    destination.mkdir(exist_ok=True)
    for source in root.glob("*.py"):
        (destination / source.name).write_bytes(source.read_bytes())
    run = Path(os.environ.get("w4cfu6r3_RUN") or (root / "_tmp" / (commit[:8] + "-" + uuid.uuid4().hex[:8])))
    work = run / "work"
    work.mkdir(parents=True, exist_ok=True)
    os.environ.update(PYTHONDONTWRITEBYTECODE="1", PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", G6_DISABLE_LLM="1")
    os.environ.setdefault("G6_CLAUDE", r"C:\nonexistent\g6-no-host.exe")
    os.environ.setdefault("G6_CODEX", r"C:\nonexistent\g6-no-host.exe")
    sys.dont_write_bytecode = True
    for prefix in ("w4cfu6r3", "W4CFU6R1", "W4CFU5R3", "W4CFU5R2", "W4CFU5R1", "W4CFU4R3", "W4CFU4R2", "W4CFU4R1",
                   "W4CFU3R3", "W4CFU3R2", "W4CFU3R1", "W4CFU2R4", "W4CFU2R3", "W4CFU2R2", "W4CFU2R1", "W4CFUR3",
                   "W4CFUR2", "W4CFUR1", "W4CR3", "W4CR2"):
        os.environ.update({prefix + "_EXPORT": str(exported), prefix + "_TEMP": str(work),
                           prefix + "_REVISION": commit, prefix + "_REPO": str(repo)})
    sys.path[:0] = [str(exported / "src"), str(exported)]
    tests = ModuleType("tests")
    tests.__path__ = [str(exported / "tests")]
    sys.modules["tests"] = tests
    os.environ["PYTHONPATH"] = os.pathsep.join(sys.path[:2])
    os.chdir(exported)
    import g6
    assert Path(g6.__file__).resolve().is_relative_to(exported / "src"), g6.__file__
    print(f"Reviewing {commit}; production: {g6.__file__}", flush=True)
    import pytest
    target = "findings"
    if "--target" in arguments:
        at = arguments.index("--target")
        target = arguments[at + 1]
        del arguments[at:at + 2]
    if target == "findings":
        path = destination / "test_findings.py"
    elif target.startswith("review:"):
        path = destination / target.split(":", 1)[1]
    elif target.startswith("restored:"):
        path = exported / "tests" / target.split(":", 1)[1]
    else:
        raise SystemExit(f"unknown target {target}")
    if os.environ.get("w4cfu6r3_K"):
        arguments += ["-k", os.environ["w4cfu6r3_K"]]
    if not any(a.startswith("--basetemp") for a in arguments):
        arguments += ["--basetemp", str(run / "bt")]
    return pytest.main(["-c", str(root / "pytest.ini"), "--confcutdir", str(exported / "tests"),
                        "-p", "tests._review_w4cfu6r3.temp_fixtures", "-v", "--tb=short", str(path), *arguments])


if __name__ == "__main__":
    raise SystemExit(main())
