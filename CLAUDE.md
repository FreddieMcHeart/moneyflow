@AGENTS.md

## For Claude Code

- Before you say a change is done, run `./check.sh`. It runs the same gates as CI. A green `pytest` alone is not enough.
- Commit messages and PR titles must be conventional commits. semantic-release uses them to pick the next version. A feature is `feat(MF-n/Tn): <title>`, a defect is `fix(MF-n/Tn): <title>`, and work with no release is `chore(...)`, `docs(...)`, `test(...)` or `ci(...)`. Put the same prefix on every commit subject in the PR: a squash of a 1-commit PR takes the commit subject, not the PR title.
- Never add real financial data: no real amounts, account ids, merchant names or descriptions. Tests use synthetic data only.
- `moneyflow.core` stays pure. The import contracts in `.importlinter` enforce this; don't loosen them to make an import work.
- DB tests drop collections. Point `MONEYFLOW_TEST_MONGO_URL` only at a throwaway database whose name ends in `_test`.
