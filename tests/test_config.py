# SPDX-License-Identifier: Apache-2.0
import builtins

from conftest import evergreen as eg
from conftest import write

SAMPLE = """
# comment
paths:
  living_specs: "docs/living"   # trailing comment
  changelog: HISTORY.md
agent_files:
  - CLAUDE.md
  - AGENTS.md
rules:
  EG003: warning
flag: true
count: 3
empty: []
inline: [a, "b, c"]
scopes:
  history:
    - docs/meetings/**
items:
  - name: one
    value: 1
  - name: two
"""


def test_simple_yaml_parser():
    data = eg.parse_simple_yaml(SAMPLE)
    assert data["paths"] == {"living_specs": "docs/living", "changelog": "HISTORY.md"}
    assert data["agent_files"] == ["CLAUDE.md", "AGENTS.md"]
    assert data["rules"] == {"EG003": "warning"}
    assert data["flag"] is True and data["count"] == 3 and data["empty"] == []
    assert data["inline"] == ["a", "b, c"]
    assert data["scopes"] == {"history": ["docs/meetings/**"]}
    assert data["items"] == [{"name": "one", "value": 1}, {"name": "two"}]


def test_comment_only_file_is_empty():
    assert eg.parse_simple_yaml("# only\n# comments\n") == {}


def test_load_config_without_pyyaml(project, monkeypatch):
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "yaml":
            raise ImportError
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    write(project / ".specify/extensions/evergreen/evergreen-config.yml", SAMPLE)
    write(project / ".specify/extensions/evergreen/local-config.yml", "rules:\n  EG004: off\n")
    config = eg.load_config(project)
    assert config["paths"]["living_specs"] == "docs/living"
    assert config["paths"]["decisions"] == "docs/decisions"
    assert config["rules"]["EG003"] == "warning"
    assert config["rules"]["EG004"] is False  # unquoted "off" in YAML 1.1
    findings = eg.lint_text("# D\n\n~~x~~\n", "d.md", "strict", config)
    assert findings == []
    assert "docs/meetings/**" in config["scopes"]["history"]
    assert "CHANGELOG.md" in config["scopes"]["history"]


def test_replace_scopes(project):
    write(
        project / ".specify/extensions/evergreen/evergreen-config.yml",
        "replace_scopes: true\nscopes:\n  strict:\n    - handbook/**/*.md\n",
    )
    config = eg.load_config(project)
    assert config["scopes"]["strict"] == ["handbook/**/*.md"]
    assert eg.classify("handbook/a.md", config) == "strict"


def test_unreadable_config_is_ignored(project, capsys):
    write(project / ".specify/extensions/evergreen/evergreen-config.yml", "paths: [unclosed\n  - : :\n")
    config = eg.load_config(project)
    assert config["paths"]["living_specs"] == "docs/specs"
