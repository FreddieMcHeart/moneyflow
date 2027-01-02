# Load a CSV file from your bank

`bank-import` reads CSV files in one format. If your bank's export looks different, make a new file from it in a spreadsheet: keep the columns below, under these names, and save it as comma-separated UTF-8. [example.csv](example.csv) is such a file, with made-up rows.

Put the files in one folder and run:

```
uv run python -m moneyflow bank-import --db "$MONEYFLOW_DATABASE_URL" --files DIR
```

`MONEYFLOW_DATABASE_URL` holds the database address; [Living with it](living-with-it.md) shows how to set it.

The database must already hold a bank account for every file, see [the setup file](setup.md). The options of this command are in [Living with it](living-with-it.md#from-csv-files).

## File name

Name the file after the account id: `card.csv` for the account `card`. A name with two more parts after underscores works too, like `card_2026-03-01_2026-03-31.csv`, so you can keep one file per month.

Every `.csv` file in the folder is read, subfolders are not. A file that belongs to no bank account stops the load.

## Columns

The first line holds the column names, in small letters. The order doesn't matter, and other columns are ignored.

| Column | Needed | What goes in it |
|---|---|---|
| `date` | yes | `2026-01-31` |
| `amount` | yes | `1234.50`: no sign, a dot for decimals, at most 2 of them, no spaces or thousands separators. The name `amount_uah` works too |
| `direction` | yes | `income` or `expense` |
| `description` | yes | any text, it can be empty |
| `time` | no | `2026-01-31T14:05:00`. With an offset like `+02:00` it is turned into UTC, without one it is read as UTC. Empty means the start of the day |
| `mcc` | no | the merchant category code, digits only |
| `comment` | no | any text |
| `currency` | no | must be the currency of the account |
| `id` | no | the bank's id of the row, different for every row of every account |

A text with a comma goes in double quotes, a spreadsheet does that for you.

## Rows without an `id`

A row with no `id` gets one made from the account, the date, the amount, the direction, the description, and its number among equal rows of that file. So two equal rows of one day are two transactions, and loading the same file again adds nothing.

- **Put whole days in a file.** Two files that overlap by whole days give each row once. If two equal rows of one day are split between two files, you get only one of them
- **Don't change a loaded row.** A new date, amount, direction or description, even one more space, makes a new id. The row is added again and the old one stays
- **Don't mix files with and without `id` for the same days.** The ids differ, so every row is stored twice

## Money between your own accounts

Two rows are taken as a move between your own accounts when all of this is true:

- they are on two accounts of one person
- one is `income` and the other is `expense`
- their times are at most 2 seconds apart
- with one currency, the amounts are equal. With two currencies the amounts may differ, but the two times must not both be exactly midnight (UTC)

Such rows are not counted, and the Transactions page doesn't list them.

Without a `time` column every row is at midnight. So a purchase on one card and a refund of the same amount on another card, on the same day and in the same currency, count as a move too.

If your bank takes a fee out of the amount, the two amounts differ and the move is not found. Open each of the two rows on the Transactions page and press **Don't count**.

## Balances

To see account balances, put a `balances.json` file in the same folder:

```json
{
  "schema": 1,
  "accounts": {
    "card": {"own": "15230.40", "currency": "UAH", "read_at": "2026-03-31T18:00:00+02:00"}
  },
  "rates": {
    "USD": {"rate": "41.2500", "date": "2026-03-31"}
  }
}
```

- `own` is your own money on the account, without a credit limit. It is text, with at most 2 decimals
- `read_at` is when you saw this balance, with an offset
- `raw_credit_limit` is optional: the credit limit in cents, as a whole number
- `rates` says how many UAH one unit of a currency is. Leave it as `{}` if all your accounts are in UAH

Without the file, Accounts says "No balance" for an account that never had one. That is not an error. A broken file is reported, but the rows are still saved.

## When a file is refused

Nothing is stored. The message names the file, and for a bad cell the line and the column. The header is line 1. It never repeats what the cell holds.

```
card.csv: no column amount, columns are separated by commas
card.csv, line 3: amount must be a number like 123.45, without a sign
card.csv, line 3: more cells than columns, a text with a comma goes in double quotes
card.csv can't be read as a UTF-8 CSV file
```

If it says a column is missing and you can see it in the file, check the separator: some spreadsheets save with `;` instead of commas.
