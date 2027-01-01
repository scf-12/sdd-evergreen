# SPDX-License-Identifier: Apache-2.0
import json

import pytest

from conftest import evergreen as eg
from conftest import write


def rules(text, profile="strict"):
    return [f.rule for f in eg.lint_text(text, "doc.md", profile)]


@pytest.mark.parametrize(
    "heading",
    [
        "## Changelog",
        "## Change Log",
        "## Revision History",
        "### Version history",
        "## History",
        "## Updates",
        "## What's New",
        "## Release Notes",
        "## Clarifications",
        "### Session 2026-12-02",
        "## Amendments",
        "## Sync Impact Report",
        "## Changes since v1",
        "## **Changelog**:",
        "## 4. Revision history",
    ],
)
def test_history_headings(heading):
    assert "EG001" in rules(f"# Doc\n\n{heading}\n\ntext\n")


@pytest.mark.parametrize(
    "heading",
    ["## Order history", "## Updating a profile", "## Session management", "## Index", "## Change requests"],
)
def test_domain_headings_are_not_history(heading):
    assert "EG001" not in rules(f"# Doc\n\n{heading}\n")


@pytest.mark.parametrize(
    "line",
    [
        "Last updated: 2026-01-02",
        "**Last Updated**: March 2026",
        "- Updated: 2026-01-02 - added MFA",
        "**Updated on**: January 5, 2026",
        "Update: the endpoint returns 404.",
        "> **Edit**: clarified scope",
        "MFA is required (updated).",
        "Paging [new] in the list endpoint.",
        "Token TTL (changed in v2) is 1 hour.",
        "- **NEW**: MFA support",
        "- **Deprecated** old flag",
        "NEW: export to CSV",
        "- Q: Which IdP? → A: Okta",
        "* Q: Retention? -> A: 30 days",
        "Moves the API from v1 → v2.",
        "Version change: 1.0.0 → 1.1.0",
    ],
)
def test_revision_markers(line):
    assert "EG002" in rules(f"# Doc\n\n{line}\n")


@pytest.mark.parametrize(
    "line",
    [
        "- **updated_at**: timestamp of the last modification",
        "The checklist is re-evaluated against the **updated** spec.",
        "Users can see new messages first.",
        "The `updated` field stores an ISO timestamp.",
        "**Status**: Draft",
        "**Created**: 2026-12-01",
        "See [New](x.md), [Updated][ref] and ![new](x.png).",
        "[new]: tasks/new.md",
        "| **New** | waiting for triage |",
        "| State | **New** |",
    ],
)
def test_revision_marker_false_positives(line):
    assert "EG002" not in rules(f"# Doc\n\n{line}\n")


@pytest.mark.parametrize(
    "line",
    [
        "The service now supports OAuth.",
        "The API currently uses REST.",
        "As of v2 the limit is 100.",
        "As of this writing, exports are synchronous.",
        "At the moment exports are synchronous.",
        "For now the cache is in memory.",
        "The importer no longer supports XML.",
        "The system used to store sessions in memory.",
        "Previously, tokens expired after a day.",
        "Sessions were previously kept in Redis.",
        "The flag was formerly called beta.",
        "Exports were originally designed as batch jobs.",
        "Going forward, all endpoints require auth.",
        "Streaming will eventually replace polling.",
        "Rate limiting is planned for a future release.",
        "Webhooks are not yet implemented.",
        "The newly added endpoint returns JSON.",
        "The field was deprecated in v3.",
        "Available since v2.1.",
        "In the previous version the limit was 10.",
        "The new implementation streams results.",
        "This requirement was changed after review.",
        "The column was renamed from user_id.",
        "Storage was switched from MySQL to Postgres.",
        "It replaces the endpoint instead of the old one.",
    ],
)
def test_time_anchored_language(line):
    assert "EG003" in rules(f"# Doc\n\n{line}\n")


@pytest.mark.parametrize(
    "line",
    [
        "The currently selected tab is highlighted.",
        "The feed shows the latest messages first.",
        "Accounts that are no longer active are archived.",
        "The token is used to sign requests.",
        "Signing keys are used to verify tokens.",
        "If the user does not yet have an account, show sign-up.",
        "Users can schedule a message to send in the future.",
        "WHEN the password has been changed THEN sessions are revoked.",
        "The order status changed from pending to paid triggers an email.",
        "Users can buy now with one click.",
        "The previously selected filter is restored.",
        "A new account starts with an empty profile.",
    ],
)
def test_time_anchored_false_positives(line):
    assert "EG003" not in rules(f"# Doc\n\n{line}\n")


def test_struck_text():
    assert "EG004" in rules("# Doc\n\n~~Passwords expire every 30 days.~~\n")


def test_sync_impact_report_comment_single_and_multi_line():
    assert "EG005" in rules("<!-- Sync Impact Report: 1.0 -> 1.1 -->\n# C\n")
    assert "EG005" in rules("<!--\nSync Impact Report\nVersion change: 1.0.0 → 1.1.0\n-->\n# C\n")


def test_comment_shown_as_inline_code_is_ignored():
    assert rules("# Doc\n\nThe report looks like `<!-- Sync Impact Report -->`.\n") == []


def test_regular_html_comments_are_ignored():
    assert rules("# Doc\n\n<!-- ACTION REQUIRED: now supports placeholders -->\ntext\n") == []
    assert rules("# Doc\n\n<!--\nThe service now supports X\n-->\ntext\n") == []


def test_code_is_ignored():
    text = (
        "# Doc\n\n```text\n## Changelog\nnow supports\n```\n\n"
        "~~~\nLast updated: 2026-01-01\n~~~\n\n"
        "Use `now supports` and `~~x~~` literally.\n"
    )
    assert rules(text) == []


def test_urls_and_link_targets_are_ignored():
    text = "# Doc\n\nSee [the guide](https://example.com/now-supports-v2) and https://example.com/as-of-v2.\n"
    assert rules(text) == []


def test_front_matter_is_ignored():
    assert rules("---\nsummary: now supports X\nupdated: 2026-01-01\n---\n# Doc\n") == []


def test_ignore_directives():
    assert rules("# Doc\n\nThe API now supports X. <!-- evergreen-ignore -->\n") == []
    assert rules("# Doc\n\n<!-- evergreen-ignore-next-line -->\nThe API now supports X.\n") == []
    assert rules("<!-- evergreen-ignore-file -->\n# Doc\n\n## Changelog\n") == []


def test_feature_profile_downgrades_time_anchored_language():
    findings = eg.lint_text("# Doc\n\nThe API now supports X.\n", "doc.md", "feature")
    assert [(f.rule, f.severity) for f in findings] == [("EG003", "warning")]
    findings = eg.lint_text("# Doc\n\n## Changelog\n", "doc.md", "feature")
    assert [(f.rule, f.severity) for f in findings] == [("EG001", "error")]


def test_rule_overrides_and_patterns():
    config = eg._deep_merge(
        eg.DEFAULT_CONFIG,
        {
            "rules": {"EG003": "off", "EG004": "warning"},
            "extra_temporal_patterns": [r"\bthis quarter\b"],
            "allow_patterns": [r"^Legacy:"],
        },
    )
    text = "# Doc\n\nNow supports X? The API now supports X.\n~~old~~\nLegacy: Last updated: 2026-01-01\n"
    findings = eg.lint_text(text, "doc.md", "strict", config)
    assert [(f.rule, f.severity) for f in findings] == [("EG004", "warning")]
    config["rules"] = {}
    findings = eg.lint_text("# Doc\n\nShips this quarter.\n", "doc.md", "strict", config)
    assert [f.rule for f in findings] == ["EG003"]


def test_findings_are_sorted_and_located():
    findings = eg.lint_text("# Doc\n\nIt previously used X (changed in v2).\n", "a.md", "strict")
    assert [(f.line, f.column) for f in findings] == sorted((f.line, f.column) for f in findings)
    assert findings[0].path == "a.md" and findings[0].line == 3


@pytest.mark.parametrize(
    "path,expected",
    [
        ("docs/specs/auth.md", "strict"),
        ("docs/architecture.md", "strict"),
        ("README.md", "strict"),
        ("CLAUDE.md", "strict"),
        (".specify/memory/constitution.md", "strict"),
        ("specs/001-auth/spec.md", "feature"),
        ("specs/001-auth/contracts/api.md", "feature"),
        ("specs/001-auth/clarifications.md", None),
        ("specs/001-auth/research.md", None),
        ("specs/001-auth/checklists/requirements.md", None),
        ("docs/decisions/0001-x.md", None),
        ("docs/history/constitution-amendments.md", None),
        ("CHANGELOG.md", None),
        (".specify/templates/spec-template.md", None),
        ("src/app.py", None),
        ("notes/todo.md", None),
        ("./docs/specs/auth.md", "strict"),
    ],
)
def test_classify(path, expected):
    assert eg.classify(path, eg.DEFAULT_CONFIG) == expected


SPANISH = {**eg.DEFAULT_CONFIG, "language": ["es"]}


def rules_es(line, config=SPANISH):
    return [f.rule for f in eg.lint_text(f"# Doc\n\n{line}\n", "doc.md", "strict", config)]


@pytest.mark.parametrize(
    "line",
    [
        "## Historial",
        "## Historial de cambios",
        "## Registro de cambios",
        "## Control de cambios",
        "## Registro de decisiones",
        "## 3. Aclaraciones",
        "### Sesión 2026-12-02",
        "## Notas de la versión",
        "## ¿Qué hay de nuevo?",
        "## Versiones anteriores",
        "## Cambios desde v1",
    ],
)
def test_spanish_history_headings(line):
    assert "EG001" in rules_es(line)
    assert rules_es(line, eg.DEFAULT_CONFIG) == []


@pytest.mark.parametrize(
    "line",
    [
        "## Historial de pedidos",
        "## Control de versiones",
        "## Gestión de sesiones",
        "## Actualizaciones de inventario",
        "## Actualizaciones",
        "## Revisiones",
    ],
)
def test_spanish_domain_headings_are_not_history(line):
    assert rules_es(line) == []


@pytest.mark.parametrize(
    "line",
    [
        "Última actualización: 2026-01-02",
        "**Última actualización**: marzo de 2026",
        "- **Última modificación:** 2 de enero de 2026",
        "Actualizado: 2026-01-02 - se añade MFA",
        "Modificado el: 02/01/2026",
        "> **Nota de actualización**: nuevo alcance",
        "Fe de erratas: el límite es 10.",
        "- (actualizado) MFA es obligatorio.",
        "> - [ ] [nuevo] exportar a CSV",
        "1. **Nuevo** exportar a CSV",
        "MFA (actualizado): es obligatorio.",
        "El límite (modificado el 2 de enero) es 10.",
        "El rol (añadido en la fase 2) es opcional.",
        "El TTL (cambiado en v2) es de 1 hora.",
        "**NUEVO**: exportar a CSV",
        "- **Nuevo:** exportar a CSV",
        "- **Obsoleto** opción",
        "NUEVO: exportar a CSV",
        "- P: ¿Qué IdP? → R: Okta",
        "* P: ¿Retención? -> R: 30 días",
        "Cambio de versión: 1.0.0",
    ],
)
def test_spanish_revision_markers(line):
    assert "EG002" in rules_es(line)
    assert "EG002" not in rules_es(line, eg.DEFAULT_CONFIG)


@pytest.mark.parametrize(
    "line",
    [
        "- **Última actualización**: fecha del último cambio del pedido",
        "- nuevo: pedido recién creado",
        "- Actualización: el usuario edita su perfil",
        "El correo se envía al **nuevo** responsable.",
        "**Estado**: borrador",
        "**Creado**: 2026-12-01",
        "- P: probabilidad del riesgo",
        "El estado de la tarea (nueva) aparece arriba.",
        "(nueva) es el estado inicial de la tarea.",
        "Los pedidos (eliminados en 30 días) no se listan.",
        "Ver [Nueva](x.md).",
        "- [Nueva](x.md): estado inicial",
        "- [Nueva][estados]",
        "[nueva]: estados/nueva.md",
        "| **Nueva** |",
        "| Estado | **Nueva** | inicial |",
        "| **Nueva**: inicial |",
        "**Nueva** es el estado inicial.",
    ],
)
def test_spanish_revision_marker_false_positives(line):
    assert rules_es(line) == []


@pytest.mark.parametrize(
    "line",
    [
        "El importador ya no soporta XML.",
        "La clave ya no es necesaria.",
        "Los webhooks aún no están implementados.",
        "El cliente todavía no admite SSO.",
        "Por ahora la caché está en memoria.",
        "A partir de ahora las rutas exigen token.",
        "La API actualmente usa REST.",
        "El servicio ahora se incluye en el plan base.",
        "El campo antes se llamaba user_id.",
        "Originalmente era un proceso por lotes.",
        "Hasta ahora el límite es 10.",
        "De ahora en adelante todo requiere sesión.",
        "En adelante, todo requiere sesión.",
        "La columna se renombró.",
        "Los campos se eliminaron del contrato.",
        "El endpoint de pagos se reemplazó por el de cobros.",
        "El campo `user_id` se renombró.",
        "Se eliminó el soporte de XML.",
        "Última versión al 3 de marzo.",
        "Se admite en una futura versión.",
    ],
)
def test_spanish_time_anchored_language(line):
    assert "EG003" in rules_es(line)
    assert rules_es(line, eg.DEFAULT_CONFIG) == []


@pytest.mark.parametrize(
    "line",
    [
        "La vista Hoy muestra las tareas del día.",
        "El sistema valida los datos antes de guardar.",
        "El paso 2 ocurre después del paso 1.",
        "El plan cubre desde el hito 1 hasta el hito 3.",
        "Las cuentas que ya no están activas se archivan.",
        "Si el usuario aún no tiene cuenta, se muestra el registro.",
        "Aplica a personas de 18 años en adelante.",
        "Al aprobarse, el borrador pasa a ser definitivo.",
        "Si se cambió la contraseña, las sesiones se revocan.",
        "La tarea se eliminó por el usuario.",
        "La tarea se eliminó correctamente.",
        "Se eliminó la tarea.",
        "El documento se eliminó por el usuario.",
        "Cuando el campo se cambió, el formulario pide confirmación.",
        "Si el documento no se cambió, no se guarda.",
        "Los elementos que se eliminaron van a la papelera.",
        "La pestaña actualmente seleccionada se resalta.",
        "Una cuenta nueva empieza con un perfil vacío.",
    ],
)
def test_spanish_time_anchored_false_positives(line):
    assert rules_es(line) == []


@pytest.mark.parametrize(
    "rule,pattern,reported,ignored",
    [
        ("EG001", "verlauf", "## Verlauf", "## Verlauf der Bestellung"),
        ("EG002", r"^stand:\s*\d", "Stand: 2026-01-02", "Der Stand: offen"),
        ("EG003", r"\bderzeit\b", "Derzeit nutzt die API REST.", "Die API nutzt REST."),
    ],
)
def test_extra_patterns(rule, pattern, reported, ignored):
    config = {**eg.DEFAULT_CONFIG, "extra_patterns": {rule: [pattern]}}
    assert rules_es(reported, config) == [rule]
    assert rules_es(ignored, config) == []
    assert rules_es(reported, eg.DEFAULT_CONFIG) == []


def test_adr_status_rule(project, capsys):
    root = ["--root", str(project)]
    write(project / "docs/decisions/0001-a.md", "# A\n\n- Estado: en debate\n")
    write(project / "docs/decisions/0002-b.md", "---\nstatus: accepted\n---\n# B\n")
    assert eg.main([*root, "lint", "--format", "json"]) == 0
    findings = json.loads(capsys.readouterr().out)
    assert [(f["rule"], f["severity"], f["path"]) for f in findings] == [
        ("EG006", "warning", "docs/decisions/0001-a.md")
    ]
    assert eg.main([*root, "lint", "docs/decisions/0002-b.md", "--format", "json"]) == 0
    assert json.loads(capsys.readouterr().out) == []
    config = project / ".specify/extensions/evergreen/evergreen-config.yml"
    write(config, "rules:\n  EG006: error\n")
    assert eg.main([*root, "lint"]) == 1
    write(config, "rules:\n  EG006: off\n")
    assert eg.main([*root, "lint", "--warnings-as-errors"]) == 0
