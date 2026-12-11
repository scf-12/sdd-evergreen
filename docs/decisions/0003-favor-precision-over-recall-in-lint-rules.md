---
status: accepted
date: 2026-12-11
decision-makers: scf-12
---

# ADR-0003: Favor precision over recall in lint rules

## Context and Problem Statement

The write-time guard blocks the agent on every error. Words such as "now",
"new", "latest" or "no longer" are common in domain language ("the latest
messages", "accounts that are no longer active"). How broad are the patterns?

## Decision Drivers

* A false positive interrupts the agent and erodes trust in the guard.
* A missed phrase is cheap: reviews and the preset's writing rules still cover it.

## Considered Options

* Narrow phrase patterns with domain counterexamples in tests
* Single-word patterns from the Google timeless-documentation word list

## Decision Outcome

Chosen option: "Narrow phrase patterns with domain counterexamples in tests",
because blocking correct domain statements is worse than missing a rare
time-anchored phrase. Feature artifacts report `EG003` as a warning, which never
blocks.

### Consequences

* Good, because the guard rarely blocks correct text.
* Bad, because some time-anchored phrasing passes; projects can add
  `extra_temporal_patterns`.

### Confirmation

`tests/test_lint.py` holds a negative case for every pattern family.
