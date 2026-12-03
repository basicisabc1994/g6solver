# SPDX-License-Identifier: Apache-2.0
"""Rebuild the recordless skill-tree list from repository tags and clone history.

usage: python tools/release_skill_trees.py --check | --write
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path, PurePosixPath

from g6.skills.install import tree_digest

ROOT = Path(__file__).resolve().parents[1]
RELEASE_HEAD = "1744ed4004ad27ca4504ddec82aaca961f5230a3"
OUTPUT = ROOT / "src/g6/skills/release_trees.json"


def _git(*args: str, stdin: bytes | None = None) -> bytes:
    # Read-only git, without global config, prompting, hooks or external drivers.
    keep = {"SYSTEMROOT", "WINDIR", "PATH", "TEMP", "TMP"}
    env = {key: value for key, value in os.environ.items() if key in keep}
    env.update({"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
                "GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0", "LC_ALL": "C"})
    done = subprocess.run(["git", "-C", str(ROOT), *args], input=stdin, capture_output=True, env=env, timeout=30)
    if done.returncode:
        raise ValueError("release skill history unavailable: git could not read " + " ".join(args))
    return done.stdout


def _blob_digests(ids: list[str]) -> dict[str, str]:
    result = {}
    # Bound each batch's input to 128 object ids; no unbounded git input stream.
    for start in range(0, len(ids), 128):
        batch = ids[start:start + 128]
        data = _git("cat-file", "--batch", stdin="".join(oid + "\n" for oid in batch).encode("ascii"))
        offset = 0
        for oid in batch:
            end = data.index(b"\n", offset)
            header = data[offset:end].split()
            if len(header) != 3 or header[0].decode("ascii") != oid or header[1] != b"blob":
                raise ValueError("release skill history unavailable: cannot read blob " + oid)
            size = int(header[2])
            offset = end + 1
            payload = data[offset:offset + size]
            if len(payload) != size or data[offset + size:offset + size + 1] != b"\n":
                raise ValueError("release skill history unavailable: truncated blob " + oid)
            result[oid] = hashlib.sha256(payload).hexdigest()
            offset += size + 1
        if offset != len(data):
            raise ValueError("release skill history unavailable: extra blob output")
    return result


def _folders(entries: dict[str, str]) -> dict[str, str]:
    folders = {}
    guide = "src/g6/skills/using-g6"
    if guide + "/SKILL.md" in entries:
        folders[guide] = "g6/using-g6"
    for name in entries:
        match = re.fullmatch(r"src/g6/skills/vendor/([^/]+)/([^/]+)/SKILL\.md", name)
        if match:
            folders[name.removesuffix("/SKILL.md")] = f"vendor/{match[1]}/{match[2]}"
        match = re.fullmatch(r"src/g6/(?:[^/]+/)?([^/]+)/skill/SKILL\.md", name)
        if match:
            folders[name.removesuffix("/SKILL.md")] = "g6/g6-" + match[1].replace("_", "-")
    return folders


def generate() -> dict:
    tags = sorted(tag for tag in _git("tag").decode("utf-8").splitlines()
                  if re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", tag))
    commits = _git("log", "--first-parent", "--format=%H", RELEASE_HEAD).decode("ascii").splitlines()
    sources = [(tag, tag) for tag in tags] + [(commit, commit[:12]) for commit in commits]
    snapshots = []
    wanted = set()
    for ref, label in sources:
        entries = {}
        for line in _git("ls-tree", "-r", "-z", ref, "--", "src/g6").split(b"\0"):
            if not line:
                continue
            metadata, path = line.split(b"\t", 1)
            mode, kind, oid = metadata.split()
            name = path.decode("utf-8")
            entries[name] = (mode, kind, oid.decode("ascii"))
        if "src/g6/skills/install.py" in entries:
            continue
        selected = {}
        for folder, identity in _folders(entries).items():
            files = {}
            prefix = folder + "/"
            for name, (mode, kind, oid) in entries.items():
                if not name.startswith(prefix):
                    continue
                relative = name[len(prefix):]
                if "__pycache__" in PurePosixPath(relative).parts:
                    continue
                if mode != b"100644" or kind != b"blob":
                    raise ValueError(f"release skill history unavailable: non-regular source {label}:{name}")
                files[relative] = oid
                wanted.add(oid)
            selected[identity] = files
        snapshots.append((label, selected))
    hashes = _blob_digests(sorted(wanted))
    trees = {}
    for label, selected in snapshots:
        for identity, files in selected.items():
            tree = {name: hashes[oid] for name, oid in files.items()}
            for name in files:
                for folder in PurePosixPath(name).parents:
                    if folder != PurePosixPath("."):
                        tree[folder.as_posix()] = None
            trees.setdefault(identity, {}).setdefault(tree_digest(tree), []).append(label)
    return {"version": 1, "sources": sorted(label for label, _ in snapshots),
            "trees": {identity: {digest: sorted(labels) for digest, labels in versions.items()}
                      for identity, versions in trees.items()}}


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args not in (["--check"], ["--write"]):
        print(__doc__.strip().splitlines()[-1], file=sys.stderr)
        return 2
    try:
        expected = (json.dumps(generate(), indent=1, sort_keys=True) + "\n").encode("utf-8")
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    if args == ["--write"]:
        OUTPUT.write_bytes(expected)
        return 0
    actual = OUTPUT.read_bytes() if OUTPUT.exists() else b""
    if actual == expected:
        print("release_trees.json is current")
        return 0
    import difflib
    for line in difflib.unified_diff(actual.decode("utf-8", errors="replace").splitlines(),
                                     expected.decode("utf-8").splitlines(),
                                     fromfile="release_trees.json", tofile="repository history", lineterm=""):
        print(line)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
