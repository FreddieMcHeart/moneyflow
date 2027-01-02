# The setup file

The setup file tells MoneyFlow who you are, which accounts you have and which categories you want. The `setup` command reads it and fills an empty database. [setup.example.json](setup.example.json) is a working example. It is a JSON file: copy it outside the code folder and change the copy.

```
uv run python -m moneyflow setup my-setup.json --dry-run --db "$MONEYFLOW_DATABASE_URL"
uv run python -m moneyflow setup my-setup.json --db "$MONEYFLOW_DATABASE_URL"
```

`MONEYFLOW_DATABASE_URL` holds the database address; [Living with it](living-with-it.md) shows how to set it.

The first command prints what would be written and writes nothing. The second one writes it.

- **It runs once.** A database that already has a person, an account, a row or a plan line is refused. Get the file right with `--dry-run` first. To start over on your own computer, [empty the database](your-computer.md#empty-the-database).
- It checks the whole file first and names the field that is wrong. It writes everything or nothing.
- A field it doesn't know is refused.

## The whole file

| Field | Needed | What goes in it |
|---|---|---|
| `currency` | yes | your base currency, three capital letters, such as `EUR` |
| `months` | no | `calendar` (the default): a budget month is a calendar month. `salary`: a budget month starts with your salary |
| `first_month` | with `calendar` | the first month you want to see, such as `2026-03`. From `2000-01` up to the current month. Not allowed with `salary` |
| `people` | yes | a list of at least one person |
| `accounts` | yes | a list of at least one account |
| `categories` | no | category names, each with a list of subcategory names, which may be empty |

## A person

| Field | Needed | What goes in it |
|---|---|---|
| `name` | yes | the person's name |
| `names_in_bank` | no | how your bank writes this person's name in transfer descriptions |

The first person owns the budget. A second person's income isn't counted as income. Two people can't have names that give the same id.

## An account

| Field | Needed | What goes in it |
|---|---|---|
| `name` | yes | the name you see in the app |
| `kind` | yes | `bank` or `cash`. At most one cash account |
| `id` | with `token_env` | the short name of the account. CSV files are named after it. Letters, digits, hyphens and underscores. Left out, it is made from the name: `Main card` gives `main-card`. For Monobank, use the id that `bank-accounts` prints |
| `person` | no | the name of the owner, as written in `people`. Left out: the first person |
| `currency` | no | left out: the base currency. Another one is possible only if the base is UAH or USD, and then it is the other of the two |
| `salary` | no | `true` for the account your salary comes to |
| `token_env` | no | Monobank only: the name of the setting that holds your bank token, such as `MONOBANK_TOKEN`. Never put the token itself in the file |
| `from` | cash only | the day you start counting the cash, such as `2026-03-01`. Not before `first_month` |
| `amount` | cash only | the cash you had that day, as text, such as `"120.00"` |

Two accounts can't get the same id.

## Categories

```
"categories": {"Food": ["Groceries", "Delivery"], "Transport": []}
```

MoneyFlow always creates four categories of its own: `Income`, `Debts`, `Credit` and `Investments`. The code knows them by name, so **you can't rename or remove them**. `Debts` takes no subcategories here: its subcategories are people. You can add, rename and remove other categories in the app later.

## Months that start with the salary

With `"months": "salary"` at least one account of the first person needs `"salary": true`. A month opens when you say which month a salary belongs to. On such an account **every income row asks for a month**, a refund too.

## Monobank ids

Monobank is a bank in Ukraine. To load it automatically, you need the id of each account. Put your token in a setting, then ask:

```
export MONOBANK_TOKEN="your token"
uv run python -m moneyflow bank-accounts --token-env MONOBANK_TOKEN
```

It prints the id, the type and the currency of each account of that token. It needs no database.
