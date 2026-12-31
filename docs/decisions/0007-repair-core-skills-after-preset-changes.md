---
status: accepted
date: 2026-12-30
decision-makers: scf-12
---

# ADR-0007: Repair core skills after preset changes

## Context and Problem Statement

Spec Kit renders core skills without the project's `--no-model-invocation` option during
`specify preset add` and `specify preset remove`. The preset thus makes skills invocable
by the model that the project reserved for the user. How does the project keep its setting?

## Decision Drivers

* Customized files in `.specify/` must survive.
* The fix belongs in Spec Kit; the workaround must be harmless once it lands there.

## Considered Options

* A `repair-skills` command that the installer runs
* `specify integration upgrade --force` after each preset change
* Document the limitation only

## Decision Outcome

Chosen option: "A `repair-skills` command that the installer runs", because it changes one front matter line in
the core skills. `specify integration upgrade --force` restores the flag as well, but it
overwrites customized files in `.specify/templates/` and `.specify/scripts/`.

### Consequences

* Good, because it is idempotent and does nothing when the flag is right.
* Bad, because a manual `specify preset` command needs a manual `repair-skills`.

### Confirmation

The end-to-end tests initialize a project with `--no-model-invocation`, install, and
uninstall.
