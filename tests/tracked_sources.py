# SPDX-License-Identifier: Apache-2.0
"""Source inventories read versioned inputs, excluding generated review scratch."""
import subprocess


def python_files(root, folder="tests", pattern="*.py"):
    # restated (lead ruling, 0.5.1): source inventories exclude ignored/generated review scratch.
    names = subprocess.check_output(["git", "ls-files", "--", folder], cwd=root, text=True).splitlines()
    return sorted(root / name for name in names if (root / name).match(pattern))
