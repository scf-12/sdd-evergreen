<!-- sdd-evergreen: place this principle under Core Principles and renumber the principles. -->
### Evergreen Documentation (NON-NEGOTIABLE)

Specifications, plans, task lists, living specs in `docs/specs/`, this constitution
and the coding agent's instruction files MUST describe the current state in the
present tense. Changes MUST be made by rewriting statements in place. History MUST
NOT be embedded in these documents: architecturally significant decisions MUST be
recorded as ADRs in `docs/decisions/`, user-visible changes in `CHANGELOG.md`,
clarification Q&A in the feature's `clarifications.md`, and amendment reports in
`docs/history/`. Rationale: every loaded document stays accurate and small, and
history stays in artifacts built to hold it.
