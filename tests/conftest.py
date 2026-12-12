# SPDX-License-Identifier: Apache-2.0
import importlib.util
import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
CLI_PATH = REPO_ROOT / "extension" / "scripts" / "python" / "evergreen.py"


def _load_cli():
    spec = importlib.util.spec_from_file_location("evergreen", CLI_PATH)
    module = importlib.util.module_from_spec(spec)
    sys.modules["evergreen"] = module
    spec.loader.exec_module(module)
    return module


evergreen = _load_cli()


@pytest.fixture
def eg():
    return evergreen


@pytest.fixture
def project(tmp_path, monkeypatch):
    """A minimal Spec Kit project using the Claude Code integration."""
    monkeypatch.setenv("EVERGREEN_TODAY", "2026-12-11")
    monkeypatch.delenv("SPECIFY_FEATURE", raising=False)
    (tmp_path / ".specify" / "memory").mkdir(parents=True)
    (tmp_path / ".specify" / "init-options.json").write_text(json.dumps({"integration": "claude"}), encoding="utf-8")
    return tmp_path


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path
