## Evergreen Documentation Rules (sdd-evergreen)

These rules take precedence over earlier instructions in this command when they
conflict.

- The constitution states the principles in force. Do not add amendment notes,
  struck-through principles or history sections to it.
- Keep the Sync Impact Report out of the constitution file: output it in your
  completion report. The `/speckit.evergreen.normalize` hook files any report left
  at the top of the constitution into `docs/history/constitution-amendments.md`.
- The version line (`Version`, `Ratified`, `Last Amended`) is governance metadata
  and stays.
- If the constitution has no principle about documentation, include the
  Evergreen Documentation principle from the template.
