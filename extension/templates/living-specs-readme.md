# Living Specs

Living specs describe how the system behaves, one file per capability. They are the
current source of truth: every statement is in the present tense and reflects the
deployed behavior. Feature folders under `{{FEATURES}}/` are change records; when a
feature ships, `/speckit.evergreen.archive` folds its outcome into the matching
living spec.

Rules for every file in this folder:

- Rewrite statements in place when behavior changes. Do not append notes about
  earlier behavior.
- Link to the decisions in force (`{{DECISIONS}}/`) instead of restating their
  rationale.
- Release notes go to `{{CHANGELOG}}`; the reasoning behind a change goes to an ADR.

## Index

<!-- evergreen:index:start -->
_No living specs yet. The first `/speckit.evergreen.archive` run creates them._
<!-- evergreen:index:end -->
