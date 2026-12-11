## Evergreen Documentation Rules (sdd-evergreen)

These rules take precedence over earlier instructions in this command when they
conflict.

- Record the question-and-answer log in `FEATURE_DIR/clarifications.md`, not in
  `spec.md`. Use one `## Session YYYY-MM-DD` heading per session and one
  `- Q: <question> → A: <answer>` bullet per accepted answer. Create the file with
  the title `# Clarifications Log: <feature directory name>` when it does not
  exist.
- Do not create a `## Clarifications` section in `spec.md`. Apply each answer to
  the relevant spec section only, as a current-state statement.
- Replace superseded statements in the spec; never keep the earlier wording.
- If a `## Clarifications` section is written anyway, the
  `/speckit.evergreen.normalize` hook moves it to `clarifications.md`.
