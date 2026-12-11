---
status: accepted
date: 2026-12-11
decision-makers: scf-12
---

# ADR-0004: License under Apache 2.0 with a NOTICE file

## Context and Problem Statement

The project is open source and its author requires that redistributions,
including commercial ones, credit the project. Which license provides that
while staying an OSI-approved open-source license compatible with Spec Kit (MIT)?

## Decision Drivers

* OSI-approved, permissive, usable commercially.
* Attribution that propagates to derivative works.
* Patent grant.

## Considered Options

* Apache License 2.0 with a NOTICE file
* MIT License
* A custom attribution clause or a non-OSI license

## Decision Outcome

Chosen option: "Apache License 2.0 with a NOTICE file", because Section 4(d)
requires every redistribution and derivative work to carry the NOTICE file's
attribution, and the license includes a patent grant.

### Consequences

* Good, because attribution travels with copies and derivatives.
* Bad, because no open-source license can require credit for private use without
  redistribution; that would make the license non-free.

### Confirmation

`LICENSE`, `NOTICE` and SPDX headers in source files; the release archives include
both files.
