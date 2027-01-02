# Run MoneyFlow on your computer

This page takes you from nothing to a working app with a small example. Then you start again with your own data.

## What to install

| Tool | What it is for | How to check it |
|---|---|---|
| [git](https://git-scm.com/downloads) | downloads the code | `git --version` |
| [uv](https://docs.astral.sh/uv/getting-started/installation/) | runs the Python code. It gets the right Python by itself | `uv --version` |
| [Node 22](https://nodejs.org/en/download), which includes npm | builds the web pages | `node --version` starts with `v22` |
| [Docker](https://docs.docker.com/get-started/get-docker/) or [Podman](https://podman.io/docs/installation) | runs the database in a container | `docker compose version` or `podman compose version` |

MoneyFlow keeps its data in MongoDB, a database. You don't install it: it runs in a container. Docker or Podman must be running, and its `compose` command must work.

The command in the table doesn't tell you if the tool is running. To check that, run `docker info` or `podman info`. If it ends with an error about connecting, start the tool:

- Docker on macOS: open the Docker app
- Docker on Linux: `sudo systemctl start docker`
- Podman on macOS: `podman machine start`, and before the very first start `podman machine init`
- Podman on Linux: nothing to start

The commands are written for a macOS or Linux terminal.

## Run the app locally

Do you have the code already, from [trying the app](try.md)? Then go into its `moneyflow` folder and start at step 3. If you loaded made-up data into the database there, [empty the database](#empty-the-database) in place of step 3: it ends with the same command.

1. Download the code.

   ```
   git clone https://github.com/FreddieMcHeart/moneyflow.git
   ```

2. Go into its folder. All commands on this page run from here.

   ```
   cd moneyflow
   ```

3. Start everything.

   ```
   ./local.sh up
   ```

   This starts the database, prepares it, builds the web pages and serves the app. The first start takes longer because it downloads things. On the way you see these lines, among others:

   ```
   created .env from .env.example
   == containers
   == mongo migrate
   migrated
   mongodb: mongodb://127.0.0.1:27018/moneyflow_dev?directConnection=true
   ...
   INFO:     Uvicorn running on http://127.0.0.1:8765 (Press CTRL+C to quit)
   ```

   The line about `.env` shows only the first time.

   Open <http://127.0.0.1:8765>. There are no numbers yet. **This cycle** says that no month is open and talks about a salary and a CSV file. Skip that for now: the steps below open the months and load a file, and the example needs no salary.

   `npm`, which downloads the packages of the web pages, may print `vulnerabilities` and suggest `npm audit fix`. Don't run it: it changes the package versions that MoneyFlow was tested with.

MoneyFlow calls a budget month a cycle. In the example a cycle is a calendar month.

Leave this terminal open. While it runs, it prints one line for each request of your browser.

## Fill it with the example

The example has two made-up people, Kim and Lee, two accounts and one month of rows, March 2026. All amounts are in EUR.

1. Open a second terminal and go into the same `moneyflow` folder.

   ```
   cd moneyflow
   ```

2. Tell the commands where the database is. Do this again in every new terminal.

   ```
   export MONEYFLOW_DATABASE_URL="mongodb://127.0.0.1:27018/moneyflow_dev?directConnection=true"
   ```

3. Look at what the setup file would create. The setup file says who the people are, which accounts they have and which categories to start with. [setup.md](setup.md) explains every field.

   ```
   uv run python -m moneyflow setup docs/setup.example.json --dry-run
   ```

   Nothing is written. It prints:

   ```
   currency EUR, months calendar from 2026-03
   person kim: Kim, budget
   person lee: Lee, names in bank: Lee Doe
   account main-card: Main card, bank, EUR, income, person kim
   account wallet: Wallet, cash, EUR, spending, person kim, from 2026-03-01 with 120.00
   category Food: Groceries, Delivery, Eating out
   category Home
   category Transport
   category Subscriptions
   category Credit
   category Debts
   category Income
   category Investments
   ```

4. Create them for real.

   ```
   uv run python -m moneyflow setup docs/setup.example.json
   ```

   It prints the same lines. Reload the app and open **Categories**: the categories are there.

5. Make a folder for bank files, outside the code.

   ```
   mkdir ~/moneyflow-files
   ```

   It prints nothing.

6. Copy the example rows into it. The file is named after the account id, `main-card`, so that MoneyFlow knows which account the rows belong to.

   ```
   cp docs/example.csv ~/moneyflow-files/main-card.csv
   ```

   It prints nothing.

7. Load the rows.

   ```
   uv run python -m moneyflow bank-import --files ~/moneyflow-files
   ```

   It prints:

   ```
   differing duplicates: 0
   rows: added 12, changed 0
   rates: none
   entries: none
   kept 0, unresolved 12, excluded 0
   salaries waiting for a month: none
   balances: no file
   ```

   "Unresolved" means the row has no category yet. "No file" is fine: the example has no balances.

## Categories for the example

1. Add one category yourself. Open **Categories**, press **Add category**, type `Health` and press **Create**.

2. Open **Transactions**. Choose `2026-03` in the **Month** field, because the page opens on the current month. The rows are under **To review**. Click a row, choose the category and the subcategory from this table, and press **Save**. Do this for every row **except the refund**.

| Description | Category | Subcategory |
|---|---|---|
| Salary from Acme Studio | Income | |
| Rent for March | Home | |
| Green Basket market | Food | Groceries |
| City tram | Transport | |
| Corner Cafe | Food | Eating out |
| Books, pens and paper | Home | |
| Music subscription | Subscriptions | |
| North Pharmacy | Health | |
| Phone plan | Subscriptions | |

"Green Basket market" and "City tram" are in the file twice. Give both rows of each a category. When you finish, only **Refund from Corner Cafe** is left under **To review**.

## The refund

Corner Cafe gave back 320.50. That money should lower the spending of Food. **The app has no button for this yet,** so you use a command. Don't give this row a category in the app first.

1. Find the id of the row.

   ```
   uv run python -m moneyflow to-review
   ```

   It prints one long line in JSON, a text format for data. The only row in it is the refund. Its `transaction_id` is `csv-a5cd83c097dc59d0f5bd2670e12a4b42`.

2. Write a small file that says which category the money goes back to.

   ```
   echo '{"transaction": "csv-a5cd83c097dc59d0f5bd2670e12a4b42", "category": "Food"}' > ~/moneyflow-files/refund.json
   ```

   It prints nothing.

3. Save it.

   ```
   uv run python -m moneyflow entries set reimbursement ~/moneyflow-files/refund.json
   ```

   It prints the lines below. The ledger is the list of rows with the results MoneyFlow worked out for them.

   ```
   change 1: reimbursement csv-a5cd83c097dc59d0f5bd2670e12a4b42
   ledger entries that change: 1, months: 2026-03
   ```

   Reload **Transactions**. Nothing is left to review.

If it says `refused: ruling on an kept entry` (the message is spelled like that), the row already has a category from the app. Remove that category with this command, then do step 3 again. The app has to be running in the first terminal:

```
curl -X DELETE http://127.0.0.1:8765/api/transactions/csv-a5cd83c097dc59d0f5bd2670e12a4b42/category
```

## The first plan line

A plan says what you expect to spend in a month. Open **Plan** and press **Add a plan line**. Choose **Food**, then **Groceries**, keep the current month and **Only this month**, type `800` and press **Save**.

The line shows up in the plan. MoneyFlow plans only from the current month on, so this line does not change March 2026.

## Expected numbers

Open **Months** and find the row `2026-03` in the table. It shows Income, Spent and Balance. Don't look at the big tiles above the table: they are averages of the latest finished months, not March, so they can show 0. To see the categories, open <http://127.0.0.1:8765/?month=2026-03>.

| What | March 2026 |
|---|---|
| Income | 42000.00 |
| Spent | 16583.95 |
| Balance | 25416.05 |
| Food | 1544.20 |
| Home | 13750.00 |
| Transport | 150.00 |
| Subscriptions | 599.00 |
| Health | 540.75 |

Balance is income minus spent. Food is what you paid, 1864.70, minus the refund of 320.50. The app writes amounts with spaces and the currency, `42 000 €` for 42000.00.

The categories are folded, click **Food** to open it. Inside, **Eating out** still shows 320.50, and a line **Other** shows −320.50. That is the refund: it belongs to Food as a whole, not to a subcategory.

The other pages:

- **Plan**, current month: Food 800, and 800 in total
- **This cycle**: income 0, planned 800, spent 0, left 800. It shows the current month, and the example rows are from March 2026
- **Accounts**: 120.00 in total. That is the cash in Wallet from the setup file. Main card says "No balance", because a CSV file brings rows but no balance, so it isn't in the total

## Check

The app keeps calculated results next to your rows. This command calculates them again and compares. It writes nothing.

```
uv run python -m moneyflow check
```

All zeros mean they agree:

```
ledger_entries: missing 0, extra 0, different 0
month_summaries: missing 0, extra 0, different 0
month_totals: missing 0, extra 0, different 0
account_totals: missing 0, extra 0, different 0
```

## Stop and start again

- `Ctrl+C` in the first terminal stops the app.
- `./local.sh stop` stops the database. Your data stays.
- `./local.sh up` in the `moneyflow` folder starts both again. This is how you start MoneyFlow next time.

## With your own data

The database now holds the example. The setup command fills only an empty database, and it works only once. So empty the database first.

### Empty the database

This deletes everything in your local MoneyFlow. There is no undo.

1. Stop the app with `Ctrl+C`.
2. Stop the database.

   ```
   ./local.sh stop
   ```

3. Delete the folder that holds the data.

   ```
   rm -rf .local/mongo
   ```

   On Linux the container may own these files. If you get "permission denied", run it with `sudo`.

4. Start again.

   ```
   ./local.sh up
   ```

If you loaded the example and now want to load your own bank files, delete the example files from `~/moneyflow-files`. Keep your own files there.

### Then

1. Copy `docs/setup.example.json` to a file outside the code, and change it. [setup.md](setup.md) explains it. Check it with `--dry-run` before you run it for real.
2. Make CSV files from your bank's export, as [csv.md](csv.md) says.
3. Load them with `bank-import`, then give the rows categories on **Transactions**.

[living-with-it.md](living-with-it.md) is about everything after that.

## Local environment

`./local.sh` runs a MongoDB in a container. Everything the database stores lives in `.local/mongo` in the code folder. Git ignores it. If you use git worktrees, they all share the folder of the main checkout.

| Command | What it does |
|---|---|
| `./local.sh up` | starts the database, prepares it, builds the web pages and serves the app |
| `./local.sh web` | builds and serves the app; the database must be running |
| `./local.sh web --mock` | the web pages with made-up data, no database |
| `./local.sh refresh` | loads the CSV files from the folder in `MF_BANK_FILES`; options go to `bank-import` |
| `./local.sh status` | shows the containers and how much the database holds |
| `./local.sh stop` | stops the containers |

Settings are in the file `.env`. `./local.sh up` creates it from [.env.example](../.env.example).

- **Ports.** The database listens on `127.0.0.1:27018` and the app on `127.0.0.1:8765`. Both are reachable only from your computer. `MF_MONGO_PORT` and `MF_WEB_PORT` change them. If you change the database port, change the address in `MONEYFLOW_DATABASE_URL` too.
- **Another compose command.** `./local.sh` uses `docker compose`, then `podman compose`. To force one, set it in your terminal, for example `export MF_COMPOSE="podman compose"`. It is not read from `.env`.
- **Tested setup.** The local environment was tested on podman only, not on Docker Desktop.
- **Podman memory.** On macOS the Podman virtual machine needs 4 GB: `podman machine set --memory 4096`, with the machine stopped.
- **Out of memory.** To check on Podman, run `podman machine ssh`, then `dmesg | grep -i 'killed process'`. A line there means the machine killed a process to free memory.
- **Podman without a socket file.** If compose finds no Podman socket on your computer, forward the machine's `/run/podman/podman.sock` to a local socket with `ssh -L`, and point `DOCKER_HOST` at that local socket.
- **Cannot connect to the Docker daemon.** If `./local.sh up` says `Cannot connect to the Docker daemon at unix:///...`, check that Docker or Podman is running, then run `unset DOCKER_HOST` and try again.
