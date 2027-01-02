# Architecture

## The parts

| Part | Where | What it does |
|---|---|---|
| Core | `src/moneyflow/core` | turns rows and your rulings into the ledger: which rows count, in which month and category, and the totals. The ledger is the list of rows with those answers |
| Storage | `src/moneyflow/storage` | reads and writes MongoDB |
| Services | `src/moneyflow/services` | one operation each: load rows, change a category, save a copy |
| Adapters | `src/moneyflow/adapters` | talk to the outside: CSV files, Monobank, exchange rates |
| API | `src/moneyflow/api` | the web server the pages call, and a read-only server for AI tools (MCP) |
| Web pages | `web/` | React pages in the browser |
| Commands | `src/moneyflow/*_cli.py`, `__main__.py` | `python -m moneyflow ...` |
| Local environment | `local.sh`, `tools/local`, `deploy/compose.yml` | MongoDB in a container |
| Google Cloud | `deploy/gcp` | a Terraform module |

## The way of a bank row

A row comes in from a CSV file or from Monobank. It is stored as it came. Then the core calculates the ledger from all stored rows and everything you decided about them. The results are stored too, and the pages read them.

```mermaid
flowchart LR
    file[CSV file] --> adapters
    bank[Monobank] --> adapters
    adapters --> services
    rulings[Your rulings in the app or by command] --> services
    services --> storage[(MongoDB: rows and rulings)]
    storage --> core[Core: build the ledger]
    core --> results[(MongoDB: ledger and totals)]
    results --> api[API]
    api --> pages[Web pages]
    api --> mcp[AI tools, read only]
```

When something changes, such as a new row or a new category, the ledger is calculated again and saved in the same change. `check` compares the stored results with a fresh calculation.

## What is stored where

| What | Where |
|---|---|
| People, accounts, settings, categories, plan | MongoDB |
| Bank rows, as they came | MongoDB |
| Your rulings: categories, refunds, months, rows you don't count | MongoDB |
| Calculated ledger and totals | MongoDB, can always be calculated again |
| Local database files | `.local/mongo` in the code folder |
| Local settings | `.env` |
| Bank tokens | settings of your terminal, or a secret store in Google Cloud. Never the database |
| Copies | one encrypted file, where you put it |

## The pure core rule

The core does no input and no output. It reads no file, opens no connection and asks no clock: it gets everything it needs as values and returns values. That is why the same rows always give the same numbers, and why the core can be tested without a database.

A check enforces this: the core may not import the other parts or the libraries that reach outside. See [AGENTS.md](../AGENTS.md#import-contracts-importlinter).
