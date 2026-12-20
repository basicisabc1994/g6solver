# SPDX-License-Identifier: Apache-2.0
"""Preflight frozen review folders whose own pytest.ini hides the ordinary gates.

Exit 3 means gated, with the reason printed; exit 0 leaves the evidence runnable.
Only tracked inputs are inspected. No acceptance test is imported or modified.
"""
from __future__ import annotations

import ast
import os
import subprocess
import sys
from pathlib import Path

RUNNER_VARIABLES = ("REVIEW_SNAPSHOT", "REVIEW_SCRATCH")


def _local_helper(name: str, modules: set[str]) -> bool:
    return (name in modules or name.startswith("support_")
            or name in {"r_common", "worked_examples", "fu3_support", "fu2r2_support"})


def reason(root: Path, folder: str, paths: list[str] | None = None) -> str:
    if paths is None:
        paths = subprocess.check_output(["git", "ls-files", "--", folder], cwd=root, text=True).splitlines()
    modules = {Path(name).stem for name in paths if name.endswith(".py")}
    local, required = set(), set()
    for name in paths:
        filename = Path(name).name
        if not name.endswith(".py") or not (filename.startswith("test_") or filename == "conftest.py"):
            continue
        source = (root / name).read_text(encoding="utf-8-sig")
        tree = ast.parse(source)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import) and node in tree.body:
                local.update(alias.name.split(".")[0] for alias in node.names
                             if _local_helper(alias.name.split(".")[0], modules))
            elif isinstance(node, ast.ImportFrom) and node in tree.body and not node.level and node.module:
                if _local_helper(node.module.split(".")[0], modules):
                    local.add(node.module.split(".")[0])
            elif (folder.startswith("tests/_review_w3b") and isinstance(node, ast.Constant)
                  and node.value in RUNNER_VARIABLES):
                required.add(node.value)
    missing = sorted(name for name in required if not os.environ.get(name))
    if missing:
        return "review runner environment unavailable: " + ", ".join(missing)
    if local:
        return "frozen review uses folder-local bare imports under importlib: " + ", ".join(sorted(local))
    return ""


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    folder = sys.argv[1]
    if not folder.startswith("tests/_review_") or Path(folder).as_posix() != folder or ".." in Path(folder).parts:
        raise ValueError("expected a tests/_review_* folder")
    why = reason(root, folder)
    if why:
        print(f"GATED {folder}: {why}")
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
