"""Capture the pre-W1 reply from a committed revision, never the merged source.

Run from the worktree with its venv Python and the rc base SHA as the argument.
The historical fixture filename stays stable for the acceptance tests.
"""
from __future__ import annotations

import io
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
import uuid
import zipfile


def main() -> None:
    root = Path(__file__).resolve().parents[2]
    revision = sys.argv[1]
    sha = subprocess.check_output(["git", "rev-parse", "--verify", revision + "^{commit}"],
                                  cwd=root, text=True).strip()
    destination = root / ".build" / f"w1-legacy-{sha[:12]}-{uuid.uuid4().hex}"
    archive = subprocess.check_output(["git", "archive", "--format=zip", sha, "src"], cwd=root)
    with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
        for member in bundle.infolist():
            target = destination / member.filename
            if (not target.resolve().is_relative_to(destination.resolve())
                    or (member.external_attr >> 16) & 0o170000 == 0o120000):
                raise ValueError("revision archive contains a link or an escaping path")
        bundle.extractall(destination)

    os.chdir(root)
    for name in ("TMP", "TEMP"):
        os.environ[name] = str(root / ".build" / "tmp")
    os.environ["G6_HOME"] = str(root / ".build" / "home")
    os.environ["G6_CLAUDE"] = os.environ["G6_CODEX"] = r"C:\nonexistent\g6-no-host.exe"
    os.environ["G6_DISABLE_LLM"] = "1"
    sys.path[:0] = [str(destination / "src"), str(root)]
    from pytest import MonkeyPatch
    from g6.harness import patch_review
    from tests.harness import test_w1_preserve as lane

    with MonkeyPatch.context() as patch:
        repo, state = lane.recorded.__wrapped__(patch)
        state["selected"] = []
        patch.setenv("G6_W1_REVIEW", "off")
        patch.setattr(patch_review.time, "monotonic", lambda: 100.0)
        patch.setattr(patch_review.uuid, "uuid4", lambda: SimpleNamespace(hex="0" * 32))
        patch.setattr(patch_review.platform, "python_version", lambda: "fixture-python")
        patch.setattr(patch_review.platform, "platform", lambda: "fixture-platform")
        reply = patch_review.review_patch(repo, task="Keep existing behavior", requirements=[],
                                          search={"propose": False})
        del reply["assessment"]["scope"]["seconds"]
    fixture = root / "tests/harness/fixtures/w1_legacy_df12aed7.json"
    fixture.write_bytes(json.dumps(reply, indent=1, sort_keys=True).encode("utf-8"))
    print(f"Regenerated {fixture.relative_to(root)} from {sha}; source: {patch_review.__file__}")


if __name__ == "__main__":
    main()
