## Evergreen Documentation Rules (sdd-evergreen)

These rules take precedence over earlier instructions in this command when they
conflict.

- Every document you write describes the current state in the present tense.
  When a statement changes, rewrite it in place; never keep the earlier wording
  next to it.
- Do not add change notes, "Last updated" lines, "(new)" or "(changed)" tags,
  struck-through text, version-to-version narration, or sections such as
  Changelog, Revision History or Updates.
- Avoid time-anchored wording ("now supports", "currently", "previously",
  "no longer", "as of", "going forward", "not yet"). State what is true.
- History has dedicated homes: decisions with their rationale go to
  `docs/decisions/` (run `/speckit.evergreen.decide`), user-visible changes go to
  `CHANGELOG.md`, clarification Q&A goes to the feature's `clarifications.md`,
  and amendment reports go to `docs/history/`.
- Current behavior per capability is in `docs/specs/`. Build on it; do not copy it.
