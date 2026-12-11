#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Fail when the release version differs between the files that carry it.

Usage: python3 scripts/check_versions.py [--tag vX.Y.Z]
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SOURCES = {
    "extension/extension.yml": r'^\s*version:\s*"([^"]+)"',
    "preset/preset.yml": r'^\s*version:\s*"([^"]+)"',
    "extension/scripts/python/evergreen.py": r'^__version__ = "([^"]+)"',
    "scripts/install.sh": r'^VERSION="([^"]+)"',
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--tag", help="Git tag to compare, e.g. v0.1.0")
    args = parser.parse_args()

    versions = {}
    for relative, pattern in SOURCES.items():
        match = re.search(pattern, (ROOT / relative).read_text(encoding="utf-8"), re.MULTILINE)
        versions[relative] = match.group(1) if match else None

    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for found in set(re.findall(r"releases/download/v([0-9][^/]*)/", readme)):
        versions[f"README.md ({found})"] = found
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    released = re.findall(r"^## \[(\d+\.\d+\.\d+)\]", changelog, re.MULTILINE)
    versions["CHANGELOG.md (latest release)"] = released[0] if released else None
    if args.tag:
        versions["git tag"] = args.tag.lstrip("v")

    distinct = set(versions.values())
    for name, version in versions.items():
        print(f"{version or 'missing':>10}  {name}")
    if len(distinct) != 1 or None in distinct:
        print("check_versions: versions differ", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
