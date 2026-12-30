---
status: accepted
date: 2026-12-30
decision-makers: scf-12
---

# ADR-0006: Read project templates from outside the extension folder

## Context and Problem Statement

The managed block, the index headers and the scaffolded files are in English and are
regenerated, so a project cannot translate them in place. Where do its own versions live?

## Decision Drivers

* `specify extension add --force` replaces the extension folder and keeps only configuration files.
* Every generated text needs the same mechanism.

## Considered Options

* A project folder, `.specify/evergreen/templates/`, that overrides by file name
* A `templates-override/` folder inside the extension folder
* Text keys in `evergreen-config.yml`

## Decision Outcome

Chosen option: "A project folder, `.specify/evergreen/templates/`, that overrides by file name", because it survives
upgrades, while Spec Kit deletes a folder inside the extension. Whole files are easier to
translate than keys, and unchanged files keep following the extension.

### Consequences

* Good, because the index headers and the agent block use the same rule as the ADR template.
* Bad, because an overridden template does not receive later improvements.

### Confirmation

`tests/test_workflow.py` covers the overrides and `tests/test_speckit_integration.py`
the upgrade.
