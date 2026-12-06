"""Check that a LAHEMS2 release can be published and print its release notes.

Usage: python scripts/release_notes.py [--branch next] [--github-output FILE]

Reads the version from the manifest, refuses a tag that already exists, refuses a
pre-release outside `next` or a stable release outside `main`, and prints the
CHANGELOG.md section for that version. Standard library only.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "custom_components" / "lahems2" / "manifest.json"
CHANGELOG = ROOT / "CHANGELOG.md"
VERSION = re.compile(r"^\d+\.\d+\.\d+(?:-(?:alpha|beta|rc)\.\d+)?$")
BRANCH_FOR = {True: "next", False: "main"}


def manifest_version(path: Path = MANIFEST) -> str:
    return json.loads(path.read_text(encoding="utf-8"))["version"]


def is_prerelease(version: str) -> bool:
    if not VERSION.match(version):
        raise ValueError(f"version {version!r} is not X.Y.Z or X.Y.Z-beta.N")
    return "-" in version


def changelog_section(version: str, text: str) -> str:
    """Return the body under '## [version]' up to the next '## ' heading."""
    match = re.search(rf"^## \[{re.escape(version)}\][^\n]*\n(.*?)(?=^## |\Z)", text, re.S | re.M)
    if not match or not match.group(1).strip():
        raise ValueError(f"CHANGELOG.md has no non-empty section '## [{version}]'")
    return match.group(1).strip() + "\n"


def tag_exists(tag: str) -> bool:
    result = subprocess.run(
        ["git", "tag", "--list", tag], cwd=ROOT, capture_output=True, text=True, check=True
    )
    return bool(result.stdout.strip())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--branch", help="branch the release is made from")
    parser.add_argument("--github-output", help="file to append tag= and prerelease= to")
    args = parser.parse_args(argv)
    try:
        version = manifest_version()
        prerelease = is_prerelease(version)
        tag = f"v{version}"
        if args.branch and args.branch != BRANCH_FOR[prerelease]:
            kind = "Pre-releases" if prerelease else "Stable releases"
            raise ValueError(f"{kind} come from '{BRANCH_FOR[prerelease]}', not '{args.branch}'")
        if tag_exists(tag):
            raise ValueError(f"tag {tag} already exists: bump the manifest version first")
        notes = changelog_section(version, CHANGELOG.read_text(encoding="utf-8"))
    except ValueError as err:
        print(f"release check failed: {err}", file=sys.stderr)
        return 1
    if args.github_output:
        with open(args.github_output, "a", encoding="utf-8") as out:
            out.write(f"tag={tag}\nprerelease={'true' if prerelease else 'false'}\n")
    sys.stdout.write(notes)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
