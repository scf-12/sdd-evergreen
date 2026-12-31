---
status: accepted
date: 2026-12-30
decision-makers: scf-12
---

# ADR-0005: Support other languages with packs and patterns

## Context and Problem Statement

The lint patterns are in English, so documents in another language pass unchecked.
How does a project lint them without losing the precision that ADR-0003 asks for?

## Decision Drivers

* A false positive blocks the agent.
* A project can need a language that nobody maintains here.

## Considered Options

* Opt-in language packs plus `extra_patterns` per rule
* `extra_patterns` only
* Every language enabled by default

## Decision Outcome

Chosen option: "Opt-in language packs plus `extra_patterns` per rule", because a curated pack gives a tested
starting point and the patterns cover everything else. Packs are opt-in because words
cross languages. A phrase that also describes domain behavior ("ya no está activa",
"pasa a ser", "en adelante") stays out of the pack or is narrowed to document wording.

### Consequences

* Good, because Spanish projects need one configuration line.
* Bad, because each pack needs a maintainer who writes the language.

### Confirmation

`tests/test_lint.py` holds positive and negative cases for every pattern family of a
pack.
