# Architecture

sdd-evergreen extends Spec Kit through its public extension points only. It does
not fork or replace core commands.

## Components

```text
extension/                         Spec Kit extension "evergreen"
├── extension.yml                  manifest: commands, lifecycle hooks, runtime event
├── commands/*.md                  agent instructions rendered as skills or commands
├── scripts/python/evergreen.py    the CLI: lint, guard, normalize, scaffold, adr, changelog
├── scripts/bash/evergreen.sh      launcher (Python 3.9+ lookup)
├── scripts/powershell/evergreen.ps1
├── templates/                     scaffolded documents, index headers, ADR and living-spec templates
└── evergreen-config.template.yml  copied to the project as evergreen-config.yml
preset/                            Spec Kit preset "evergreen-writing"
├── preset.yml                     append-strategy contributions to core commands
├── commands/*.md                  evergreen rules appended to /speckit.* commands
└── templates/constitution-principle.md
scripts/install.sh                 installs, upgrades and removes both packages
scripts/package.py                 builds the release archives
```

## Enforcement layers

Three layers work together, from guidance to verification:

1. **Instruction (preset).** The `append` composition strategy adds an "Evergreen
   Documentation Rules" section to `speckit.specify`, `speckit.clarify`,
   `speckit.plan`, `speckit.tasks`, `speckit.implement`, `speckit.constitution` and
   `speckit.converge`, so the agent writes evergreen text from the start. The core
   command text stays untouched, so Spec Kit upgrades apply without merge work.
2. **Lifecycle (extension hooks).** Mandatory `before_*` and `after_*` hooks run the
   extension commands around each core command: load context, normalize,
   record decisions, archive.
3. **Verification (runtime guard and CLI).** The `post_tool_use` event runs the lint
   after every file write by the agent and returns exit status 2 with the findings
   on violations. The same CLI runs in CI.

Layers 1 and 2 rely on the agent following instructions. Layer 3 is deterministic:
`evergreen.py` is plain Python with no model involved.

## Data flow for one feature

```text
/speckit.constitution ─► normalize: Sync Impact Report ─► docs/history/
/speckit.specify      ◄─ context: docs/specs/*, ADRs in force
                      ─► normalize: lint spec.md
/speckit.clarify      ─► normalize: ## Clarifications ─► specs/NNN/clarifications.md
/speckit.plan         ◄─ context
                      ─► decide: research.md decisions ─► docs/decisions/NNNN (proposed)
                      ─► normalize: lint plan artifacts
/speckit.tasks        ─► normalize
/speckit.implement    ─► archive: specs/NNN ─► docs/specs/<capability>.md (rewritten in place)
                                 ADRs proposed ─► accepted / rejected
                                 user-visible changes ─► CHANGELOG.md [Unreleased]
                                 specs/NNN/.evergreen.json (archived marker)
every agent write     ─► guard: lint the written file, exit 2 on errors
```

## Deterministic versus agent work

| Step | Done by |
| --- | --- |
| Moving the Clarifications section and the Sync Impact Report | Script |
| Lint, guard, indexes, ADR numbering and status, changelog insertion | Script |
| Rewriting a flagged sentence in the present tense | Agent, verified by the script |
| Choosing which decisions are architecturally significant | Agent, using the significance test in `decide.md` |
| Merging a feature into living specs | Agent, verified by `lint docs/specs` |

## Runtime event delivery

Spec Kit writes `.specify/events.py`, a dispatcher that resolves an event's command
to the script in its frontmatter and runs it with the hook payload on standard
input. The guard command declares only the `py` script variant, so the dispatcher
runs it with its own Python interpreter on every platform. The dispatcher
propagates the exit status; Claude Code treats status 2 from a `PostToolUse` hook
as feedback for the agent.

## Skill invocation flags

The extension's skills are generated with `disable-model-invocation: false`, also in
projects initialized with `--no-model-invocation`. This is intentional: the lifecycle
hooks are mandatory, and the agent runs them by invoking the hook's skill. Spec Kit
applies `--no-model-invocation` to the core command skills only, for the same reason.

Spec Kit keeps that option in memory while `specify init` or `specify integration
upgrade` runs. `specify preset add` and `specify preset remove` render the core skills
without it, so the flag falls back to `false`. `evergreen.py repair-skills` reads the
option from `.specify/integration.json` and sets the flag again; `scripts/install.sh`
calls it after every preset change. See
[ADR-0007](decisions/0007-repair-core-skills-after-preset-changes.md).

## Paths in agent instructions

Spec Kit renders command files once, at installation, and knows nothing about
`evergreen-config.yml`. Command and preset texts therefore name no folder. They refer
to the output of the CLI (`paths` and `templates` in the JSON of `feature`) or to the
evergreen block of the agent instruction file, which `scaffold` renders with the
configured paths.

## Scaffolding

`scaffold` is idempotent and runs at the start of `context`, `normalize`, `adr` and
`feature`. It creates missing files only, except for two managed regions that it
rewrites: the block between `<!-- EVERGREEN START -->` and `<!-- EVERGREEN END -->`
in the agent instruction file, and the index tables between
`<!-- evergreen:index:start -->` and `<!-- evergreen:index:end -->`. Both regions come
from templates that a project can override; see
[configuration.md](configuration.md#project-templates).
