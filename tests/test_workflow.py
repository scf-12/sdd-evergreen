# SPDX-License-Identifier: Apache-2.0
import io
import json

import pytest

from conftest import REPO_ROOT, write
from conftest import evergreen as eg

SPEC_WITH_CLARIFICATIONS = """# Feature Specification: Auth

**Created**: 2026-12-01

## Clarifications

### Session 2026-12-02

- Q: Which IdP? → A: Okta
- Q: Session length? → A: 8 hours

## Requirements

- **FR-001**: System MUST authenticate users with Okta.
"""

CONSTITUTION = """<!--
Sync Impact Report
Version change: 1.0.0 → 1.1.0
Added sections: Evergreen Documentation
-->
# Demo Constitution

## Core Principles

### I. Test-First

Tests MUST be written first.

**Version**: 1.1.0 | **Ratified**: 2026-12-01 | **Last Amended**: 2026-12-11
"""


def config(project):
    return eg.load_config(project)


def test_scaffold_creates_layout_and_is_idempotent(project):
    changed = eg.scaffold(project, config(project), quiet=True)
    for expected in (
        "docs/specs/README.md",
        "docs/decisions/README.md",
        "docs/history/README.md",
        "CHANGELOG.md",
        "CLAUDE.md",
    ):
        assert expected in changed
    adr = project / "docs/decisions/0000-keep-documentation-evergreen-and-record-history-separately.md"
    assert adr.is_file()
    assert "status: accepted" in adr.read_text(encoding="utf-8")
    assert "ADR-0000" in (project / "docs/decisions/README.md").read_text(encoding="utf-8")
    assert eg.scaffold(project, config(project), quiet=True) == []


def test_scaffold_output_passes_lint(project):
    eg.scaffold(project, config(project), quiet=True)
    findings = []
    for path in eg.iter_markdown_files(project):
        findings += eg.lint_file(path, project, config(project))
    assert findings == []


def test_agent_block_preserves_user_content(project):
    write(project / "CLAUDE.md", "# Project\n\nUser notes.\n")
    eg.scaffold(project, config(project), quiet=True)
    text = (project / "CLAUDE.md").read_text(encoding="utf-8")
    assert text.startswith("# Project\n\nUser notes.\n\n<!-- EVERGREEN START -->")
    text = text.replace("Documents describe the current state only.", "STALE")
    (project / "CLAUDE.md").write_text(text + "\nTrailing user notes.\n", encoding="utf-8")
    eg.scaffold(project, config(project), quiet=True)
    text = (project / "CLAUDE.md").read_text(encoding="utf-8")
    assert "STALE" not in text and "Trailing user notes." in text
    assert text.count("<!-- EVERGREEN START -->") == 1


@pytest.mark.parametrize(
    "integration,expected",
    [
        ("claude", "CLAUDE.md"),
        ("copilot", ".github/copilot-instructions.md"),
        ("codex", "AGENTS.md"),
        ("unknown", "AGENTS.md"),
    ],
)
def test_agent_file_selection(project, integration, expected):
    (project / ".specify/init-options.json").write_text(json.dumps({"integration": integration}), encoding="utf-8")
    assert eg.agent_files(project, config(project)) == [expected]


def test_normalize_moves_clarifications_and_impact_report(project, capsys):
    feature = project / "specs/001-auth"
    write(feature / "spec.md", SPEC_WITH_CLARIFICATIONS)
    write(project / ".specify/memory/constitution.md", CONSTITUTION)
    write(project / ".specify/feature.json", json.dumps({"feature_directory": "specs/001-auth"}))

    assert eg.normalize(project, config(project), None, ["spec", "constitution"]) == 0
    out = capsys.readouterr().out
    assert "moved the Clarifications section" in out
    assert "moved the Sync Impact Report" in out
    assert "Findings: 0 error(s), 0 warning(s)" in out

    spec = (feature / "spec.md").read_text(encoding="utf-8")
    assert "Clarifications" not in spec and "Q: Which IdP" not in spec
    assert "## Requirements" in spec and "**Created**" in spec
    log = (feature / "clarifications.md").read_text(encoding="utf-8")
    assert log.startswith("# Clarifications Log: 001-auth")
    assert "## Session 2026-12-02\n\n- Q: Which IdP? → A: Okta\n- Q: Session length? → A: 8 hours" in log

    constitution = (project / ".specify/memory/constitution.md").read_text(encoding="utf-8")
    assert constitution.startswith("# Demo Constitution") and "Sync Impact" not in constitution
    amendments = (project / "docs/history/constitution-amendments.md").read_text(encoding="utf-8")
    assert "## 2026-12-11: 1.0.0 → 1.1.0" in amendments and "Added sections" in amendments


def test_normalize_merges_later_sessions_without_duplicates(project, capsys):
    feature = project / "specs/001-auth"
    write(feature / "spec.md", SPEC_WITH_CLARIFICATIONS)
    eg.normalize(project, config(project), "specs/001-auth", ["spec"])
    write(
        feature / "spec.md",
        (feature / "spec.md")
        .read_text(encoding="utf-8")
        .replace(
            "## Requirements",
            "## Clarifications\n\n### Session 2026-12-02\n\n- Q: Which IdP? → A: Okta\n\n"
            "### Session 2026-12-05\n\n- Q: Lockout? → A: 5 attempts\n\n## Requirements",
        ),
    )
    eg.normalize(project, config(project), "001-auth", ["spec"])
    log = (feature / "clarifications.md").read_text(encoding="utf-8")
    assert log.count("Q: Which IdP?") == 1
    assert "## Session 2026-12-05\n\n- Q: Lockout? → A: 5 attempts" in log
    assert "Clarifications" not in (feature / "spec.md").read_text(encoding="utf-8")


def test_normalize_reports_findings_without_feature(project, capsys):
    write(project / "docs/specs/auth.md", "# Auth\n\nThe service now supports OAuth.\n")
    eg.normalize(project, config(project), None, ["spec", "constitution"])
    out = capsys.readouterr().out
    assert "Feature directory: not resolved" in out
    assert "EG003" in out and "Findings: 1 error(s)" in out


def test_extract_section_handles_last_section_and_fences():
    text = "# T\n\n```\n## Clarifications\n```\n\n## A\n\nx\n\n## Clarifications\n\n- Q: a → A: b\n"
    section, rest = eg.extract_section(text, eg.CLARIFICATIONS_HEADING)
    assert section.startswith("## Clarifications\n")
    assert rest == "# T\n\n```\n## Clarifications\n```\n\n## A\n\nx\n"


def test_adr_lifecycle(project):
    cfg = config(project)
    eg.scaffold(project, cfg, quiet=True)
    first = eg.adr_new(project, cfg, "Use PostgreSQL for persistence")
    assert first.name == "0001-use-postgresql-for-persistence.md"
    assert "status: proposed" in first.read_text(encoding="utf-8")
    second = eg.adr_new(project, cfg, "Use DynamoDB for persistence", "proposed", supersedes="1")
    assert "Supersedes [ADR-0001](0001-use-postgresql-for-persistence.md)." in second.read_text(encoding="utf-8")
    assert "status: superseded by ADR-0002" in first.read_text(encoding="utf-8")
    eg.adr_set_status(project, cfg, "ADR-0002", "accepted")
    records = {r["id"]: r for r in eg.list_adrs(project, cfg)}
    assert records["ADR-0002"]["status"] == "accepted"
    assert records["ADR-0002"]["title"] == "Use DynamoDB for persistence"
    index = (project / "docs/decisions/README.md").read_text(encoding="utf-8")
    assert (
        "| [ADR-0002](0002-use-dynamodb-for-persistence.md) | Use DynamoDB for persistence | accepted | 2026-12-11 |"
        in index
    )


def test_adr_unknown_reference(project):
    with pytest.raises(SystemExit):
        eg.adr_set_status(project, config(project), "42", "accepted")


def test_living_spec_index(project):
    cfg = config(project)
    eg.scaffold(project, cfg, quiet=True)
    write(
        project / "docs/specs/auth.md", "---\ncapability: auth\nsummary: Sign-in and sessions\n---\n# Authentication\n"
    )
    eg.rebuild_indexes(project, cfg)
    index = (project / "docs/specs/README.md").read_text(encoding="utf-8")
    assert "| [Authentication](auth.md) | Sign-in and sessions |" in index
    specs = eg.list_living_specs(project, cfg)
    assert specs[0]["capability"] == "auth"


def test_changelog_add(project):
    cfg = config(project)
    eg.scaffold(project, cfg, quiet=True)
    assert eg.changelog_add(project, cfg, "fixed", "Retry failed webhooks")
    assert eg.changelog_add(project, cfg, "Added", "Export orders as CSV")
    assert eg.changelog_add(project, cfg, "Added", "Filter orders by status")
    assert not eg.changelog_add(project, cfg, "Added", "Export orders as CSV")
    text = (project / "CHANGELOG.md").read_text(encoding="utf-8")
    unreleased = text.split("## [Unreleased]")[1]
    assert unreleased == (
        "\n\n### Added\n\n- Export orders as CSV\n- Filter orders by status\n\n### Fixed\n\n- Retry failed webhooks\n"
    )
    with pytest.raises(SystemExit):
        eg.changelog_add(project, cfg, "Misc", "x")


def test_changelog_keeps_released_sections(project):
    cfg = config(project)
    write(
        project / "CHANGELOG.md",
        "# Changelog\n\n## [1.0.0] - 2026-11-01\n\n### Added\n\n- First release\n",
    )
    eg.changelog_add(project, cfg, "Changed", "Faster search")
    text = (project / "CHANGELOG.md").read_text(encoding="utf-8")
    assert text.index("## [Unreleased]") < text.index("### Changed") < text.index("## [1.0.0]")
    assert "- First release" in text


def test_feature_status_and_mark_archived(project):
    cfg = config(project)
    feature = project / "specs/002-export"
    write(feature / "spec.md", "# S\n")
    write(feature / "tasks.md", "- [x] T001 a\n- [X] T002 b\n- [ ] T003 c\n  - [x] T004 nested\n")
    (feature / "contracts").mkdir()
    status = eg.feature_status(project, cfg, "specs/002-export")
    assert status["feature_dir"] == "specs/002-export"
    assert status["tasks"] == {"total": 4, "done": 3}
    assert "contracts/" in status["files"] and status["archived"] is None
    eg.mark_archived(project, cfg, "specs/002-export", ["export", "orders"])
    status = eg.feature_status(project, cfg, "specs/002-export")
    assert status["archived"] == {"archived": "2026-12-11", "capabilities": ["export", "orders"]}


def test_feature_resolution_order(project, monkeypatch):
    cfg = config(project)
    write(project / "specs/001-a/spec.md", "# a\n")
    write(project / "specs/002-b/spec.md", "# b\n")
    write(project / ".specify/feature.json", json.dumps({"feature_directory": "specs/001-a"}))
    assert eg.resolve_feature_dir(project, cfg, None).name == "001-a"
    monkeypatch.setenv("SPECIFY_FEATURE", "002-b")
    assert eg.resolve_feature_dir(project, cfg, None).name == "002-b"
    assert eg.resolve_feature_dir(project, cfg, "001-a").name == "001-a"
    assert eg.resolve_feature_dir(project, cfg, "specs/999-missing") is None


def test_guard(project, capsys):
    cfg = config(project)
    bad = write(project / "docs/specs/auth.md", "# Auth\n\nThe service now supports OAuth.\n")
    good = write(project / "docs/specs/orders.md", "# Orders\n\nThe service supports CSV export.\n")
    feature = write(project / "specs/001-a/spec.md", "# S\n\nThe API currently supports X.\n")
    history = write(project / "CHANGELOG.md", "# Changelog\n\n## Changelog\n")

    payload = {"tool_name": "Write", "tool_input": {"file_path": str(bad)}}
    assert eg.guard(project, cfg, json.dumps(payload)) == 2
    assert "EG003" in capsys.readouterr().err
    for path in (good, feature, history):
        assert eg.guard(project, cfg, json.dumps({"tool_input": {"file_path": str(path)}})) == 0
    relative = {"cwd": str(project), "toolInput": {"filePath": "docs/specs/auth.md"}}
    assert eg.guard(project, cfg, json.dumps(relative)) == 2
    stringified = {"toolArgs": json.dumps({"path": "docs/specs/auth.md"})}
    assert eg.guard(project, cfg, json.dumps(stringified)) == 2
    assert eg.guard(project, cfg, "not json") == 0
    assert eg.guard(project, cfg, "") == 0
    assert eg.guard(project, cfg, json.dumps({"tool_input": {"file_path": "missing.md"}})) == 0


def test_cli_main(project, monkeypatch, capsys):
    root = ["--root", str(project)]
    assert eg.main(root + ["scaffold"]) == 0
    write(project / "docs/specs/auth.md", "# Auth\n\nLast updated: 2026-01-01\n")
    assert eg.main(root + ["lint"]) == 1
    capsys.readouterr()
    assert eg.main(root + ["lint", "--format", "json"]) == 1
    data = json.loads(capsys.readouterr().out)
    assert data[0]["rule"] == "EG002" and data[0]["path"] == "docs/specs/auth.md"
    (project / "docs/specs/auth.md").write_text("# Auth\n\nThe service supports OAuth.\n", encoding="utf-8")
    assert eg.main(root + ["lint"]) == 0
    write(project / "specs/001-a/spec.md", "# S\n\nIt currently uses X.\n")
    assert eg.main(root + ["lint"]) == 0
    assert eg.main(root + ["lint", "--warnings-as-errors"]) == 1
    assert eg.main(root + ["lint", "--profile", "strict", "specs/001-a/spec.md"]) == 1
    capsys.readouterr()
    assert eg.main(root + ["adr", "new", "Use Kafka for events"]) == 0
    assert capsys.readouterr().out.strip() == "docs/decisions/0001-use-kafka-for-events.md"
    assert eg.main(root + ["adr", "status", "1", "accepted"]) == 0
    assert eg.main(root + ["changelog", "Added", "Order events"]) == 0
    assert eg.main(root + ["context"]) == 0
    out = capsys.readouterr().out
    assert "ADR-0001 [accepted] Use Kafka for events" in out
    assert eg.main(root + ["context", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["decisions"][1]["id"] == "ADR-0001"
    assert eg.main(root + ["feature", "--feature-dir", "specs/001-a"]) == 0
    assert json.loads(capsys.readouterr().out)["feature_dir"] == "specs/001-a"
    assert eg.main(root + ["mark-archived", "--feature-dir", "specs/001-a", "--capabilities", "a"]) == 0
    assert eg.main(root + ["index"]) == 0
    monkeypatch.setattr(
        "sys.stdin",
        io.TextIOWrapper(io.BytesIO(b'{"tool_input":{"file_path":"docs/specs/auth.md"}}'), encoding="utf-8"),
    )
    assert eg.main(root + ["guard"]) == 0


def test_find_project_root(project, monkeypatch):
    nested = project / "src/app"
    nested.mkdir(parents=True)
    monkeypatch.chdir(nested)
    assert eg.find_project_root() == project.resolve()


CONFIG = ".specify/extensions/evergreen/evergreen-config.yml"


def test_normalize_moves_spanish_clarifications(project):
    write(project / CONFIG, "language: es\n")
    spec = write(
        project / "specs/001-a/spec.md",
        "# S\n\n## Aclaraciones\n\n### Sesión 2026-12-02\n\n- P: ¿IdP? → R: Okta\n\n## Requisitos\n\nTexto.\n",
    )
    eg.normalize(project, config(project), "001-a", ["spec"])
    assert "Aclaraciones" not in spec.read_text(encoding="utf-8")
    log = (project / "specs/001-a/clarifications.md").read_text(encoding="utf-8")
    assert "## Sesión 2026-12-02\n\n- P: ¿IdP? → R: Okta" in log


@pytest.mark.parametrize(
    "line,expected",
    [
        ("**Version**: 1.1.0 | **Ratified**: 2026-03-01 | **Last Amended**: 2026-05-04", "2026-05-04"),
        ("**Version**: 1.0.0 | **Ratified**: 2026-03-01 | **Last Amended**: TODO", "2026-03-01"),
        ("Versión: 1.1.0 | Ratificada: 2026-03-01 | Última enmienda: 2026-05-04", "2026-05-04"),
        ("**Version**: 1.0.0", "2026-12-11"),
    ],
)
def test_amendment_log_uses_the_constitution_date(project, line, expected):
    write(
        project / ".specify/memory/constitution.md",
        f"<!--\nSync Impact Report\nVersion change: 1.0.0 → 1.1.0\n-->\n# C\n\n{line}\n",
    )
    eg.move_constitution_report(project, config(project))
    log = (project / "docs/history/constitution-amendments.md").read_text(encoding="utf-8")
    assert f"## {expected}: 1.0.0 → 1.1.0" in log


def test_project_templates_take_precedence(project):
    templates = project / ".specify/evergreen/templates"
    write(templates / "agent-rules.md", "## Documentación perenne\n\nLas decisiones van en `{{DECISIONS}}/`.\n")
    write(templates / "decisions-index.md", "| ADR | Decisión | Estado | Fecha |\n| --- | --- | --- | --- |\n")
    write(templates / "living-specs-index-empty.md", "_Sin especificaciones._\n")
    write(templates / "adr-template.md", "---\nstatus: {{STATUS}}\ndate: {{DATE}}\n---\n# {{TITLE}}\n\n## Contexto\n")
    write(templates / "living-spec-template.md", "# {{TITLE}}\n")
    cfg = config(project)
    eg.scaffold(project, cfg, quiet=True)
    assert eg.scaffold(project, cfg, quiet=True) == []
    agent = (project / "CLAUDE.md").read_text(encoding="utf-8")
    assert "Las decisiones van en `docs/decisions/`." in agent and "Documents describe" not in agent
    assert "_Sin especificaciones._" in (project / "docs/specs/README.md").read_text(encoding="utf-8")
    eg.adr_new(project, cfg, "Decisión única")
    second = eg.adr_new(project, cfg, "Otra", supersedes="1")
    assert "Supersedes [ADR-0001](0001-decision-unica.md)." in second.read_text(encoding="utf-8")
    index = (project / "docs/decisions/README.md").read_text(encoding="utf-8")
    assert "| ADR | Decisión | Estado | Fecha |" in index and "| ADR | Decision |" not in index
    assert eg.feature_status(project, cfg, None)["templates"] == {
        "living_spec": ".specify/evergreen/templates/living-spec-template.md"
    }


BODY_ADR = "# Usar PostgreSQL\n\n- Estado: aceptada\n- **Fecha**: 2025-04-01\n\n## Contexto\n\nTexto.\n"


def test_unknown_status_is_reported_everywhere(project, capsys):
    root = ["--root", str(project)]
    write(project / "docs/decisions/0001-usar-postgresql.md", BODY_ADR)
    assert eg.list_adrs(project, config(project))[0]["status"] == "unknown"
    assert eg.main([*root, "context"]) == 0
    out = capsys.readouterr().out
    assert "unrecognized status" in out and "ADR-0001 [aceptada] Usar PostgreSQL" in out
    assert "omitted" not in out
    for command in (["context", "--json"], ["index"]):
        assert eg.main([*root, *command]) == 0
        assert "0001-usar-postgresql.md: unrecognized ADR status 'aceptada'" in capsys.readouterr().err


@pytest.mark.parametrize("text", ["language: es\n", "status_aliases:\n  aceptada: accepted\n"])
def test_status_aliases(project, capsys, text):
    write(project / CONFIG, text)
    write(project / "docs/decisions/0001-usar-postgresql.md", BODY_ADR)
    record = eg.list_adrs(project, config(project))[0]
    assert (record["status"], record["status_label"], record["date"]) == ("accepted", "aceptada", "2025-04-01")
    assert eg.main(["--root", str(project), "context"]) == 0
    captured = capsys.readouterr()
    assert "Decisions in force: `docs/decisions/`\n- ADR-0001 [accepted]" in captured.out
    assert "unrecognized" not in captured.out + captured.err


def test_status_words(project):
    write(project / CONFIG, "language: es\n")
    cfg = config(project)
    assert eg.canonical_status("Superseded by ADR-0002", cfg) == "superseded by ADR-0002"
    assert eg.canonical_status("Reemplazada por ADR-0002", cfg) == "superseded"
    assert eg.canonical_status("acceptedish", cfg) == "unknown"
    assert eg.canonical_status("", cfg) == "unknown"


def test_adr_migrate(project, capsys):
    root = ["--root", str(project)]
    write(project / CONFIG, "language: es\n")
    listed = write(project / "docs/decisions/0001-usar-postgresql.md", BODY_ADR)
    section = write(project / "docs/decisions/0002-b.md", "# B\n\n## Status\n\nAccepted\n\n## Context\n\nText.\n")
    kept = "---\nstatus: accepted\n---\n# C\n\n- Status: rejected\n"
    both = write(project / "docs/decisions/0003-c.md", kept)
    assert eg.main([*root, "adr", "migrate", "--dry-run"]) == 0
    assert capsys.readouterr().out.count("would change") == 2
    assert listed.read_text(encoding="utf-8") == BODY_ADR
    assert eg.main([*root, "adr", "migrate"]) == 0
    assert listed.read_text(encoding="utf-8") == (
        "---\nstatus: accepted\ndate: 2025-04-01\n---\n\n# Usar PostgreSQL\n\n## Contexto\n\nTexto.\n"
    )
    assert section.read_text(encoding="utf-8") == "---\nstatus: accepted\n---\n\n# B\n\n## Context\n\nText.\n"
    assert both.read_text(encoding="utf-8") == kept
    capsys.readouterr()
    assert eg.main([*root, "adr", "migrate"]) == 0
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize(
    "authored,status,note",
    [
        ("propuesta (se implementa en M4)", "proposed", "Se implementa en M4"),
        ("**Aceptada**, pendiente de M4", "accepted", "Pendiente de M4"),
        ('propuesta: ver "M4"', "proposed", 'Ver "M4"'),
        ("en vigor (desde M2)", "accepted", "Desde M2"),
        ("Accepted (pending M4)", "accepted", "Pending M4"),
        ("reemplazada por [ADR-0005](0005-x.md) (M4)", "superseded by ADR-0005", "M4"),
        ("Superseded by ADR-5", "superseded by ADR-0005", ""),
        ("en debate (M4)", "en debate (M4)", ""),
    ],
)
def test_adr_migrate_writes_the_canonical_status(project, authored, status, note):
    write(project / CONFIG, "language: es\nstatus_aliases:\n  en vigor: accepted\n")
    cfg = config(project)
    note = f"{note}\n\n" if note else ""
    expected = f"---\nstatus: {status}\n---\n\n# T\n\n{note}## Contexto\n\nTexto.\n"
    line = f"# T\n\n- Estado: {authored}\n\n## Contexto\n\nTexto.\n"
    section = f"# T\n\n## Estado\n\n{authored}\n\n## Contexto\n\nTexto.\n"
    for text in (line, section):
        assert eg.migrate_adr_text(text, cfg) == expected
    assert eg.migrate_adr_text(expected, cfg) == expected


def test_adr_migrate_repairs_front_matter(project):
    write(project / CONFIG, "language: es\n")
    cfg = config(project)
    text = "---\nstatus: propuesta (se implementa en M4)\ndate: 2025-04-01\n---\n\n# T\n\n## Contexto\n"
    assert eg.migrate_adr_text(text, cfg) == (
        "---\nstatus: proposed\ndate: 2025-04-01\n---\n\n# T\n\nSe implementa en M4\n\n## Contexto\n"
    )
    for kept in ("---\nstatus: aceptada # revisar\n---\n# T\n", "---\nowner: ana\n---\n# T\n", "# T\n"):
        assert eg.migrate_adr_text(kept, cfg) == kept


@pytest.mark.parametrize(
    "title,listed",
    [
        ("0003 · Título", "Título"),
        ("3. Título", "Título"),
        ("ADR 3 - Título", "Título"),
        ("ADR-0003: Título", "Título"),
        ("0003 Título", "Título"),
        ("3 capas de caché", "3 capas de caché"),
        ("3-tier", "3-tier"),
        ("2026: plan", "2026: plan"),
    ],
)
def test_adr_title_omits_its_own_number(project, capsys, title, listed):
    write(project / "docs/decisions/0003-t.md", f"---\nstatus: accepted\n---\n# {title}\n")
    assert eg.main(["--root", str(project), "context"]) == 0
    assert f"- ADR-0003 [accepted] {listed} (" in capsys.readouterr().out
    assert f"| [ADR-0003](0003-t.md) | {listed} |" in (project / "docs/decisions/README.md").read_text(encoding="utf-8")


def test_adr_status_command_migrates_and_validates(project):
    root = ["--root", str(project)]
    adr = write(project / "docs/decisions/0001-usar-postgresql.md", BODY_ADR)
    assert eg.main([*root, "adr", "status", "1", "rejected"]) == 0
    text = adr.read_text(encoding="utf-8")
    assert "status: rejected" in text and "Estado" not in text
    for args in (["status", "1", "rechazada"], ["status", "1", "superseded"], ["new", "X", "--status", "rejected"]):
        with pytest.raises(SystemExit):
            eg.main([*root, "adr", *args])


def test_configured_paths_reach_messages_and_documents(project, capsys):
    root = ["--root", str(project)]
    write(
        project / CONFIG,
        "paths:\n  decisions: docs/adr\n  history: docs/log\n  changelog: NEWS.md\n  living_specs: docs/caps\n",
    )
    assert eg.main([*root, "scaffold"]) == 0
    write(project / "docs/caps/a.md", "# A\n\n## History\n")
    assert eg.guard(project, config(project), '{"tool_input": {"file_path": "docs/caps/a.md"}}') == 2
    generated = capsys.readouterr().err
    for name in ("CLAUDE.md", "docs/log/README.md", "docs/caps/README.md"):
        generated += (project / name).read_text(encoding="utf-8")
    generated += next((project / "docs/adr").glob("0000-*.md")).read_text(encoding="utf-8")
    assert "docs/adr" in generated and "NEWS.md" in generated and "docs/log" in generated
    for default in ("docs/decisions", "docs/history", "docs/specs", "CHANGELOG.md"):
        assert default not in generated
    assert eg.main([*root, "paths"]) == 0
    assert json.loads(capsys.readouterr().out)["decisions"] == "docs/adr"


def test_agent_instructions_name_no_default_folder():
    files = [*(REPO_ROOT / "extension/commands").glob("*.md"), *(REPO_ROOT / "preset").rglob("*.md")]
    assert len(files) > 10
    for path in files:
        text = path.read_text(encoding="utf-8")
        for default in ("docs/specs", "docs/decisions", "docs/history", "CHANGELOG.md"):
            assert default not in text, f"{path.name}: {default}"


SKILL = "---\nname: speckit-plan\ndisable-model-invocation: false\n---\n\nBody\n"
RULES_SECTION = "\n\n## Evergreen Documentation Rules (sdd-evergreen)\n\n- Rule.\n"


def _integration(project, no_invocation):
    settings = {"claude": {"parsed_options": {"no_model_invocation": no_invocation}}}
    write(project / ".specify/integration.json", json.dumps({"integration_settings": settings}))


def test_repair_skills(project):
    skills = project / ".claude/skills"
    plan = write(skills / "speckit-plan/SKILL.md", SKILL + RULES_SECTION)
    own = write(skills / "speckit-evergreen-lint/SKILL.md", SKILL)
    write(project / ".specify/presets/.registry", json.dumps({"presets": {"evergreen-writing": {}}}))
    _integration(project, False)
    assert eg.repair_skills(project) == []
    _integration(project, True)
    assert eg.repair_skills(project) == [".claude/skills/speckit-plan/SKILL.md"]
    fixed = SKILL.replace("false", "true")
    assert plan.read_text(encoding="utf-8") == fixed + RULES_SECTION
    assert eg.repair_skills(project) == []
    assert own.read_text(encoding="utf-8") == SKILL
    # The preset is gone but its rules are still in the skill.
    write(project / ".specify/presets/.registry", json.dumps({"presets": {}}))
    write(plan, fixed + RULES_SECTION + "\n## Other preset\n\nText.\n")
    eg.repair_skills(project)
    assert plan.read_text(encoding="utf-8") == fixed + "\n## Other preset\n\nText.\n"


def test_repair_skills_adds_a_missing_flag():
    text = "---\nname: speckit-plan\n---\n\ndisable-model-invocation: false\n"
    assert eg.disable_model_invocation(text) == text.replace("plan\n---", "plan\ndisable-model-invocation: true\n---")
