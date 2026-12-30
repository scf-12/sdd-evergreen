---
description: "Fold an implemented feature into the living specs, accept its ADRs and update the changelog"
scripts:
  sh: scripts/bash/evergreen.sh feature
  ps: scripts/powershell/evergreen.ps1 feature
  py: scripts/python/evergreen.py feature
---

# Evergreen Archive

After implementation, the feature folder becomes a change record and the
living specs are updated to describe the system as it now is.

## User Input

```text
$ARGUMENTS
```

If the user input names a feature directory, append `--feature-dir <dir>` to every
CLI call. If it contains `--force`, archive even when the feature is already
archived.

## The evergreen CLI

Run it from the repository root as
`.specify/extensions/evergreen/scripts/bash/evergreen.sh <args>`
(PowerShell: `.specify/extensions/evergreen/scripts/powershell/evergreen.ps1 <args>`).

The CLI prints the project's folders as JSON. In the steps below, `paths.<key>` and
`templates.<key>` are values of that JSON.

## Steps

1. Run `{SCRIPT}` and parse the JSON.
   - If `archived` is set and `--force` was not given, report that the feature is
     already archived and stop.
   - If `tasks.done` is lower than `tasks.total`, list the open tasks and stop:
     only implemented behavior goes into the living specs. The user can run this
     command again when the tasks are complete.
2. Read the feature's `spec.md`, `plan.md`, `data-model.md` and `contracts/`, and
   the living specs listed in the JSON.
3. Map the feature to capabilities. Prefer existing living specs; create a new
   capability only when no existing one fits. A feature can touch several.
4. For each capability, update `<paths.living_specs>/<capability>.md` in place, or
   create it from the template at `templates.living_spec`:
   - Write requirements and scenarios as the current behavior, in the present
     tense, in the language of the existing living specs, using MUST / SHOULD / MAY.
     Keep requirement IDs stable (`<PREFIX>-NNN`); give new requirements the next
     free number.
   - Rewrite modified requirements in place. Delete removed behavior.
   - Fill the `capability` and `summary` front matter.
   - List the ADRs in force under Governing Decisions.
   - Do not mention the feature number, dates, "added", "changed" or earlier
     behavior. Provenance lives in git and in the feature folder.
5. If the feature contradicts an existing requirement that its spec does not
   explicitly change, ask the user which statement is correct (at most three
   questions) before rewriting that requirement.
6. For each `proposed` ADR whose More Information links this feature, run
   `adr status <number> accepted`. If the implementation abandoned the decision,
   run `adr status <number> rejected` instead.
7. For each user-visible change, run
   `changelog <Added|Changed|Deprecated|Removed|Fixed|Security> "<entry>"`.
   Write entries for users of the system, one line each, without internal task
   IDs.
8. Run `index`, then `lint <paths.living_specs>`. Fix every error and rerun
   until it reports zero errors.
9. Run `mark-archived --capabilities <slug,slug>`.
10. Report: the living specs created or updated, the ADRs accepted or rejected,
    and the changelog entries added.
