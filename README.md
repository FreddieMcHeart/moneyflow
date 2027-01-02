# MoneyFlow

[![ci](https://github.com/FreddieMcHeart/moneyflow/actions/workflows/ci.yml/badge.svg)](https://github.com/FreddieMcHeart/moneyflow/actions/workflows/ci.yml)
[![release](https://github.com/FreddieMcHeart/moneyflow/actions/workflows/release.yml/badge.svg)](https://github.com/FreddieMcHeart/moneyflow/actions/workflows/release.yml)
[![license: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

MoneyFlow is a web app for your own money. You load the rows of your bank account into it. You give each row a category. The app then shows what came in, what you spent and what is left, month by month, next to your plan.

It runs on your own computer or in your own Google Cloud project. It is early (0.x): the API and the shape of the database can change between minor versions.

![The This cycle page with made-up data: income, spending and plan of the current month, and spending by category](docs/this-cycle.png)

## Three ways to run it

| Way | What you need | What it costs | Where to read |
|---|---|---|---|
| Look at it with made-up data | git, uv, Node 22 | nothing | [Try it](docs/try.md) |
| Run it on your computer | git, uv, Node 22, Docker or Podman | nothing | [Your computer](docs/your-computer.md) |
| Run it on Google Cloud | a Google Cloud project with billing, Terraform | Google's prices, see "What it costs" on the page | [deploy/gcp](deploy/gcp/README.md) |

The Google Cloud page is a reference for the Terraform module, not a walkthrough. On a new Firestore database the first `migrate` can be slow: it once took 22 minutes.

## Load rows from your bank

Any bank works if you can export its rows to a CSV file. Once the app runs [on your computer](docs/your-computer.md) and your account is in it:

1. Give the file the columns that [CSV files](docs/csv.md) lists, name it after the account id, for example `main-card.csv`, and put it in a folder.
2. Load the folder from a terminal in the code folder: `uv run python -m moneyflow bank-import --files ~/moneyflow-files`. Set the database address first, as [Your computer](docs/your-computer.md#fill-it-with-the-example) shows.

## More pages

| Page | What is in it |
|---|---|
| [Setup file](docs/setup.md) | the file that says who you are, which accounts you have and which categories you want |
| [CSV files](docs/csv.md) | how to load rows from any bank |
| [Living with it](docs/living-with-it.md) | starting it again, loading rows, fixing things, copies, updates |
| [Architecture](docs/architecture.md) | the parts and the way of a bank row |
| [Contributing](CONTRIBUTING.md) | how to send a change |
| [Notes for agents and contributors](AGENTS.md) | tests, checks and code rules |

## Limits

- **One base currency.** Rows are converted only between UAH and USD.
- **One budget per installation.** The first person owns the budget. A second person's income isn't counted as income.
- **Automatic load works only with Monobank,** a bank in Ukraine. Rows from other banks come in as CSV files.
- **The day of a Monobank row is its UTC day.** A payment made in Ukraine in the first 2 or 3 hours after midnight lands on the day before.
- **Sign-in is Google only,** when it runs in Google Cloud. On your own computer there is no sign-in.
- **The app is in English.**
- **Money that comes back has no button yet.** A refund lowers the spending of a category only through a command, see [the refund](docs/your-computer.md#the-refund).

## Security

The local app has no sign-in and listens only on your own computer. To report a problem, see [SECURITY.md](SECURITY.md).

## License

[MIT](LICENSE). Releases are automatic and listed in [CHANGELOG.md](CHANGELOG.md).
