---
status: accepted
date: 2026-12-11
decision-makers: scf-12
---

# ADR-0002: Implement the CLI with the Python standard library

## Context and Problem Statement

The lint and normalization logic runs inside coding-agent hooks on macOS, Linux
and Windows, in projects with any technology stack. Which runtime and
dependencies does it use?

## Decision Drivers

* Spec Kit's event dispatcher is Python and runs scripts with its interpreter.
* No package installation inside user projects.
* Hook latency on every file write.

## Considered Options

* Python 3.9+, standard library only
* Python with PyYAML and a Markdown parser
* Node.js
* Bash and PowerShell implementations

## Decision Outcome

Chosen option: "Python 3.9+, standard library only", because Spec Kit already
requires Python, the dispatcher can run the script with its own interpreter, and
nothing needs to be installed in the project.

### Consequences

* Good, because installation is a file copy and startup is fast.
* Bad, because Markdown and YAML handling are line-based subsets instead of full
  parsers. PyYAML is used when it is importable.

### Confirmation

CI runs the unit tests on Python 3.9 and 3.13 on Linux, macOS and Windows.
