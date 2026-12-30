---
description: "Record significant decisions from the plan (or the user input) as MADR decision records"
scripts:
  sh: scripts/bash/evergreen.sh feature
  ps: scripts/powershell/evergreen.ps1 feature
  py: scripts/python/evergreen.py feature
---

# Evergreen Decide

Turn architecturally significant decisions into ADRs in the project's decisions
folder (`paths.decisions` in the JSON of step 1), so the reasoning
lives in an immutable record instead of inside specs and plans.

## User Input

```text
$ARGUMENTS
```

If the user input describes a decision, record that decision (steps 4 to 7) and
skip the plan scan.

## The evergreen CLI

Run it from the repository root as
`.specify/extensions/evergreen/scripts/bash/evergreen.sh <args>`
(PowerShell: `.specify/extensions/evergreen/scripts/powershell/evergreen.ps1 <args>`).

## Steps

1. Run `{SCRIPT}`. It prints JSON with the active feature directory, its
   artifacts and every existing ADR with its status.
2. Read the feature's `research.md` (each `Decision / Rationale / Alternatives`
   entry) and the Technical Context and Complexity Tracking sections of
   `plan.md`.
3. Keep only architecturally significant decisions. A decision is significant
   when at least one applies:
   - it is expensive to reverse (data store, language, framework, protocol,
     deployment model, vendor);
   - it shapes structure, an external interface or a data model;
   - it sets a quality attribute (security, performance, availability, cost);
   - it constrains future features or deviates from the constitution.
   Library-internal choices, naming and task ordering are not significant.
4. Check the existing ADRs. When an ADR has the status `unknown`, read it and treat
   it as possibly accepted. If an accepted ADR already covers the decision, do not
   duplicate it: reference it. If the decision contradicts an accepted ADR, the
   new ADR supersedes it: pass `--supersedes <number>` and tell the user.
5. For each significant decision, run the CLI with
   `adr new "<Decision title>" --status proposed` (add `--supersedes <n>` when
   applicable). It prints the path of the new record.
6. Fill the new record from the research: Context and Problem Statement, Decision
   Drivers, Considered Options, Decision Outcome, Consequences and Confirmation.
   In More Information, link the feature folder. Keep the front matter.
7. In `research.md`, append `Recorded as ADR-NNNN.` to the matching entry. In
   `plan.md`, link the ADR where the decision is applied instead of repeating its
   rationale.
8. Report the ADRs you created or referenced, one line each. Proposed ADRs become
   accepted when `/speckit.evergreen.archive` runs after implementation.
