# SPDX-License-Identifier: Apache-2.0
"""Keep the Claude Code plugin's guide and LangExtract bundle equal to G6's own.

``plugins/g6/skills/using-g6/`` ships ``SKILL.md`` and ``references/`` byte for byte as ``src/g6/skills/using-g6/`` has
them (the plugin needs only the skill and its references, not ``routing.json``). ``--check`` lists each difference and
exits 1 if there is one. ``tests/skills/test_plugin_skill.py`` runs the check.
The complete LangExtract bundle, including its licence and provenance, also ships under ``plugins/g6/vendor/``.
``--write`` makes the copy equal by plain replacement; it is the repository's own tool,
not a person's installer, and keeps no record.

usage: python tools/sync_plugin_skill.py --check | --write
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

from g6.skills.install import MISSING, source_files, with_records

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "src" / "g6" / "skills" / "using-g6"
SHIPPED = ROOT / "plugins" / "g6" / "skills" / "using-g6"
BUNDLE_SOURCE = ROOT / "src/g6/skills/vendor/langextract"
BUNDLE_SHIPPED = ROOT / "plugins/g6/vendor/langextract"


def _files(folder: Path, *, source: bool, whole: bool = False) -> dict[str, Path]:
    if source:
        if not folder.exists():
            return {}
        files = source_files(folder)
        return {name: path for name, path in files.items()
                if whole or name == "SKILL.md" or name.startswith("references/")}
    found = list(folder.rglob("*"))
    return {p.relative_to(folder).as_posix(): p for p in found if p.is_file() and "__pycache__" not in p.parts}


def problems(source: Path = SOURCE, shipped: Path = SHIPPED, *, whole: bool = False) -> list[str]:
    """Each way the shipped copy differs from the source, sorted; ``[]`` when they are equal."""
    want = _files(source, source=True, whole=whole)
    if whole and not want:
        return [f"{MISSING}: source bundle is missing or empty"]
    if whole:
        try:
            want = with_records(want, source)
        except OSError as exc:
            return [str(exc)]
    have = _files(shipped, source=False) if shipped.is_dir() else {}
    out = [f"{name} is missing" for name in want if name not in have]
    out += [f"{name} differs" for name in want if name in have and have[name].read_bytes() != want[name].read_bytes()]
    out += [f"{name} is not in the source" for name in have if name not in want]
    return sorted(out)


def write(source: Path = SOURCE, shipped: Path = SHIPPED, *, whole: bool = False) -> None:
    """Read and validate the complete source before replacing the repository copy."""
    files = _files(source, source=True, whole=whole)
    if whole and not files:
        raise FileNotFoundError(f"{MISSING}: source bundle is missing or empty")
    if whole:
        files = with_records(files, source)
    if not files:
        raise OSError("G6_SKILL_SOURCE_INVALID: empty payload")
    payload = {name: path.read_bytes() for name, path in files.items()}
    if shipped.exists():
        shutil.rmtree(shipped)
    for name, data in payload.items():
        path = shipped / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    failed = False
    if args == ["--write"]:
        for source, shipped, whole in ((SOURCE, SHIPPED, False), (BUNDLE_SOURCE, BUNDLE_SHIPPED, True)):
            try:
                write(source, shipped, whole=whole)
            except OSError as exc:
                print(f"G6_SKILL_INSTALL_FAILED: {exc}", file=sys.stderr)
                failed = True
    elif args != ["--check"]:
        print(__doc__.strip().splitlines()[-1], file=sys.stderr)
        return 2
    for source, shipped, whole in ((SOURCE, SHIPPED, False), (BUNDLE_SOURCE, BUNDLE_SHIPPED, True)):
        try:
            lines = problems(source, shipped, whole=whole)
        except OSError as exc:
            lines = [str(exc)]
        if lines:
            failed = True
        for line in lines:
            label = shipped.relative_to(ROOT).as_posix() if shipped.is_relative_to(ROOT) else str(shipped)
            print(f"{label}: {line}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
