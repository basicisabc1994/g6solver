# SPDX-License-Identifier: Apache-2.0
"""Complete collection bootstrap transported by file, including on Windows."""
import json
import os
import subprocess
import sys
from unittest.mock import patch

from g6.workforce import repo_tests


def oracle(root, selection="test_api.py", collect_only=True, extra=(), python=None, prefix=""):
    own = root.parent / (root.name + "-reports")
    own.mkdir(exist_ok=True)
    counted, variables = own / "counted.json", own / "env.json"
    variables.write_text("{}", encoding="utf-8")
    bootstrap = own / "collection_boot.py"
    bootstrap.write_text(prefix + repo_tests._COLLECTION_BOOT, encoding="utf-8")
    args = [selection, "-q", "--confcutdir", str(root), "--rootdir", str(root),
            "--basetemp", str(own / "oracle-temp"), "--junitxml=" + str(own / "report.xml"),
            "--log-file=" + str(own / "pytest.log")]
    if collect_only:
        args.append("--collect-only")
    args.extend(extra)
    env = dict(os.environ, PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", PYTHONDONTWRITEBYTECODE="1")
    command = [python or sys.executable, "-I", "-B", "-X", "utf8", str(bootstrap), json.dumps([str(root)]),
               "0", "", "", str(counted), str(variables), str(own / "loaded.json"),
               str(repo_tests.LOADED_LIMIT), str(root), *args]
    ran = subprocess.run(command, cwd=root, env=env, capture_output=True, text=True, timeout=60)
    return ran, repo_tests._read_collection(own / "counted.json.collection.json", ran.returncode, root)


def scenario(spec):
    from tests._review_cmfu3 import helpers

    # Use the frozen scenario's assertions and repository setup unchanged. Only
    # this invocation's transport changes; reviewer files remain untouched.
    with patch.object(helpers, "oracle", oracle):
        return helpers.scenario(spec)
