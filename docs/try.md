# Try MoneyFlow with made-up data

This shows you the app without setting anything up. There is no database and no account. All numbers and names are made up.

## What to install

- [git](https://git-scm.com/downloads), to download the code
- [uv](https://docs.astral.sh/uv/getting-started/installation/), a tool that runs Python programs. It gets the right Python by itself
- [Node 22](https://nodejs.org/en/download) with npm, to build and run the web pages

The commands are written for a macOS or Linux terminal.

## Start it

1. Download the code.

   ```
   git clone https://github.com/FreddieMcHeart/moneyflow.git
   ```

2. Go into its folder.

   ```
   cd moneyflow
   ```

3. Start the pages.

   ```
   ./local.sh web --mock
   ```

   The first start downloads packages. `npm`, which downloads the packages of the web pages, may print `vulnerabilities` and suggest `npm audit fix`. Don't run it: it changes the package versions that MoneyFlow was tested with. At the end it prints a line like this:

   ```
   ➜  Local:   http://localhost:5173/
   ```

4. Open that address in your browser. If the port 5173 is taken, the line shows another one.

The dates of the made-up data are far in the future. Some changes work on the page, such as adding a category. Nothing is saved, and some actions don't work without a database. That's expected here, the app isn't broken.

Stop it with `Ctrl+C`.

## Made-up data in a real database

Do this to see every page working with a database. You also need Docker or Podman, see [what to install](your-computer.md#what-to-install).

1. Start the app with an empty database.

   ```
   ./local.sh up
   ```

2. Open a second terminal in the same folder. Fill the database with made-up people, accounts and eight months of rows.

   ```
   uv run python -m moneyflow migrate --demo --db "mongodb://127.0.0.1:27018/moneyflow_dev?directConnection=true"
   ```

   It prints:

   ```
   migrated
   made-up data loaded
   ```

3. Open <http://127.0.0.1:8765>.

Before you go on to [your computer](your-computer.md), with its example or with your own data, [empty the database](your-computer.md#empty-the-database). The setup command refuses a database that has data.
