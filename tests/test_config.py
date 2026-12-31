# SPDX-License-Identifier: Apache-2.0
import builtins

import pytest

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


@pytest.fixture(params=["pyyaml", "builtin"])
def yaml_backend(request, monkeypatch):
    """Run a test with PyYAML (when installed) and with the built-in parser."""
    if request.param == "pyyaml":
        pytest.importorskip("yaml")
        return request.param
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "yaml":
            raise ImportError
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    return request.param


def test_unreadable_config_is_ignored(project, yaml_backend, capsys):
    write(project / ".specify/extensions/evergreen/evergreen-config.yml", "paths: [unclosed\n  - : :\n")
    config = eg.load_config(project)
    assert config["paths"]["living_specs"] == "docs/specs"
    assert config["scopes"] == eg.DEFAULT_CONFIG["scopes"]
    assert "sdd-evergreen: ignoring" in capsys.readouterr().err


@pytest.mark.parametrize(
    "text,key",
    [
        ("paths: docs\n", "paths"),
        ("paths:\n  living_specs:\n    - a\n", "paths.living_specs"),
        ("scopes:\n  strict: docs\n", "scopes.strict"),
        ("agent_files: 3\n", "agent_files"),
        ("allow_patterns: x\n", "allow_patterns"),
        ("rules: [EG001]\n", "rules"),
    ],
)
def test_invalid_value_types_fall_back_to_defaults(project, yaml_backend, capsys, text, key):
    write(project / ".specify/extensions/evergreen/evergreen-config.yml", text)
    config = eg.load_config(project)
    assert f"invalid config value for '{key}'" in capsys.readouterr().err
    assert config["paths"]["living_specs"] == "docs/specs"
    assert isinstance(config["rules"], dict)
    assert isinstance(config["allow_patterns"], list)
    assert eg.classify("docs/specs/a.md", config) == "strict"


def test_unterminated_flow_collection_is_rejected():
    with pytest.raises(ValueError):
        eg.parse_simple_yaml("paths: [unclosed\n")


CONFIG = ".specify/extensions/evergreen/evergreen-config.yml"


def test_scopes_follow_paths(project, yaml_backend, capsys):
    write(
        project / CONFIG,
        "paths:\n  decisions: ./docs/adr/\n  history: docs/log\n  changelog: docs/CAMBIOS.md\n"
        "  living_specs: capabilities\n  features: features\n  constitution: gov/constitution.md\n",
    )
    config = eg.load_config(project)
    assert config["paths"]["decisions"] == "docs/adr"
    for path in ("docs/adr/0001-x.md", "docs/log/a.md", "docs/CAMBIOS.md", "features/001-a/research.md"):
        assert eg.classify(path, config) is None, path
    assert eg.classify("capabilities/auth.md", config) == "strict"
    assert eg.classify("gov/constitution.md", config) == "strict"
    assert eg.classify("features/001-a/spec.md", config) == "feature"
    assert eg.scope_problems(config) == []
    # An ADR in the configured folder is not blocked by the guard.
    write(project / "docs/adr/0001-x.md", "# X\n\n## History\n")
    assert eg.guard(project, config, '{"tool_input": {"file_path": "docs/adr/0001-x.md"}}') == 0


def test_lint_warns_when_scopes_and_paths_disagree(project, capsys):
    write(
        project / CONFIG,
        "replace_scopes: true\npaths:\n  decisions: docs/adr\nscopes:\n  history:\n    - CHANGELOG.md\n    - docs/history/**\n",
    )
    assert eg.main(["--root", str(project), "lint"]) == 0
    assert "paths.decisions (docs/adr) has scope strict, expected history" in capsys.readouterr().err


def test_patterns_languages_and_aliases(project, yaml_backend, capsys):
    write(
        project / CONFIG,
        'language: es\nextra_patterns:\n  EG001:\n    - "bitácora\\\\b"\n  EG003:\n    - \'\\bderzeit\\b\'\n    - "(unclosed"\n'
        "  EG009:\n    - x\nstatus_aliases:\n  vigente: accepted\n  raro: whatever\n",
    )
    config = eg.load_config(project)
    err = capsys.readouterr().err
    assert config["language"] == ["es"]
    assert config["extra_patterns"] == {"EG001": ["bitácora\\b"], "EG003": ["\\bderzeit\\b"]}
    assert config["status_aliases"] == {"vigente": "accepted"}
    for message in ("invalid pattern in 'extra_patterns.EG003'", "'extra_patterns.EG009'", "'status_aliases.raro'"):
        assert message in err


def test_unknown_language_is_reported(project, yaml_backend, capsys):
    write(project / CONFIG, "language: [es, xx]\n")
    assert eg.load_config(project)["language"] == ["es"]
    assert "unknown language 'xx'; available: en, es" in capsys.readouterr().err
