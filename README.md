# MoneyFlow

[![ci](https://github.com/FreddieMcHeart/moneyflow/actions/workflows/ci.yml/badge.svg)](https://github.com/FreddieMcHeart/moneyflow/actions/workflows/ci.yml)
[![release](https://github.com/FreddieMcHeart/moneyflow/actions/workflows/release.yml/badge.svg)](https://github.com/FreddieMcHeart/moneyflow/actions/workflows/release.yml)
[![license: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

Personal finance ledger. It has a pure core, MongoDB storage and read-only MCP tools.

- `moneyflow.core`: pure ledger build (ingest, categorize, arithmetic). It does no I/O.
- `moneyflow.storage`: MongoDB via PyMongo.
- `moneyflow.services`: rebuilds the stored ledger and runs queries.
- `moneyflow.api`: an MCP server over stdio that exposes read-only tools.

Status: early (0.x). The API and the schema can change between minor versions.

## Requirements

- Python 3.12+
- [uv](https://docs.astral.sh/uv/)
- MongoDB 8 with a replica set. Docker works.

## Quick start

```
git clone https://github.com/FreddieMcHeart/moneyflow.git
cd moneyflow
uv sync

./local.sh up    # see "Local environment" below
export MONEYFLOW_DATABASE_URL="mongodb://127.0.0.1:27018/moneyflow_dev?directConnection=true"

uv run python -m moneyflow rebuild --db "$MONEYFLOW_DATABASE_URL"
uv run python -m moneyflow mcp --db "$MONEYFLOW_DATABASE_URL"
```

`python -m moneyflow check --db "$MONEYFLOW_DATABASE_URL"` compares what `rebuild` stored with a fresh build from the source data and writes nothing. It prints the ids and field names that differ, and exits 1 when something does.

`python -m moneyflow to-review --db "$MONEYFLOW_DATABASE_URL"` prints the transactions that wait for a ruling as JSON, the same rows as the Transactions page shows, for every month. For a URL with `authMechanism=MONGODB-OIDC` and no `ENVIRONMENT`, as for a cloud database from your own computer, the sign-in is the access token of `gcloud`: run `gcloud auth login` first, and `CLOUDSDK_ACTIVE_CONFIG_NAME` picks the configuration. The token goes only to a host ending in `.firestore.goog` with `tls=true`, any other URL is refused. The local app never opens a cloud database (a host ending in `.firestore.goog`): `serve` in `local` mode, `mcp` and `./local.sh` (all but `web --mock`, which opens no database) refuse it and exit 2.

## Run the app locally

Needs Node 22 with npm, uv, and Docker or Podman. Run from the repo root.

```
./local.sh up
```

It brings up MongoDB, migrates it, builds the UI and serves the app on `http://127.0.0.1:8765` over MongoDB (see "Local environment" below). The database URL comes from `.env`. `Ctrl+C` stops it.

To serve again without starting the container and migrating:

```
./local.sh web
```

For fake data, with no database and no `.env`:

```
./local.sh web --mock
```

Open the URL Vite prints (`http://localhost:5173` by default).

To try the app over a database without your own data, run `python -m moneyflow migrate --demo --db "$MONEYFLOW_DATABASE_URL"`. It creates the indexes and, only when the store has no owner, account or transaction, loads made-up people, accounts and eight months of transactions dated up to today. A store with data stays as it is, so it is safe to run at every deploy.

Both `up` and `web` run `npm ci` in `web/` first when `web/node_modules` is missing.

## Starting the app

The app writes one JSON line on stdout for each request: `severity`, `method`, `route`, `status` and `ms`. The route is the template, such as `/api/transactions/{transaction_id}/category`, or `/assets`, `gate` (refused by the sign-in check) or `none` (no route matched). The address, the search text, names, headers, bodies and error messages never go into it, and uvicorn's access log is off. An error gets its own line with its class: for an error in the code also the file and line of each step, for a database error also its code.

`serve` is the only way to start the app. `./local.sh up` and `./local.sh web` run it for you. There is no default mode: without `MONEYFLOW_AUTH` it does not start.

On your own computer, with no sign-in:

```
MONEYFLOW_AUTH=local uv run python -m moneyflow serve --db "$MONEYFLOW_DATABASE_URL"
```

It listens on `127.0.0.1:8765`. `--host` takes only `127.0.0.1`, `::1` or `localhost` in this mode.

Behind Google's Identity-Aware Proxy, where every `/api` request needs the proxy's proof:

```
MONEYFLOW_AUTH=iap \
MONEYFLOW_IAP_AUDIENCE="/projects/1/locations/x/services/y" \
MONEYFLOW_PEOPLE="someone@example.com" \
uv run python -m moneyflow serve --db "$MONEYFLOW_DATABASE_URL" --host 0.0.0.0
```

| Setting | What it means |
|---|---|
| `MONEYFLOW_AUTH` | `local` (no sign-in, this computer only) or `iap` (check the proof of Google's proxy) |
| `MONEYFLOW_IAP_AUDIENCE` | `iap` only: the audience the proof must be made for, as in `/projects/<number>/locations/<region>/services/<name>` |
| `MONEYFLOW_PEOPLE` | `iap` only: the emails that may use the app, separated by commas |

## Run it with Docker

The image holds the app and the built UI. It is made to run behind Google's Identity-Aware Proxy, so it takes the `iap` settings from "Starting the app" above; without them it exits 2. To try the app on your own computer, use `./local.sh` instead.

Each release publishes it for linux/amd64 as `ghcr.io/freddiemcheart/moneyflow:<version>`. If a release has no image, start the `release` workflow by hand with that version.

```
docker run -p 127.0.0.1:8080:8080 \
  -e MONEYFLOW_DATABASE_URL="<your MongoDB URL>" \
  -e MONEYFLOW_AUTH=iap \
  -e MONEYFLOW_IAP_AUDIENCE="/projects/1/locations/x/services/y" \
  -e MONEYFLOW_PEOPLE="someone@example.com" \
  ghcr.io/freddiemcheart/moneyflow:<version>
```

Without the proxy the pages load and every `/api` request answers 401.

To build it yourself and check it (no database needed):

```
docker build -t moneyflow:check .
./deploy/check-image.sh moneyflow:check
```

With Podman, set `DOCKER=podman` for the script.

## Run it on Google Cloud

[deploy/gcp](deploy/gcp/README.md) is a Terraform module that puts MoneyFlow in your own Google Cloud project, behind Google sign-in.

## Loading bank rows

`pull-list` prints the accounts for the download script as JSON, `bank-import` loads what it wrote: one CSV per account and `balances.json`. To load an export from your own bank, see [the CSV format](docs/csv.md). The rows go to bank accounts the database already holds: on an empty database add the owners and accounts first, with `python -m moneyflow entries set owner FILE` and `entries set account FILE` (`--db` as below). The files look like this, exactly one owner has `"budget": true`, and `token_env` is the name of the variable with the bank token:

```json
{"id": "me", "display": "Me", "counterparty_strings": [], "budget": true}
{"id": "card", "name": "Card", "currency": "UAH", "owner": "me", "role": "income", "kind": "bank", "include": true, "pull": "always", "token_env": "BANK_TOKEN", "fx_income_floor_step": "1"}
```

```
uv run python -m moneyflow pull-list --db "$MONEYFLOW_DATABASE_URL"
uv run python -m moneyflow bank-import --db "$MONEYFLOW_DATABASE_URL" --files DIR
```

New and changed rows, the rates they need and the options below are saved in one change, or nothing is. A row the command can't place stops it and names the option to add. Options can repeat; write them with `=`, an id can start with `-`.

A salary with no month does not stop the import. It is saved with the status `waiting`, in no month and no total, and the command prints `salaries waiting for a month: <ids>`, or `none`.

| Option | When |
|---|---|
| `--month=ID=YYYY-MM` | the budget month a salary starts; not required |
| `--counted-on=ID=YYYY-MM-DD` | the day a row counts from; a salary that came before its month starts needs it |
| `--exclude=ID=REASON` | leave a row out; the reason is `cross-owner-unpaired`, `internal-transfer` or `credit-drawdown` |
| `--white-card=ID=CATEGORY[/SUBCATEGORY]` | a transfer to the other owner's card that is spending |

## Asking the bank

`bank-load` asks Monobank itself, then saves the rows and the balances: no files. It asks the bank accounts the database holds, each with the token in the variable its `token_env` names, one request a minute per token.

```
uv run python -m moneyflow bank-load --db "$MONEYFLOW_DATABASE_URL"
```

It asks from 7 days before the last good load, at least 31 days back. A row the ledger refuses is held aside in the database and tried again by every next load, the other rows are saved. When a transfer was answered as spending and its second side comes later, the load takes the answer back and saves both rows as a transfer, and the app says which ones it changed. It keeps the answer, and holds the new row, when the transfer also has a split, a counted-on day, a debt or a reimbursement, or when there are not as many new rows as answered transfers. Only one load goes at a time. An existing database needs no migration.

| Option | What |
|---|---|
| `--from=ID=YYYY-MM-DD` | ask one account from this day, can repeat |
| `--held-only` | ask the bank nothing, only load the rows held aside; needs no token |
| `--exclude`, `--white-card`, `--counted-on` | as in "Loading bank rows"; with `--held-only` an answer replaces the other one |
| `--answer-within=SECONDS` | how long one answer of the bank may take, 30 by default |

Exit codes: 0 saved, also with held rows or without new balances; 1 the load failed, or another run took it over; 2 wrong options or a missing setting; 3 another load is going.

## Copy of the database

```
export MONEYFLOW_COPY_PASSPHRASE="<a long passphrase>"
uv run python -m moneyflow save-copy FILE --db "$MONEYFLOW_DATABASE_URL"
uv run python -m moneyflow migrate --db "<another database>"
uv run python -m moneyflow load-copy FILE --db "<another database>"
```

`save-copy` writes every document into one new file, encrypted with a key made from the passphrase. Without the passphrase the file can't be read. A file that exists is not overwritten.

`load-copy` takes only a database that has the indexes and no documents. It reads everything back and compares it with the file. If a load breaks, the database stays closed to changes until you load it again. `load-copy FILE --check` writes nothing, compares a database with the file and exits 1 when they differ.

A loaded database is marked "not live": it can be read, and every change is refused with "This is a copy, changes are off". `load-copy FILE --live` leaves the mark out. To set it by hand, run `not-live`, with `--address https://...` to say where the live app is, and `not-live --undo` to remove it. Close the app before you set it: a change that has already begun can still be saved.

## Local environment

A MongoDB in a container. Everything it stores lives in the main checkout's `.local/mongo` (gitignored), shared by every worktree.

Prerequisites: `docker` (or `podman`; set `MF_COMPOSE="podman compose"`) and [uv](https://docs.astral.sh/uv/).

```
cp .env.example .env     # optional: `./local.sh up` creates .env from .env.example if it is missing
./local.sh up
```

1. `./local.sh up` starts the container, migrates MongoDB, builds the UI and serves the app. On a first start the database is empty.
2. New bank rows come with `./local.sh refresh`: set `MF_BANK_FILES` in `.env` to the directory with the files of the bank pull. See "Loading bank rows" above.

| Command | What it does |
|---|---|
| `./local.sh up` | start everything, migrate, build and serve the app |
| `./local.sh refresh` | load the files of the bank pull (the container must be running); options go to `bank-import`, see "Loading bank rows" above |
| `./local.sh status` | containers, MongoDB collection counts, `saved_at` |
| `./local.sh stop` | stop the containers; data stays in the main checkout's `.local/mongo` |
| `./local.sh web` | build the web UI and serve it with the JSON API on `127.0.0.1:8765`, over the local MongoDB (`MF_MONGO_URL` in `.env`); it runs `serve` with `MONEYFLOW_AUTH=local`, see "Starting the app" above |
| `./local.sh web --mock` | the web UI on fake data in the Vite dev server, no database |

- **MongoDB.** `localhost:27018` (database `moneyflow_dev`), set by `MF_MONGO_PORT` in `.env` (`MF_MONGO_URL` in the environment overrides the whole URL); no authentication, published on 127.0.0.1 only.
- **Reset.** There is no reset command: `./local.sh stop`, then delete the main checkout's `.local/mongo` by hand. The next `./local.sh up` recreates it before it starts the containers.
- **Ports.** The MongoDB port is published on `127.0.0.1` only.
- **Runtimes.** The local environment was tested on podman only, not on Docker Desktop.
- **Podman VM.** The podman VM needs 4 GB: podman machine set --memory 4096 (the machine must be stopped first).
- **OOM check.** On podman, run `podman machine ssh` then `dmesg | grep -i 'killed process'`; any line means the VM killed a process for memory.
- **podman without a socket file.** If the host has no podman API socket file, compose can reach the machine's socket over ssh: forward the machine's `/run/podman/podman.sock` to a local unix socket with `ssh -L`, and point `DOCKER_HOST` at that local socket.

## Use from Claude Code

The MCP server is read-only and talks to the local MongoDB:

```
claude mcp add moneyflow -- uv run --directory /path/to/moneyflow python -m moneyflow mcp --db "mongodb://127.0.0.1:27018/moneyflow_dev?directConnection=true"
```

Everything after `--` is the server command. Use `-s user` or `-s project` before the name to change the scope (default `local`).

## Tests and quality gates

```
uv run pytest -q
./check.sh
```

CI runs the same gates as `./check.sh fast` and `./check.sh mutation`, in two parallel jobs. It covers tests, import contracts, CRAP, duplication and mutation testing. To set up the test database, see [AGENTS.md](AGENTS.md).

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Releases are automatic: semantic-release reads conventional commits on `main` and publishes a GitHub release and [CHANGELOG.md](CHANGELOG.md).

## Security

See [SECURITY.md](SECURITY.md).

## License

[MIT](LICENSE)
