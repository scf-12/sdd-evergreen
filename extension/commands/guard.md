---
description: "Runtime hook: block writes that put history into an evergreen document"
scripts:
  py: scripts/python/evergreen.py guard
---

# Evergreen Guard

This command backs the coding agent's post-tool-use hook. Spec Kit runs its script
directly after every file write and passes the hook payload on standard input.
The Python variant is the only one declared, so the hook runs under the same
interpreter as Spec Kit's event dispatcher on every platform.
When the written file is an evergreen document with rule violations, the script
exits with status 2 and the agent receives the findings.

To check files by hand, use `/speckit.evergreen.lint`.
