# Living with MoneyFlow

This page is for the time after [the first start](your-computer.md). It is about the app on your own computer. The `moneyflow` commands work the same with any MoneyFlow database.

The commands run from the code folder. They need to know where the database is:

```
export MONEYFLOW_DATABASE_URL="mongodb://127.0.0.1:27018/moneyflow_dev?directConnection=true"
```

You can also give the address to one command with `--db`.

## Start and stop

```
./local.sh up
```

`Ctrl+C` stops the app, and `./local.sh stop` stops the database.

## Update

1. Save a [copy](#back-up-and-restore) of your data. An old copy is not overwritten, so give each one its own name, such as `~/moneyflow-2027-01-31.copy`.
2. Stop the app with `Ctrl+C`. The database can keep running.
3. Get the new code, install its web packages and start the app:

   ```
   git pull
   npm --prefix web ci
   ./local.sh up
   ```

   `git pull` says `Already up to date.` when there is no new version. `./local.sh up` installs web packages only when none are installed, so the second command is needed. It also prepares the database for the new version.

4. Reload the app. **Version** at the bottom of the menu, or of the page on a phone, shows the version that runs. Then run the check in a second terminal, with the database address set there. All zeros mean your numbers are fine:

   ```
   uv run python -m moneyflow check
   ```

## Load bank rows

### From CSV files

Put the files in a folder, named as [csv.md](csv.md) says, and load them:

```
uv run python -m moneyflow bank-import --files ~/moneyflow-files
```

Loading the same file again adds nothing if the rows keep their text, see [rows without an id](csv.md#rows-without-an-id). New and changed rows are saved together, or nothing is.

If you set `MF_BANK_FILES` in `.env` to that folder, `./local.sh refresh` does the same. Write the full path, with no `~` and no quotes:

```
MF_BANK_FILES=/Users/kim/moneyflow-files
```

These options help when a row can't be placed. Write them with `=`, and repeat them as needed. `ID` is the id of the row.

| Option | What it does |
|---|---|
| `--month=ID=YYYY-MM` | says the budget month a salary starts |
| `--counted-on=ID=YYYY-MM-DD` | says the day a row counts from. A salary that came before its month starts needs it |
| `--exclude=ID=REASON` | leaves a row out. The reason is `cross-owner-unpaired` (a transfer to another person with no matching row), `internal-transfer` (your own money moving) or `credit-drawdown` (money taken from a credit limit) |
| `--white-card=ID=CATEGORY[/SUBCATEGORY]` | says that a transfer to the other person's card is spending |

A salary with no month does not stop the load. It waits, counted in no month, and the command lists it under `salaries waiting for a month`.

### From Monobank

`bank-load` asks the bank itself and saves the rows and balances. It asks the accounts that have a `token_env`, see [setup.md](setup.md#monobank-ids). Set the token in the same terminal first.

```
uv run python -m moneyflow bank-load
```

The bank allows one request a minute for each token, so it can take a while. It asks from 7 days before the last good load, and at least 31 days back. A row that can't be placed is held aside and tried again next time.

Sometimes you answer that a transfer is spending, and its second side comes later. Then the load takes your answer back and saves both rows as a transfer, and the app says which rows it changed. It keeps your answer and holds the new row in two cases: the transfer also has a split, a counted-on day, a debt or a reimbursement, or the number of new rows isn't the same as the number of answered transfers.

| Option | What it does |
|---|---|
| `--from=ID=YYYY-MM-DD` | asks one account from this day |
| `--held-only` | asks the bank nothing and only loads the rows held aside. It needs no token |
| `--exclude`, `--white-card`, `--counted-on` | as above. With `--held-only`, an `--exclude` or `--white-card` answer for a row replaces the other one you gave before |
| `--answer-within=SECONDS` | how long one answer of the bank may take, 30 by default |

It ends with code 0 when saved, 1 when the load failed or another run took over, 2 for a wrong option or a missing setting, and 3 when another load is running.

`pull-list` prints the accounts as JSON, for your own download script.

## When a load fails

Nothing is stored when `bank-import` refuses. Look for the message:

| Message | What to do |
|---|---|
| `card.csv: no bank account card.csv` | no bank account has the id the file is named after. Rename the file, or [add the account](#add-a-person-or-an-account) |
| `card.csv: no column ...` or `card.csv, line 3: ...` | fix that column or line, see [csv.md](csv.md#when-a-file-is-refused) |
| `refused: ...`, `transaction ...` | one row can't be placed. The message names the row and the options that help |
| `--db or MONEYFLOW_DATABASE_URL is required` | set the database address, see the top of this page |

## Fix things the app has no button for

`entries` changes what has no screen. `entries set KIND FILE` reads one JSON object from a file. The kinds are `rule`, `person`, `account`, `owner`, `investment`, `manual`, `white-card`, `split`, `debt`, `reimbursement`, `month`, `counted-on` and `exclude`. A few words:

- `owner`: someone of your household who has accounts
- `person`: someone you lend money to or borrow from

- `reimbursement`: money that came back against a spending category, as in [the refund](your-computer.md#the-refund)
- `investment`: an account for savings you track by hand. The file has `id`, `name` and `opening`, for example `{"id": "broker", "name": "Broker", "opening": "1000.00"}`
- `manual`: a row you type in. A date in a budget month that hasn't started is refused

```
uv run python -m moneyflow entries list reimbursement
uv run python -m moneyflow entries set investment broker.json --dry-run
uv run python -m moneyflow entries log
uv run python -m moneyflow entries undo NUMBER
```

`--dry-run` shows what would change and writes nothing. `entries log` lists the changes with their numbers, and `entries undo` takes one back. `entries remove KIND KEY` deletes one entry.

### Add a person or an account

`setup` works only once. Later you add people and accounts with `entries`. Save each object in its own file. Here Sam joins and has a card.

`sam.json`:

```json
{"id": "sam", "display": "Sam", "counterparty_strings": [], "budget": false}
```

`sam-card.json`:

```json
{"id": "sam-card", "name": "Sam card", "currency": "EUR", "owner": "sam", "role": "spending", "kind": "bank", "include": true, "pull": "never", "fx_income_floor_step": "1"}
```

```
uv run python -m moneyflow entries set owner sam.json
uv run python -m moneyflow entries set account sam-card.json
```

- Exactly one owner has `"budget": true`, and `setup` already made that one
- `counterparty_strings` is how the bank writes the name in transfer descriptions
- `role` is `income` for the account a salary comes to, otherwise `spending`
- `include` says that the rows of this account are counted
- For a Monobank account, write `"pull": "always"`, add `"token_env"` with the name of the setting that holds the token, and use the id from `bank-accounts`

## Check the numbers

| Command | What it does |
|---|---|
| `uv run python -m moneyflow check` | compares the stored results with a fresh calculation, writes nothing, ends with code 1 if they differ |
| `uv run python -m moneyflow rebuild` | calculates the stored results again |
| `uv run python -m moneyflow to-review` | prints the rows that wait for a category, as JSON |

## Back up and restore

A copy is one encrypted file with everything in the database. **Without the passphrase it can't be read.** An existing file is not overwritten.

```
export MONEYFLOW_COPY_PASSPHRASE="a long passphrase"
uv run python -m moneyflow save-copy ~/moneyflow.copy
```

It prints a line such as `saved 83 documents`.

To restore, first check that the copy can be read, while you still have your data. Start the app if it isn't running, and open a second terminal in the code folder:

```
export MONEYFLOW_DATABASE_URL="mongodb://127.0.0.1:27018/moneyflow_dev?directConnection=true"
export MONEYFLOW_COPY_PASSPHRASE="a long passphrase"
uv run python -m moneyflow load-copy ~/moneyflow.copy --check
```

This changes nothing. It prints `no differences`, or lists what differs between the database and the copy. Both mean that the copy can be read. **If it prints `wrong passphrase, or the file is changed or cut`, stop here and keep your database.** Nothing can be restored from this file with this passphrase.

Next, you need a database that is prepared and empty. On your computer, [empty the database](your-computer.md#empty-the-database) in the first terminal. The last command there, `./local.sh up`, prepares the new database and keeps running, so don't start it again. Then load the copy in the second terminal:

```
uv run python -m moneyflow load-copy ~/moneyflow.copy --live
```

It prints `loaded 83 documents`, with the same number as in the copy.

- Without `--live` the loaded database is read only: every change is refused with "This is a copy, changes are off"
- To compare the database with the copy after the load, run `load-copy` with `--check` again
- If a load breaks, the database stays closed to changes until you load it again
- `migrate` prepares an empty database that `./local.sh` does not manage

`not-live` closes a database to changes, `not-live --address https://...` also says where the live app is, and `not-live --undo` opens it again. Stop the app before you close a database: a change that has already started can still be saved.

## Start the app without local.sh

`serve` is the only way to start the app, and `./local.sh` runs it for you. It needs to be told how people sign in.

On your own computer, with no sign-in:

```
MONEYFLOW_AUTH=local uv run python -m moneyflow serve
```

It listens on `127.0.0.1:8765`. In this mode it accepts only your own computer's address. It serves the web pages that `npm --prefix web run build` made.

Behind Google's Identity-Aware Proxy, a Google sign-in in front of the app:

```
MONEYFLOW_AUTH=iap \
MONEYFLOW_IAP_AUDIENCE="/projects/1/locations/x/services/y" \
MONEYFLOW_PEOPLE="someone@example.com" \
uv run python -m moneyflow serve --host 0.0.0.0
```

| Setting | What it means |
|---|---|
| `MONEYFLOW_AUTH` | `local` (no sign-in) or `iap` (check the proof of Google's proxy) |
| `MONEYFLOW_IAP_AUDIENCE` | `iap` only: who the proof must be made for, as in `/projects/<number>/locations/<region>/services/<name>` |
| `MONEYFLOW_PEOPLE` | `iap` only: the emails that may use the app, separated by commas. To add a person, add their email here, start the app again and give them a role on the **People** page |

The app prints one line for each request, without addresses, search text, names or amounts.

### Who can do what

With `iap`, each person on the `MONEYFLOW_PEOPLE` list has a role:

| Role | What they can do |
|---|---|
| Owner | everything, and choose the role of each person on the **People** page |
| Editor | everything except the **People** page |
| Waiting | nothing yet: they are on the list, but no owner has picked a role for them |
| Closed | nothing, until an owner opens their access again |

On a new installation the first email on the list is the owner.

If no owner can sign in, give a role from the command line. Set `MONEYFLOW_DATABASE_URL` to your database first:

```
uv run python -m moneyflow access list
uv run python -m moneyflow access set someone@example.com owner
```

The role is `owner`, `editor` or `closed`. At least one owner has to stay. With `MONEYFLOW_AUTH=local` there are no roles.

## Docker image

Each release publishes an image as `ghcr.io/freddiemcheart/moneyflow:<version>`. The image is for `linux/amd64`. It is made to run behind Identity-Aware Proxy, so it needs the `iap` settings. It has no database: you need your own MongoDB 8 server with a replica set (MongoDB's setup with one or more copies of the data, which transactions need). To try the app on your computer, use `./local.sh`.

```
docker run -p 127.0.0.1:8080:8080 \
  -e MONEYFLOW_DATABASE_URL="<your MongoDB address>" \
  -e MONEYFLOW_AUTH=iap \
  -e MONEYFLOW_IAP_AUDIENCE="/projects/1/locations/x/services/y" \
  -e MONEYFLOW_PEOPLE="someone@example.com" \
  ghcr.io/freddiemcheart/moneyflow:<version>
```

Without the proxy the pages load and every data request is answered with 401. To build and check the image yourself, run `docker build -t moneyflow:check .`, then `./deploy/check-image.sh moneyflow:check`. With Podman, set `DOCKER=podman` for the script.

## A database in Google Cloud

The commands on this page also work with a Firestore database, from your computer. Sign in with `gcloud auth login` first, and use an address with `authMechanism=MONGODB-OIDC`. `CLOUDSDK_ACTIVE_CONFIG_NAME` picks the gcloud configuration. The sign-in token is sent only to a host ending in `.firestore.goog` with `tls=true`. The local app never opens such a database: `./local.sh`, `serve` in `local` mode and `mcp` refuse it.

## Use it from Claude Code

`mcp` is a server that lets an AI tool read your numbers. It can't change anything. To add it to Claude Code:

```
claude mcp add moneyflow -- uv run --directory /path/to/moneyflow python -m moneyflow mcp --db "mongodb://127.0.0.1:27018/moneyflow_dev?directConnection=true"
```

What the tool reads is sent to the company that runs the AI model.

## Delete everything

1. Stop the app and run `./local.sh stop`.
2. Delete the `.local` folder in the code folder. This is all your data. On Linux, if you get "permission denied", delete it with `sudo`.
3. Delete what Docker keeps: the stopped container, its network and the downloaded database program. None of your data is in them. With Podman, write `podman` in place of `docker`.

   ```
   docker rm -v moneyflow-local-mongo-1
   docker network rm moneyflow-local_default
   docker image rm mongo:8.0.38
   ```

   If the last command says that the image is in use, another program on your computer needs it. Leave it.

4. Delete your bank files in `~/moneyflow-files`, your copies (the files you made with `save-copy`), then the code folder.
