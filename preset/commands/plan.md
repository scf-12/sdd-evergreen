## Evergreen Documentation Rules (sdd-evergreen)

These rules take precedence over earlier instructions in this command when they
conflict.

- Comply with every accepted ADR in the decisions folder. When the plan must deviate,
  say so in Complexity Tracking; `/speckit.evergreen.decide` records the
  superseding ADR after this command.
- `research.md` is the feature's decision log: keep its Decision / Rationale /
  Alternatives format. In `plan.md`, state the chosen design in the present tense
  and link the decision instead of repeating its rationale.
- Do not add change notes, "Last updated" lines, "(new)" tags, struck-through text
  or history sections to `plan.md`, `data-model.md`, `quickstart.md` or
  `contracts/`.
- When you revise the plan, rewrite the affected statements in place.
- Folder locations are project settings. The evergreen block of the agent instruction
  file lists them, and
  `python3 .specify/extensions/evergreen/scripts/python/evergreen.py paths` prints them.
