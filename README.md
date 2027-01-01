# sdd-evergreen

[![CI](https://github.com/scf-12/sdd-evergreen/actions/workflows/ci.yml/badge.svg)](https://github.com/scf-12/sdd-evergreen/actions/workflows/ci.yml)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)

Evergreen documentation for Spec-Driven Development with
[GitHub Spec Kit](https://github.com/github/spec-kit).

Specs, plans, task lists, the constitution and the coding agent's instruction
files describe the current state only. History (change notes, clarification
logs, amendment reports, the reasoning behind decisions) lives in dedicated
artifacts. The coding agent loads less obsolete context, readers get one
unambiguous statement of what is true, and the reasoning stays discoverable.

sdd-evergreen ships as two Spec Kit packages:

| Package | Spec Kit type | What it does |
| --- | --- | --- |
| `evergreen` | Extension | Commands, lifecycle hooks, a write-time guard for the coding agent, and a dependency-free lint CLI |
| `evergreen-writing` | Preset | Appends evergreen writing rules to the core `/speckit.*` commands and adds an Evergreen Documentation principle to the constitution template |

> Spec Kit is a project of GitHub. sdd-evergreen is an independent community
> project that integrates with it through the public extension and preset APIs.

## How it works

The separation follows established practice: documentation in the timeless style
of the Google developer documentation style guide, decisions as Architecture
Decision Records (Michael Nygard, [MADR](https://adr.github.io/madr/)), release
notes in [Keep a Changelog](https://keepachangelog.com/) format, and living
specs that hold the current truth while feature folders hold the change record
(the model popularized by [OpenSpec](https://github.com/Fission-AI/OpenSpec)).

| Artifact | Role | Mutability |
| --- | --- | --- |
| `docs/specs/<capability>.md` | Living specs: how the system behaves, per capability | Rewritten in place |
| `.specify/memory/constitution.md` | Principles in force | Rewritten in place |
| `CLAUDE.md` / `AGENTS.md` | Agent instructions (evergreen block managed by the extension) | Rewritten in place |
| `specs/NNN-feature/` | Change record of one feature: spec, plan, tasks, contracts | Evergreen while in progress, frozen after archive |
| `specs/NNN-feature/clarifications.md` | Q&A log of `/speckit.clarify` sessions | Append-only |
| `specs/NNN-feature/research.md` | Decision log of the plan (Spec Kit format) | Append-only |
| `docs/decisions/NNNN-title.md` | ADRs in MADR format | Immutable once accepted; superseded by new ADRs |
| `CHANGELOG.md` | User-visible changes per release | Append-only |
| `docs/history/` | Constitution amendment reports | Append-only |

### Lifecycle hooks

Every hook is mandatory (`optional: false`), so Spec Kit runs it as part of the
command.

| Spec Kit command | Hook | Effect |
| --- | --- | --- |
| `/speckit.constitution` | after: `normalize` | Moves the Sync Impact Report to `docs/history/constitution-amendments.md`, lints the constitution, creates the evergreen layout on first run |
| `/speckit.specify` | before: `context` | Loads the living specs and ADRs in force that the feature touches |
| `/speckit.specify` | after: `normalize` | Lints the specification and rewrites violations |
| `/speckit.clarify` | after: `normalize` | Moves the `## Clarifications` section into `clarifications.md`; the answers stay applied in the spec |
| `/speckit.plan` | before: `context` | Loads the ADRs in force so the plan complies or proposes a superseding ADR |
| `/speckit.plan` | after: `decide`, `normalize` | Records significant decisions from `research.md` as proposed ADRs, then lints the plan artifacts |
| `/speckit.tasks` | after: `normalize` | Lints the task list |
| `/speckit.implement` | after: `archive` | Folds the feature into the living specs, accepts its ADRs, adds changelog entries, marks the feature archived |

### Write-time guard

The extension declares a `post_tool_use` runtime event. Spec Kit translates it
into the coding agent's native hook; for Claude Code that is a `PostToolUse` hook
on `Edit|Write|MultiEdit` in `.claude/settings.json`. After each file write the
guard lints the file. When an evergreen document breaks a rule, the hook exits
with status 2 and the agent receives the findings, so it rewrites the lines
before it continues. Clarification logs, ADRs, `research.md` and the changelog
are exempt.

### Lint rules

| Rule | Name | Example |
| --- | --- | --- |
| `EG001` | History section | `## Changelog`, `## Revision History`, `## Clarifications`, `### Session 2026-12-02` |
| `EG002` | Revision marker | `Last updated: 2026-01-02`, `(changed in v2)`, `- **NEW**: ...`, `- Q: ... → A: ...` |
| `EG003` | Time-anchored language | `now supports`, `previously used`, `as of v2`, `no longer supports`, `not yet implemented` |
| `EG004` | Struck-through text | `~~Passwords expire every 30 days.~~` |
| `EG005` | Embedded change report | `<!-- Sync Impact Report ... -->` |
| `EG006` | Decision record without a recognized status (warning) | `status: under discussion` |

Living specs, the constitution, `docs/**`, `README.md` and agent instruction
files use the strict profile: every rule is an error. Feature artifacts use the
feature profile: `EG003` is a warning. Patterns favor precision; domain wording
such as "the currently selected tab" or "accounts that are no longer active" is
not reported. See [docs/rules.md](docs/rules.md) for the full rule reference and
suppression comments.

The built-in patterns are in English. `language: es` adds a Spanish pack, and
`extra_patterns` adds patterns for any other language. See
[docs/configuration.md](docs/configuration.md#documents-in-other-languages).

## Requirements

- Spec Kit `>=1.4.0,<2.0.0` (CI runs the end-to-end tests with 1.4.0, 1.5.0 and
  1.5.1)
- Python 3.9 or newer on `PATH` (`python3` or `python`); the CLI uses the
  standard library only
- Bash (macOS, Linux, WSL, Git Bash) or PowerShell
- A Spec Kit integration with runtime events for the write-time guard (Claude
  Code, Codex, Copilot, Cursor, Gemini, Qwen and others). The lifecycle hooks
  work with every integration.

## Installation

Start from a Spec Kit project (greenfield):

```bash
uv tool install specify-cli --from git+https://github.com/github/spec-kit.git@v1.5.0
specify init my-app --integration claude
cd my-app
```

Install sdd-evergreen with the installer:

```bash
curl -fsSL https://raw.githubusercontent.com/scf-12/sdd-evergreen/main/scripts/install.sh | bash
```

Spec Kit asks for confirmation before it installs an extension from a URL. The
installer reads the answer from the terminal and exits with a non-zero status when the
answer is "no". Without a terminal (CI, containers, coding agents), pass `--yes` to
confirm the download explicitly:

```bash
curl -fsSL https://raw.githubusercontent.com/scf-12/sdd-evergreen/main/scripts/install.sh | bash -s -- --yes
```

`install.sh --help` lists every option. Or use the Spec Kit CLI directly (Windows
PowerShell included):

```bash
specify extension add --from https://github.com/scf-12/sdd-evergreen/releases/download/v0.2.1/sdd-evergreen-extension-0.2.1.zip
specify preset add --from https://github.com/scf-12/sdd-evergreen/releases/download/v0.2.1/sdd-evergreen-preset-0.2.1.zip
bash .specify/extensions/evergreen/scripts/bash/evergreen.sh repair-skills   # see --no-model-invocation below
bash .specify/extensions/evergreen/scripts/bash/evergreen.sh scaffold
# PowerShell: .specify/extensions/evergreen/scripts/powershell/evergreen.ps1 <command>
```

Commit the result. The installer and the first hook run create:

```text
docs/
├── specs/README.md          # living-spec index
├── decisions/README.md      # ADR index
├── decisions/0000-keep-documentation-evergreen-and-record-history-separately.md
└── history/README.md
CHANGELOG.md
CLAUDE.md                    # evergreen rules block between <!-- EVERGREEN START/END -->
.claude/settings.json        # PostToolUse guard (written by Spec Kit)
```

The installer adds the machine-local files to `.gitignore` (`--no-gitignore` skips
this). Commit the rest of `.specify/`:

```gitignore
# Spec Kit download cache
.specify/extensions/.cache/
# Spec Kit configuration backups
.specify/extensions/.backup/
# Render cache of --local and --ref installations
.specify/extensions/evergreen/.specify-dev/
# Machine-local configuration
.specify/extensions/evergreen/local-config.yml
```

### Projects with `--no-model-invocation`

`specify init --integration-options="--no-model-invocation"` marks the core skills
with `disable-model-invocation: true`. Spec Kit resets that flag to `false` on the
skills it composes during `specify preset add` and `specify preset remove`. The
installer sets it again from the option recorded in `.specify/integration.json`. After
a manual `specify preset` command, run:

```bash
bash .specify/extensions/evergreen/scripts/bash/evergreen.sh repair-skills
```

The flag reset is a Spec Kit limitation, described in
[github/spec-kit#6030](https://github.com/github/spec-kit/issues/6030). Spec Kit also
renders composed skills in another format than `specify init`, and `repair-skills`
leaves these differences as they are:

- `metadata.source: preset:evergreen-writing` and the preset's `metadata.version`. Spec
  Kit uses the source to find the skills it restores on removal, so leave it in place.
- YAML values without double quotes.
- A `# Speckit <Name> Skill` title line above the instructions.

The extension's own skills keep `disable-model-invocation: false`, because the mandatory
hooks need the agent to invoke them. To leave the core skills untouched, install with
`--no-preset`; the hooks and the guard work without the preset.

### Other sources

To install from a git branch, tag or commit instead of a release, or from a
local checkout:

```bash
curl -fsSL https://raw.githubusercontent.com/scf-12/sdd-evergreen/main/scripts/install.sh | bash -s -- --ref main
bash /path/to/sdd-evergreen/scripts/install.sh --local /path/to/sdd-evergreen
```

## Usage

Run the Spec Kit workflow as usual: `/speckit.constitution`, `/speckit.specify`,
`/speckit.clarify`, `/speckit.plan`, `/speckit.tasks`, `/speckit.implement`. The
hooks do the separation. The extension also adds these commands:

| Command | Use it to |
| --- | --- |
| `/speckit.evergreen.lint [paths] [fix]` | Check documents; with "fix" in the input, the agent rewrites the findings |
| `/speckit.evergreen.decide <decision>` | Record an ad-hoc decision as an ADR |
| `/speckit.evergreen.archive [--feature-dir specs/NNN-x] [--force]` | Fold a feature into the living specs when `after_implement` was skipped or tasks were completed later |
| `/speckit.evergreen.context` | Print the living specs and the ADRs in force |
| `/speckit.evergreen.normalize` | Run the normalization by hand |

The CLI behind them runs without an agent, for example in CI:

```bash
EG=.specify/extensions/evergreen/scripts/bash/evergreen.sh
$EG lint                                  # exit 1 on errors
$EG lint --format json docs/specs
$EG adr new "Use PostgreSQL for persistence" --status proposed
$EG adr new "Use DynamoDB for persistence" --supersedes 1
$EG adr status 2 accepted
$EG adr migrate --dry-run                  # body metadata to front matter
$EG changelog Added "Export orders as CSV"
$EG context --json
$EG index
$EG paths
```

A CI step that keeps the repository evergreen:

```yaml
- name: Evergreen lint
  run: python3 .specify/extensions/evergreen/scripts/python/evergreen.py lint
```

## Configuration

The installer creates `.specify/extensions/evergreen/evergreen-config.yml` with
every option commented out. Machine-local overrides go in `local-config.yml` in
the same folder. See [docs/configuration.md](docs/configuration.md).

```yaml
paths:
  living_specs: docs/specs
scopes:
  history:
    - docs/meetings/**
language: es          # Spanish lint patterns and ADR statuses
rules:
  EG003: warning
```

## Upgrading and removal

```bash
curl -fsSL https://raw.githubusercontent.com/scf-12/sdd-evergreen/main/scripts/install.sh | bash -s -- --yes --version 0.2.1
curl -fsSL https://raw.githubusercontent.com/scf-12/sdd-evergreen/main/scripts/install.sh | bash -s -- --uninstall
```

Upgrades keep `evergreen-config.yml`, `local-config.yml` and the project templates in
`.specify/evergreen/templates/`. Removal keeps the documents and `CHANGELOG.md`.

`--uninstall` runs these steps, which also work by hand:

```bash
specify preset remove evergreen-writing
bash .specify/extensions/evergreen/scripts/bash/evergreen.sh repair-skills
specify extension remove evergreen
```

Spec Kit regenerates the core skills when it removes a preset. `repair-skills` sets
`disable-model-invocation` again and deletes any evergreen rules left in them. The
result has the original instructions and flags, with different YAML quoting and an
added title line. For byte-identical files, use one of these:

- `git checkout <commit> -- .claude/skills`, with a commit from before the installation.
- `specify integration upgrade claude --force`. It also overwrites customized files in
  `.specify/templates/` and `.specify/scripts/`, so commit them first.

## Development

```bash
git clone https://github.com/scf-12/sdd-evergreen && cd sdd-evergreen
python3 -m pip install pytest pyyaml ruff
python3 -m pytest                  # unit tests
uv tool install specify-cli --from git+https://github.com/github/spec-kit.git@v1.5.0
python3 -m pytest                  # unit and Spec Kit end-to-end tests
ruff check . && ruff format --check .
python3 scripts/package.py         # builds dist/*.zip
```

- [docs/architecture.md](docs/architecture.md): components and data flow
- [docs/rules.md](docs/rules.md): rule reference
- [docs/configuration.md](docs/configuration.md): configuration reference
- [docs/decisions/](docs/decisions/): design decisions of this project
- [CONTRIBUTING.md](CONTRIBUTING.md): contribution and release process

## License

Apache License 2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE). Redistributions
and derivative works must keep the NOTICE file, which credits this project.
