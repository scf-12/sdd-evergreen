# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.2.0] - 2026-12-30

### Added

- `install.sh --yes` confirms the release download, so the installer runs without a
  terminal. `--uninstall`, `--no-gitignore` and the `EVERGREEN_RELEASE_BASE_URL`
  variable are also available.
- `language: es` adds Spanish lint patterns and ADR status words.
- `extra_patterns` adds project patterns to `EG001`, `EG002` and `EG003`.
- Project templates in `.specify/evergreen/templates/` override the extension's,
  including the block in the agent instruction file and the index headers.
- `status_aliases` maps ADR status words, and `adr migrate` moves the metadata in ADR
  bodies to front matter.
- `EG006` warns about decision records without a recognized status; `context` and
  `index` report them too.
- `repair-skills` restores the `--no-model-invocation` flag of the core skills after a
  Spec Kit preset change. The installer runs it.
- `paths` prints the configured project folders.
- The installer adds the machine-local files to `.gitignore`.

### Changed

- The default lint scopes follow the configured `paths`.
- Command and preset instructions use the configured folders.
- ADR file names can contain any character after the number, and generated names
  transliterate accents.
- Merging a new version to `main` publishes its tag and release.

### Fixed

- `curl … | bash` reads the confirmation prompt from the terminal.
- `context` lists decision records with an unrecognized status; they were omitted
  without notice.
- The constitution amendment log uses the Last Amended or Ratified date.
- Accented characters in double-quoted configuration values are read correctly
  without PyYAML.
- An invalid regular expression in the configuration is skipped with a warning.

## [0.1.0] - 2026-12-11

### Added

- Spec Kit extension `evergreen` with the commands `context`, `normalize`, `decide`,
  `archive`, `lint` and `guard`, and mandatory hooks on constitution, specify,
  clarify, plan, tasks and implement.
- Write-time guard through the `post_tool_use` runtime event (Claude Code
  `PostToolUse` on `Edit|Write|MultiEdit`).
- Lint rules `EG001` to `EG005` with strict and feature profiles, suppressions and
  configuration.
- Living specs in `docs/specs/`, MADR decision records in `docs/decisions/`,
  Keep a Changelog `CHANGELOG.md`, clarification logs and constitution amendment
  logs.
- Spec Kit preset `evergreen-writing` that appends evergreen rules to the core
  commands and an Evergreen Documentation principle to the constitution template.
- Installer `scripts/install.sh` and release packaging `scripts/package.py`.

[Unreleased]: https://github.com/scf-12/sdd-evergreen/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/scf-12/sdd-evergreen/releases/tag/v0.2.0
[0.1.0]: https://github.com/scf-12/sdd-evergreen/tree/ec123d445d3d0e72571c89b4a86660e9b4d870b4
