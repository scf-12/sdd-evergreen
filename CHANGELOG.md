# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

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

[Unreleased]: https://github.com/scf-12/sdd-evergreen/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/scf-12/sdd-evergreen/releases/tag/v0.1.0
