---
description: "Load the living specs and decisions in force before specifying or planning"
scripts:
  sh: scripts/bash/evergreen.sh context
  ps: scripts/powershell/evergreen.ps1 context
  py: scripts/python/evergreen.py context
---

# Evergreen Context

Load the current source of truth (living specs and decisions in force) so the
next Spec Kit step builds on what the system does today, not on history.

## User Input

```text
$ARGUMENTS
```

## Steps

1. Run `{SCRIPT}` from the repository root. It creates the evergreen layout if it
   is missing and prints the living specs and the ADRs in force.
2. Compare the capability names and summaries with the feature being specified
   or planned (the user input above, or the active feature's `spec.md`). Read only
   the living specs that the feature touches and the ADRs in force that constrain
   it.
3. Do not read the changelog, the amendment logs, the `clarifications.md` files (the
   script prints their locations) or superseded ADRs for this purpose. They
   are history, not requirements.
4. Treat what you read as binding context:
   - A specification states its behavior relative to the living specs: which
     capabilities it adds and which existing requirements it modifies or removes.
   - A plan complies with every accepted ADR. When it cannot, it says so
     explicitly so that `/speckit.evergreen.decide` records a superseding ADR.
5. Print a summary of at most eight lines: the living specs and ADRs you loaded,
   or "No living specs or decisions apply". Then continue with the calling
   command.
