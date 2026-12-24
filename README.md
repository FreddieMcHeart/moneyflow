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

./local.sh up    # needs MF_OLD_REPO in .env, see "Local environment" below
export MONEYFLOW_DATABASE_URL="mongodb://127.0.0.1:27018/moneyflow_dev?directConnection=true"

uv run python -m moneyflow rebuild --db "$MONEYFLOW_DATABASE_URL"
uv run python -m moneyflow mcp --db "$MONEYFLOW_DATABASE_URL"
```

`python -m moneyflow check --db "$MONEYFLOW_DATABASE_URL"` compares what `rebuild` stored with a fresh build from the source data and writes nothing. It prints the ids and field names that differ, and exits 1 when something does.

## Run the app locally

Needs Node 22 with npm, uv, and Docker or Podman. Run from the repo root.

```
./local.sh up
```

It brings up MongoDB, imports the old repo, builds the UI and serves the app on `http://127.0.0.1:8765` over MongoDB (see "Local environment" below). The database URL comes from `.env`. `Ctrl+C` stops it.

To serve again without the import:

```
./local.sh web
```

For fake data, with no database and no `.env`:

```
./local.sh web --mock
```

Open the URL Vite prints (`http://localhost:5173` by default).

Both `up` and `web` run `npm ci` in `web/` first when `web/node_modules` is missing.

## Starting the app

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

## Local environment

A MongoDB in a container, filled from the old repo. Everything it stores lives in the main checkout's `.local/mongo` (gitignored), shared by every worktree.

Prerequisites: `docker` (or `podman`; set `MF_COMPOSE="podman compose"`) and [uv](https://docs.astral.sh/uv/).

```
cp .env.example .env     # optional: `./local.sh up` creates .env from .env.example if it is missing
./local.sh up
```

1. In `.env`, set `MF_OLD_REPO` to the path of the old repo (it is only read, never copied or changed). local.sh refuses to run without it.
2. `./local.sh up` starts the container, migrates MongoDB, imports and rebuilds into it, builds the UI and serves the app. Run it again at any time: the import is incremental and prints inserted / updated / deleted / unchanged counts per table.

| Command | What it does |
|---|---|
| `./local.sh up` | start everything, migrate, import and rebuild into MongoDB, build and serve the app |
| `./local.sh refresh` | import and rebuild into MongoDB only (the container must be running) |
| `./local.sh status` | containers, MongoDB collection counts, `saved_at` |
| `./local.sh stop` | stop the containers; data stays in the main checkout's `.local/mongo` |
| `./local.sh web` | build the web UI and serve it with the JSON API on `127.0.0.1:8765`, over the local MongoDB (`MF_MONGO_URL` in `.env`); it runs `serve` with `MONEYFLOW_AUTH=local`, see "Starting the app" above; a colour saved in the app is kept by later imports, `categories.yaml` only seeds a category with no colour |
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
