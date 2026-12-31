---
description: "Lint the project's documents against the evergreen rules"
scripts:
  sh: scripts/bash/evergreen.sh lint
  ps: scripts/powershell/evergreen.ps1 lint
  py: scripts/python/evergreen.py lint
---

# Evergreen Lint

## User Input

```text
$ARGUMENTS
```

## Steps

1. Run `{SCRIPT}` from the repository root, appending any paths from the user
   input. Without paths it checks every document in scope: living specs, the
   constitution, agent instruction files and feature artifacts.
2. Summarize the findings per file and rule. Rule reference:
   - `EG001` history section (Changelog, Revision History, Clarifications, ...)
   - `EG002` revision marker ("Last updated:", "(changed)", "Q: ... → A: ...")
   - `EG003` time-anchored language ("now supports", "previously", "as of")
   - `EG004` struck-through text
   - `EG005` embedded change report (Sync Impact Report)
   - `EG006` decision record without a recognized status
   The project configuration can add patterns in other languages.
3. If the user input asks for fixes, rewrite each reported line in place as a
   current-state statement, then run `{SCRIPT}` again to confirm.
