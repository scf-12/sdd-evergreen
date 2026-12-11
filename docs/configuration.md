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
| `agent_files` | `auto` | Agent instruction files that receive the rules block; `auto` uses `CLAUDE.md` for Claude Code, `.github/copilot-instructions.md` for Copilot, `GEMINI.md` for Gemini and `AGENTS.md` otherwise. Accepts a path or a list |
| `scopes.history` / `scopes.strict` / `scopes.feature` | see [rules.md](rules.md) | Glob lists (`*`, `**`, `?`) relative to the project root |
| `replace_scopes` | `false` | When `true`, scope lists replace the defaults instead of extending them |
| `rules.EG00N` | profile severity | `off`, `warning` or `error`. Quote `"off"` or write `false`; both work |
| `extra_temporal_patterns` | `[]` | Regular expressions reported as `EG003` |
| `allow_patterns` | `[]` | Regular expressions; matching lines are never reported |

When you change `paths`, align the scope globs: `scopes.history` must cover the
decisions and history folders, and `scopes.strict` must cover the living specs.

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
  strict:
    - docs/capabilities/**/*.md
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
