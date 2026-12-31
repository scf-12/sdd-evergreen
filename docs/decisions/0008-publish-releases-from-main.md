---
status: accepted
date: 2026-12-30
decision-makers: scf-12
---

# ADR-0008: Publish releases from main

## Context and Problem Statement

`scripts/install.sh` on `main` pins a version, and the documented installation downloads
it from a GitHub release. A pinned version without a release breaks every installation.
How do both stay in step?

## Decision Drivers

* The README installs with the script from `main`.
* A forgotten manual step is invisible until a user hits a 404.

## Considered Options

* The release workflow publishes any version on `main` that has no release
* A maintainer pushes a tag after each merge

## Decision Outcome

Chosen option: "The release workflow publishes any version on `main` that has no release", because the merge
that pins a version is also the event that publishes it.

### Consequences

* Good, because a version bump needs no second step.
* Bad, because merging a version bump publishes at once; the pull request is the last review.

### Confirmation

The workflow compares the version in `scripts/install.sh` with the published releases and
runs `scripts/check_versions.py`.
