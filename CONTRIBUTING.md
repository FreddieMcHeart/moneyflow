# Contributing

Thanks for helping. Keep changes small and focused.

## Setup

To run the app, see [Your computer](docs/your-computer.md). To run the tests, follow [AGENTS.md](AGENTS.md): `uv sync`, a MongoDB for tests, and `MONEYFLOW_TEST_MONGO_URL`.

## Before you open a PR

- Run what you can run on your computer:

  ```
  uv run pytest -q
  uv run lint-imports
  npm --prefix web ci
  npm --prefix web run lint
  npm --prefix web run typecheck
  npm --prefix web run test -- --run
  ```

- `./check.sh` runs more checks. Some of their tools aren't public, so you can't run it without them. CI runs them on your pull request.
- Add or update tests for any behaviour change.
- Don't commit real financial data: no real amounts, account ids, merchant names or descriptions. Use synthetic fixtures.

## Commits and PR titles

Use [Conventional Commits](https://www.conventionalcommits.org/):

- `fix:` makes a patch release
- `feat:` makes a minor release
- `feat!:` or a `BREAKING CHANGE:` footer makes a major release
- `docs:`, `chore:`, `test:`, `refactor:`, `ci:` make no release
- Changes only under `ios/` use `chore(ios): ...`, because the app isn't part of a server release

semantic-release reads these on `main`. It bumps the version and writes `CHANGELOG.md`, so don't edit either by hand.

## Design rules

The principles and import contracts are in [AGENTS.md](AGENTS.md). In short: keep `moneyflow.core` pure, add no dependency without a need, and don't hide errors.

## Reporting bugs and ideas

Open an issue with the templates. For security problems, see [SECURITY.md](SECURITY.md). Don't open a public issue for those.

By taking part you agree to the [Code of Conduct](CODE_OF_CONDUCT.md).
