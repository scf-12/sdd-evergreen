---
description: "Move generated history out of evergreen documents and fix remaining violations"
scripts:
  sh: scripts/bash/evergreen.sh normalize
  ps: scripts/powershell/evergreen.ps1 normalize
  py: scripts/python/evergreen.py normalize
---

# Evergreen Normalize

Keep the active feature's artifacts, the constitution and the living specs
evergreen after a Spec Kit command writes them.

## User Input

```text
$ARGUMENTS
```

If the user input names a feature directory, append `--feature-dir <dir>` to the
script invocation.

## Steps

1. Run `{SCRIPT}` from the repository root. The script:
   - moves the `## Clarifications` section of `spec.md` into the feature's
     `clarifications.md` log (the answers stay applied in the spec body);
   - moves the Sync Impact Report comment out of the constitution into
     `constitution-amendments.md` in the project's history folder;
   - lints the feature folder, the constitution and the living specs, and prints
     every finding with its rule and line.
2. For each finding with severity `error`, rewrite the reported line in place so
   that it states the current state in the present tense:
   - Delete change notes, dated update markers, struck-through text and
     version-to-version narration; keep only the resulting statement.
   - If the removed text carried a reason that matters, record it with
     `/speckit.evergreen.decide` (decision) or as an entry in the
     changelog that the script prints (user-visible change). Do not move it into another evergreen document.
   - Do not change the meaning of requirements while rewording.
3. For findings with severity `warning`, rewrite the sentence when a timeless
   phrasing is equally precise. Otherwise leave it.
4. Run `{SCRIPT}` again. Repeat steps 2 and 3 at most twice. If errors remain,
   list them for the user instead of looping.
5. Report in at most five lines: the actions the script took, the number of
   lines you rewrote, and any remaining findings.
