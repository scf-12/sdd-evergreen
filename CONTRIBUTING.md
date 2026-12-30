# Contributing

## Development setup

```bash
python3 -m pip install pytest pyyaml ruff
uv tool install specify-cli --from git+https://github.com/github/spec-kit.git@v1.5.0
python3 -m pytest
ruff check . && ruff format --check .
python3 extension/scripts/python/evergreen.py --root . lint
```

The end-to-end tests in `tests/test_speckit_integration.py` run only when the
`specify` CLI is on `PATH` or `SPECIFY_BIN` points at it.

## Guidelines

- The CLI uses the Python standard library only and supports Python 3.9.
- New lint patterns need a positive and a negative test case in `tests/test_lint.py`.
  Precision matters more than recall: a false positive blocks the agent.
- Documentation in this repository follows the rules it enforces. CI lints it.
- Record design decisions as ADRs in `docs/decisions/`.

## Release process

1. Set the same version in `extension/extension.yml`, `preset/preset.yml`, the
   `__version__` constant in `extension/scripts/python/evergreen.py`, the
   `VERSION` default in `scripts/install.sh` and the install URLs in `README.md`.
2. Move the `[Unreleased]` entries in `CHANGELOG.md` under the new version.
3. Merge to `main`. The release workflow finds a version without a GitHub release,
   verifies the versions, runs the tests, builds both archives, and publishes the tag
   `vX.Y.Z` with its release. A push that keeps a published version releases nothing.
