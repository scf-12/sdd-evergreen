# Rule Reference

The lint reads Markdown files, skips YAML front matter, fenced code blocks, inline
code, link targets, bare URLs and HTML comments (except change reports), and
reports findings as `path:line:column: RULE [severity] message: "excerpt"`.

## Profiles and scopes

Each file is classified by the first matching scope list.

| Scope | Default patterns | Behavior |
| --- | --- | --- |
| `history` | `CHANGELOG.md`, `docs/decisions/**`, `docs/history/**`, `specs/*/clarifications.md`, `specs/*/research.md`, `specs/*/checklists/**`, `.specify/templates/**`, `.specify/extensions/**`, `.specify/presets/**`, `.specify/workflows/**`, `.claude/**`, `.github/**`, `node_modules/**` | Not linted |
| `strict` | `docs/**/*.md`, `.specify/memory/**/*.md`, `README.md`, `CLAUDE.md`, `AGENTS.md` | Every rule is an error |
| `feature` | `specs/**/*.md` | `EG003` is a warning; the other rules are errors |

Files outside every scope are not linted. The guard blocks errors only.

## EG001 history-section

A heading whose whole text names a history section.

Reported: `Changelog`, `Change Log`, `Change History`, `Revision History`,
`Version History`, `Document History`, `History`, `Revisions`, `Amendments`,
`Update Log`, `Updates`, `What's New`, `Release Notes`, `Clarifications`,
`Session YYYY-MM-DD`, `Decision Log`, `Previous Versions`, `Sync Impact Report`,
`Changes since ...`.

Not reported: headings that contain those words as part of a domain name, such as
`Order history`, `Session management` or `Change requests`.

Fix: move decisions to an ADR, release notes to `CHANGELOG.md` and clarification
Q&A to the feature's `clarifications.md`. Keep the resulting statements.

## EG002 revision-marker

| Pattern | Example |
| --- | --- |
| Last-updated line | `Last updated: 2026-01-02`, `**Last Modified**` |
| Dated revision line | `Updated: 2026-01-02 - added MFA` |
| Revision note | `Update: ...`, `> **Edit**: ...`, `Erratum: ...` |
| Inline change tag | `(updated)`, `[new]`, `(changed in v2)` |
| Emphasized change tag at the start of an item or before a colon | `- **NEW**: MFA` |
| Upper-case change label | `NEW: export to CSV` |
| Clarification log entry | `- Q: Which IdP? → A: Okta` |
| Version transition | `v1 → v2`, `Version change: 1.0.0 → 1.1.0` |

Not reported: field names such as `updated_at`, `**Created**: 2026-12-01`,
`**Status**: Draft`, or "the **updated** spec" in running text.

## EG003 time-anchored-language

Wording that describes a document or system relative to another point in time,
following the Google developer documentation style guide on timeless
documentation.

| Category | Examples |
| --- | --- |
| Relative to an earlier state | `now supports`, `currently uses`, `no longer supports`, `used to store`, `previously used`, `formerly`, `originally designed`, `newly added`, `instead of the old` |
| Anchored to a point in time | `as of v2`, `as of this writing`, `at the moment`, `for now` |
| Anticipates a later state | `going forward`, `in a future release`, `future work`, `will eventually`, `not yet implemented` |
| Version history | `deprecated in v3`, `since v2.1`, `in the previous version` |
| Narrates a change | `this requirement was changed`, `renamed from`, `was switched from` |

Not reported, because the words describe the domain rather than the document:
`the currently selected tab`, `the latest messages`, `accounts that are no longer
active`, `the token is used to sign requests`, `if the user does not yet have an
account`, `send in the future`, `the previously selected filter`, `a new account`.

## EG004 struck-text

`~~text~~` keeps obsolete content visible. Delete it; record the reason in an ADR
when it matters.

## EG005 embedded-change-report

An HTML comment containing a Sync Impact Report or a `Version change:` line, as
written by `/speckit.constitution`. The normalize command moves it to
`docs/history/constitution-amendments.md`.

## Suppressions

| Comment | Effect |
| --- | --- |
| `<!-- evergreen-ignore -->` at the end of a line | Skips that line |
| `<!-- evergreen-ignore-next-line -->` on its own line | Skips the next line |
| `<!-- evergreen-ignore-file -->` anywhere | Skips the file |

Project-wide: `allow_patterns` (lines never reported), `rules` (severity per rule)
and `extra_temporal_patterns` (additional `EG003` patterns) in the configuration.
