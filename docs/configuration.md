# Configuration

Configuration is read from two files in the project, merged over the defaults in
this order:

1. `.specify/extensions/evergreen/evergreen-config.yml` (committed)
2. `.specify/extensions/evergreen/local-config.yml` (machine-local, not committed)

Both files are optional. PyYAML is used when it is importable; otherwise a
built-in parser reads the subset shown here (block mappings, block lists, flow
lists, quoted strings, booleans, integers, comments).

## Keys

| Key | Default | Meaning |
| --- | --- | --- |
| `paths.living_specs` | `docs/specs` | Living specs, one file per capability |
| `paths.decisions` | `docs/decisions` | ADRs |
| `paths.history` | `docs/history` | Append-only logs |
| `paths.changelog` | `CHANGELOG.md` | Keep a Changelog file |
| `paths.features` | `specs` | Spec Kit feature folders |
| `paths.constitution` | `.specify/memory/constitution.md` | Constitution |
| `paths.templates` | `.specify/evergreen/templates` | [Project templates](#project-templates) |
| `language` | `[]` | Language packs enabled in addition to English: a name or a list. Available: `es` |
| `agent_files` | `auto` | Agent instruction files that receive the rules block; `auto` uses `CLAUDE.md` for Claude Code, `.github/copilot-instructions.md` for Copilot, `GEMINI.md` for Gemini and `AGENTS.md` otherwise. Accepts a path or a list |
| `scopes.history` / `scopes.strict` / `scopes.feature` | see [rules.md](rules.md) | Glob lists (`*`, `**`, `?`) relative to the project root |
| `replace_scopes` | `false` | When `true`, scope lists replace the defaults instead of extending them |
| `rules.EG00N` | profile severity | `off`, `warning` or `error`. Quote `"off"` or write `false`; both work |
| `extra_patterns.EG001` | `[]` | Regular expressions that match a whole heading, without `#`, numbering and emphasis |
| `extra_patterns.EG002` / `extra_patterns.EG003` | `[]` | Regular expressions searched in each line |
| `extra_temporal_patterns` | `[]` | Same as `extra_patterns.EG003` |
| `allow_patterns` | `[]` | Regular expressions; matching lines are never reported |
| `status_aliases` | `{}` | ADR status words mapped to `proposed`, `accepted`, `rejected`, `deprecated` or `superseded` |

Patterns ignore case. An invalid regular expression is skipped with a warning.

The default scopes follow `paths`: the history scope covers the decisions folder, the
history folder and the changelog, the strict scope covers the living specs and the
constitution, and the feature scope covers the feature folders. The history scope wins
over strict, and strict wins over feature. `lint` prints a warning when a configured
path ends in the wrong scope, for example with `replace_scopes: true` or with feature
folders under `docs/`.

## Documents in other languages

`language: es` enables the Spanish pack: headings such as `Historial` or
`Aclaraciones`, markers such as `Última actualización: 2026-01-02`, `**NUEVO**:`,
`(actualizado)` or `- P: … → R: …`, time-anchored phrases, and ADR statuses such as
`aceptada` or `propuesta`. `normalize` moves an `Aclaraciones` section like a
`Clarifications` one. [rules.md](rules.md#spanish-pack) lists the patterns.

For another language, or for broader patterns than the pack has, use
`extra_patterns` and `status_aliases`:

```yaml
language: es
extra_patterns:
  EG001:
    - 'bit[áa]cora'
  EG003:
    - '\b(?:ya no|aún no|todavía no)\b'
    - '\bpasan?\s+a\s+ser\b'
status_aliases:
  vigente: accepted
```

Single quotes keep backslashes literal. In double quotes, write `\\b`.

## Project templates

A file in `.specify/evergreen/templates/` (or `paths.templates`) takes precedence over
the extension template of the same name. The folder is outside
`.specify/extensions/evergreen/`, which Spec Kit replaces on every upgrade.

| File | Used for |
| --- | --- |
| `agent-rules.md` | The evergreen block of the agent instruction file |
| `decisions-index.md`, `living-specs-index.md` | Header rows of the index tables. The columns are fixed: ADR, decision, status, date; and capability, summary |
| `decisions-index-empty.md`, `living-specs-index-empty.md` | Text shown when an index has no entries |
| `adr-template.md`, `adr-0000.md` | ADRs created by `adr new` and by the first `scaffold` |
| `living-spec-template.md` | Living specs created by `/speckit.evergreen.archive` |
| `living-specs-readme.md`, `decisions-readme.md`, `history-readme.md`, `changelog.md`, `clarifications-log.md`, `constitution-amendments.md` | Files created once. Edit the created file directly afterwards |

Start from a copy and keep the `{{PLACEHOLDERS}}` and the `evergreen:index` markers:

```bash
mkdir -p .specify/evergreen/templates
cp .specify/extensions/evergreen/templates/agent-rules.md .specify/evergreen/templates/
```

Every template can use the configured paths: `{{LIVING_SPECS}}`, `{{DECISIONS}}`,
`{{HISTORY}}`, `{{CHANGELOG}}`, `{{FEATURES}}` and `{{CONSTITUTION}}`. The index files
are used as they are. `adr new --supersedes` adds its link under
`## More Information`, or at the end of the record when the template has no such
heading. The changelog keeps the Keep a Changelog headings (`Unreleased`, `Added`, …).

## Decision record status

The status comes from the `status` key of the front matter. Without it, the CLI reads
a `- Status: accepted` line (or `Estado`) above the first section, or a `## Status`
section. The index and `context` omit the record's own number from its title
(`# 0003 · Title`). A status that is neither a known word nor an alias is `unknown`: `lint`
reports `EG006`, `index` warns, and `context` lists the record separately.

`evergreen.sh adr migrate` moves status and date from the body to front matter. It
writes the canonical status, also over an alias in the front matter, and keeps the
qualifier as a paragraph below the title: `- Estado: propuesta (se implementa en M4)`
becomes `status: proposed` and "Se implementa en M4". The number of a superseding record
stays in the status (`superseded by ADR-0005`), and an `unknown` status stays as written.
`--dry-run` prints the files it would change.

## Example

```yaml
paths:
  living_specs: docs/capabilities
agent_files:
  - CLAUDE.md
  - AGENTS.md
scopes:
  history:
    - docs/meetings/**
rules:
  EG003: warning
allow_patterns:
  - "^\\| Legacy "
```

## Environment

| Variable | Effect |
| --- | --- |
| `SPECIFY_FEATURE` | Feature folder name used when no `--feature-dir` is given (set by Spec Kit) |
| `EVERGREEN_TODAY` | Date written into ADRs and logs (`YYYY-MM-DD`); used by tests |

The active feature is resolved from `--feature-dir`, then `SPECIFY_FEATURE`, then
`.specify/feature.json`.
