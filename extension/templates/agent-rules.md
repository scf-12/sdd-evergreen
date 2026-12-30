## Evergreen documentation (sdd-evergreen)

Documents describe the current state only. When something changes, rewrite the
affected statements in place, in the present tense.

- Never add change notes, "updated on" lines, struck-through text, version-to-version
  narration or history sections to specs, plans, tasks, the constitution or this file.
- Record the reasoning behind a significant decision as an ADR in `{{DECISIONS}}/`.
- Record user-visible changes in `{{CHANGELOG}}` under `[Unreleased]`.
- Record clarification Q&A in `{{FEATURES}}/<feature>/clarifications.md`.
- Constitution amendment reports live in `{{HISTORY}}/`.
- Current behavior per capability lives in `{{LIVING_SPECS}}/`; read it before
  specifying or planning.
- `evergreen.sh lint` reports violations; fix them before finishing a task.
