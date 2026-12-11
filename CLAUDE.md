# sdd-evergreen

Spec Kit extension (`extension/`) and preset (`preset/`) that keep Spec-Driven
Development documents evergreen. The design is in `docs/architecture.md`; the
decisions behind it are in `docs/decisions/`.

## Commands

- `python3 -m pytest`: unit tests; the Spec Kit end-to-end tests run when `specify` is on `PATH`
- `ruff check . && ruff format --check .`: lint and format
- `python3 extension/scripts/python/evergreen.py --root . lint`: evergreen lint of this repository
- `python3 scripts/check_versions.py`: version consistency across manifests, CLI, installer, README and changelog
- `python3 scripts/package.py`: release archives in `dist/`

## Conventions

- `extension/scripts/python/evergreen.py` uses the Python standard library only and supports Python 3.9.
- Every new lint pattern gets a positive and a negative case in `tests/test_lint.py`.
- Documentation follows the rules this project enforces: present tense, no change notes.
  User-visible changes go to `CHANGELOG.md`, design decisions to `docs/decisions/`.
- Everything in this repository is written in English.
