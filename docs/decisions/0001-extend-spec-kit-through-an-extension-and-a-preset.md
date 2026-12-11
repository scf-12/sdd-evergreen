---
status: accepted
date: 2026-12-11
decision-makers: scf-12
---

# ADR-0001: Extend Spec Kit through an extension and a preset

## Context and Problem Statement

Evergreen documentation has to apply to every Spec Kit command (constitution,
specify, clarify, plan, tasks, implement) in every new project, and survive Spec
Kit upgrades. Which integration mechanism delivers that?

## Decision Drivers

* Reuse across projects with versioned upgrades.
* No divergence from upstream Spec Kit command text.
* Deterministic enforcement where possible.

## Considered Options

* A Spec Kit extension plus a preset
* A forked set of Spec Kit command templates
* A standalone agent skill
* A GitHub template repository

## Decision Outcome

Chosen option: "A Spec Kit extension plus a preset", because the extension adds
lifecycle hooks, commands and a runtime event on public APIs, and the preset's
`append` strategy adds rules to core commands without copying them.

### Consequences

* Good, because core commands upgrade independently of this project.
* Good, because one install command applies everything to a project.
* Bad, because two packages must be released with matching versions.

### Confirmation

`tests/test_speckit_integration.py` installs both packages into a project created
by the real Spec Kit CLI and checks hooks, skills, composed commands and the guard.

## Pros and Cons of the Options

### A forked set of Spec Kit command templates

* Good, because full control over wording.
* Bad, because every upstream change needs a manual merge.

### A standalone agent skill

* Good, because simple to distribute.
* Bad, because it is not tied to the Spec Kit lifecycle and depends on the agent
  choosing to load it.

### A GitHub template repository

* Good, because projects start preconfigured.
* Bad, because copies diverge and improvements do not reach existing projects.
