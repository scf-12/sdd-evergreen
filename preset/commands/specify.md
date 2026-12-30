## Evergreen Documentation Rules (sdd-evergreen)

These rules take precedence over earlier instructions in this command when they
conflict.

- Write the specification in the present tense as the behavior the feature
  delivers. Do not narrate how the system behaved before.
- When the feature changes behavior described in the living specs, name the affected
  capability and requirement IDs in the Requirements section and state the
  resulting behavior. The living spec is updated by `/speckit.evergreen.archive`
  after implementation; do not edit it here.
- Do not add change notes, "Last updated" lines, "(new)" tags, struck-through text
  or history sections.
- Folder locations are project settings. The evergreen block of the agent instruction
  file lists them, and
  `python3 .specify/extensions/evergreen/scripts/python/evergreen.py paths` prints them.
