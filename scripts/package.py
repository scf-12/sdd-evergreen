#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Build the release archives for the extension and the preset.

Usage: python3 scripts/package.py [--out dist]

Each archive has its manifest (extension.yml or preset.yml) at the root, which is
the layout `specify extension add --from` and `specify preset add --from` expect.
"""

from __future__ import annotations

import argparse
import fnmatch
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ALWAYS_EXCLUDED = {"__pycache__", ".pytest_cache", ".DS_Store", ".specify-dev"}


def read_version(manifest: Path) -> str:
    match = re.search(r'^\s*version:\s*"?([^"\s]+)"?\s*$', manifest.read_text(encoding="utf-8"), re.MULTILINE)
    if not match:
        sys.exit(f"package: no version in {manifest}")
    return match.group(1)


def ignored(relative: str, patterns: list[str]) -> bool:
    parts = relative.split("/")
    if any(part in ALWAYS_EXCLUDED for part in parts) or relative.endswith(".pyc"):
        return True
    for pattern in patterns:
        pattern = pattern.rstrip("/")
        if fnmatch.fnmatch(relative, pattern) or any(fnmatch.fnmatch(part, pattern) for part in parts):
            return True
    return False


def build(source: Path, name: str, out: Path) -> Path:
    ignore_file = source / ".extensionignore"
    patterns = []
    if ignore_file.is_file():
        patterns = [
            line.strip()
            for line in ignore_file.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.startswith("#")
        ]
    manifest = source / ("extension.yml" if (source / "extension.yml").exists() else "preset.yml")
    version = read_version(manifest)
    out.mkdir(parents=True, exist_ok=True)
    target = out / f"{name}-{version}.zip"
    license_file = ROOT / "LICENSE"
    notice_file = ROOT / "NOTICE"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(source.rglob("*")):
            relative = path.relative_to(source).as_posix()
            if path.is_dir() or relative == ".extensionignore" or ignored(relative, patterns):
                continue
            info = zipfile.ZipInfo.from_file(path, relative)
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, path.read_bytes())
        for extra in (license_file, notice_file):
            if extra.is_file():
                archive.write(extra, extra.name)
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", default="dist")
    args = parser.parse_args()
    out = Path(args.out)
    out = (out if out.is_absolute() else ROOT / out).resolve()
    ext_version = read_version(ROOT / "extension" / "extension.yml")
    preset_version = read_version(ROOT / "preset" / "preset.yml")
    if ext_version != preset_version:
        sys.exit(f"package: extension {ext_version} and preset {preset_version} versions differ")
    for path in (
        build(ROOT / "extension", "sdd-evergreen-extension", out),
        build(ROOT / "preset", "sdd-evergreen-preset", out),
    ):
        print(path.relative_to(ROOT) if path.is_relative_to(ROOT) else path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
