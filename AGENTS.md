# MoneyFlow: notes for agents and contributors

## Principles

YAGNI, KISS, DRY, AHA, SRP, Fail Fast; reuse ready solutions; no feature, abstraction or dependency without need; don't hide errors; don't optimise early; run tests after changes; on conflict pick the simplest without losing reliability; follow ub-mode (github.com/unclebob/ub-mode)

## Run the tests and the gates

```
uv sync
uv run pytest -q     # unit tests
./check.sh           # all quality gates; CI runs `fast` and `mutation` as two jobs
```

`./check.sh` stops at the first failure. Order: pytest, import contracts (`uv run lint-imports`), CRAP, duplication, mutation testing on `src/moneyflow/core`.

The tools of the CRAP, duplication and mutation gates (the "ub tools") are read from `UB_TOOLS` (default `~/dev/ub-tools`). They are not part of this repo and aren't public. Without them, run `uv run pytest` and `uv run lint-imports`; CI runs the rest. How to run the app is in [docs/your-computer.md](docs/your-computer.md).

## Local MongoDB

Mongo tests need a real MongoDB replica set (transactions need one). They fail (never skip) when
`MONEYFLOW_TEST_MONGO_URL` is unset, and they refuse a database whose name does not end in `_test` or `-test`.
Each pytest process uses its own `<name>_<pid>_test` database and drops its collections at the end.
On Firestore (a `*.firestore.goog` host) every run uses the one database of the URL, so run one at a time.

```
docker run -d --name mf-mongo -p 127.0.0.1:27019:27017 mongo:8.0.38 --replSet rs0
docker exec mf-mongo mongosh --quiet --eval "rs.initiate({_id:'rs0',members:[{_id:0,host:'localhost:27017'}]})"
export MONEYFLOW_TEST_MONGO_URL="mongodb://127.0.0.1:27019/moneyflow_test?directConnection=true"
```

Tests never use `moneyflow_dev`. If the container exists but is stopped: `docker start mf-mongo`.

## Layout

- `src/moneyflow/`: the package (`core`, `storage`, `services`, `api`).
- `tools/`: scripts that are not part of the package. `tools/local` runs the local environment (`./local.sh`). `tools/penpot_tokens` writes Penpot's exported design tokens into `web/src/styles/tokens.css`.
- `deploy/`: `compose.yml` (the local MongoDB service), `gcp/` (the Terraform module) and `check-image.sh` (checks a built Docker image).

## Quality gates

Gate thresholds (spec section 9): CRAP < 10 per function; duplication flagged at similarity >= 0.8; mutation testing on `src/moneyflow/core`.

Probe of the ub tools on Python 3.12, run against `~/dev/ub-tools/probe/` (three files: a CC 10 function with no test, two near-identical 8-line functions, `add` with one test; plus `conftest.py` and a `.venv` with pytest and coverage):

| Tool | Command | Key output line | Result |
|---|---|---|---|
| crapper | `~/dev/ub-tools/crapper/crapper --root ~/dev/ub-tools/probe` | `classify  probe  10  0.0%  110.0` and `add  calc  1  100.0%  1.0` | PASS |
| dryer | `~/dev/ub-tools/dryer/dryer --root ~/dev/ub-tools/probe` | `DUPLICATE score=1.00  dup.py:1-8  dup.py:11-18` | PASS |
| mutator | `~/dev/ub-tools/mutator/mutator --root ~/dev/ub-tools/probe calc.py` | `KILLED    calc.py:1 + -> -` | PASS |

No fallback (lizard, jscpd, mutmut) was needed, so none is installed.

Notes from the probe:

- The probe complexity is 10, not the 6 the plan sketched. The gate only needs a function above the threshold, and 110.0 is far above 10.
- `check.sh` runs the tests once, under `coverage` (gate 1), and crapper reads that report with `--use-existing-coverage` (gate 3). `coverage` and `pytest` must be in the dev dependency group (they are). With no report every function scores 0%, and the gate fails.
- crapper `--threshold N` exits 2 when the worst score is higher than N. `check.sh` passes 9.99 so a score of exactly 10 fails.
- dryer exits 0 after printing a report, so `check.sh` fails when its output holds a `DUPLICATE` line.
- mutator exits 3 when a mutant survives and 2 when the baseline tests fail. It exits 0 when it ran no mutant, so `check.sh` also fails when 0 mutants were killed.
- mutator runs with `--no-coverage`: coverage.py reports no hit on the later lines of a multi-line expression, and mutants there were skipped. The mutation gate runs `tests/core` only and needs no MongoDB.
- A root `conftest.py` makes crapper and mutator choose pytest. Do not delete it.
- Never leave a `mutants/` or `target/` directory in the tree: crapper walks source dirs.

## Import contracts (`.importlinter`)

1. `moneyflow.core` is independent: it may not import `moneyflow.services`, `.storage`, `.api`, `.adapters`, `.agent`, `tools`, or a listed third-party package (yaml, mcp, pytest, and a few common others). The list is explicit, so a new third-party package that core must never import has to be added to it.
2. `moneyflow.services` must not import `moneyflow.api` or `moneyflow.agent`.
3. Nothing under `src/` imports `tools`.

## Design tokens

- `web/src/styles/penpot-tokens.json` is the last export of the Penpot token sets `light` and `dark` (main file `MoneyFlow screens`). It is committed next to `tokens.css`.
- To refresh it: a session runs `tools/penpot_tokens/read_penpot.js` through the Penpot MCP `execute_code` tool on its own tab, writes the returned text to `web/src/styles/penpot-tokens.json`, runs `uv run python -m tools.penpot_tokens`, then `uv run python -m tools.penpot_tokens --check` (must exit 0). A token change and its `tokens.css` change go in the same PR.
- Exit 2 means a coverage error or bad input and nothing was written: a token with no CSS var, a var with no token that is not in `HAND_VARS`, a dark token that differs from light where dark has no var, a missing set, or unreadable JSON. Fix the cause; do not skip the token.
- `BOARD_ONLY` (`color.cat-`): category colours of the Penpot boards. They are not compared when tokens.css has no var for them, because the app takes category colours from category data.
- `HAND_VARS`: the vars that have no token on purpose (fonts, spacing, glow, row hover). A new var without a token must be added there, or get a token.
- CI runs `tests/tools/test_tokens_match_penpot.py`: it fails when `tokens.css` and the committed export disagree.

## Commits and releases

Commits on `main` must be conventional (`feat:`, `fix:`, `chore:` ...). semantic-release reads them on every push to `main`: `fix:` cuts a patch, `feat:` a minor, and it updates `CHANGELOG.md` and the version in `pyproject.toml`.

## No real data

No real data in this repo, ever: no real amounts, ids, descriptions or account names. Tests use synthetic fixtures only.
