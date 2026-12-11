# SPDX-License-Identifier: Apache-2.0
import pytest

from conftest import evergreen as eg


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
        "| **Deprecated** | old flag |",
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
