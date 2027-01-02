"""The walk of docs/your-computer.md, done with the real commands on the example files.

The page holds both tables: how each row of the example is ruled and what March 2026 then shows. Rows are ruled as a
person does it, in the app; money that came back against a spending category has no button and goes through
`entries set reimbursement`.
"""

import csv
import json
import re
import shutil
import textwrap
import urllib.request
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from moneyflow import __main__ as cli
from moneyflow.api.gate import Local
from moneyflow.api.web import create_app

DOCS = Path(__file__).resolve().parents[2] / "docs"
PAGE = DOCS / "your-computer.md"
MONTH = "2026-03"
TOTALS = {"Income": "income", "Spent": "spent", "Balance": "balance"}  # the row of the page, the field of Months


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def opened(*args, **kwargs):
        raise AssertionError("a test opened a connection")

    monkeypatch.setattr(urllib.request.OpenerDirector, "open", opened)
    for name in ("K_SERVICE", "CLOUD_RUN_JOB", "MONEYFLOW_DATABASE_URL"):
        monkeypatch.delenv(name, raising=False)


def page_text() -> str:
    assert PAGE.is_file(), "the page docs/your-computer.md does not exist"
    return PAGE.read_text(encoding="utf-8")


def table(heading: str) -> list[list[str]]:
    """The rows of the first Markdown table under the heading, without its header."""
    text = page_text()
    assert f"\n## {heading}\n" in text, f"docs/your-computer.md has no heading '## {heading}'"
    rows: list[list[str]] = []
    for line in text.split(f"\n## {heading}\n", 1)[1].split("\n## ", 1)[0].splitlines():
        if line.strip().startswith("|"):
            rows.append([cell.strip().strip("`") for cell in line.strip().strip("|").split("|")])
        elif rows:
            break
    assert len(rows) > 2, f"no table under '## {heading}'"
    return rows[2:]


def printed(command: str) -> str:
    """The block the page shows after the block that holds the command."""
    blocks = [textwrap.dedent(b).strip() for b in re.findall(
        r"^[ \t]*```\n(.*?)^[ \t]*```", page_text(), re.MULTILINE | re.DOTALL)]
    command = f"uv run python -m moneyflow {command}"
    assert command in blocks[:-1], f"docs/your-computer.md does not show: {command}"
    return blocks[blocks.index(command) + 1]


def example() -> list[dict]:
    with (DOCS / "example.csv").open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def rulings() -> dict[str, tuple[str, str | None]]:
    rows = table("Categories for the example")
    assert all(len(row) == 3 for row in rows), "the columns are Description, Category, Subcategory"
    found = {description: (category, sub or None) for description, category, sub in rows}
    assert len(found) == len(rows), "a description is listed twice"
    wanted = {row["description"] for row in example()} - {"Refund from Corner Cafe"}
    assert set(found) == wanted, "the table must list every description of example.csv except the refund, which the steps skip"
    return found


def expected() -> dict[str, Decimal]:
    rows = table("Expected numbers")
    found = {row[0]: Decimal(row[1]) for row in rows}
    spending = {category for category, _ in rulings().values()} - {"Income"}
    assert len(found) == len(rows) and set(found) == set(TOTALS) | spending, (
        f"the rows of 'Expected numbers' must be {sorted(TOTALS)} and {sorted(spending)}")
    return found


def run(*argv: str) -> int:
    try:
        return cli.main(list(argv))
    except SystemExit as stop:
        return stop.code


def ok(answer):
    assert answer.status_code in (200, 201), answer.text
    return answer.json()


def add_names(client: TestClient, wanted: dict[str, tuple[str, str | None]]) -> None:
    """The categories of the table that the setup file doesn't have, added as on the Categories page.

    The page must have a step for each of them, and it has no step for a subcategory.
    """
    added = set()
    for category, sub in sorted(set(wanted.values()), key=str):
        have = {c["category"]: c["subcategories"] for c in ok(client.get("/api/categories"))["categories"]}
        if category not in have:
            added.add(category)
            ok(client.post("/api/categories", json={"name": category}))
        assert not sub or sub in have.get(category, []), f"the setup file lacks the subcategory {category}/{sub}"
    told = set(re.findall(r"\*\*Add category\*\*, type `([^`]+)`", page_text()))
    assert added == told, f"the page says to add {sorted(told)}, the walk needs {sorted(added)}"


def test_the_page_says_how_money_comes_back() -> None:
    text = page_text()
    for needle in ("entries set reimbursement", "to-review", "Balance"):
        assert needle in text, f"docs/your-computer.md does not say: {needle}"


def test_the_walk_of_the_page_gives_its_numbers(store_conn, store_url, tmp_path, capsys):
    wanted, numbers = rulings(), expected()
    setup_file = shutil.copy(DOCS / "setup.example.json", tmp_path / "setup.json")
    files = tmp_path / "files"
    files.mkdir()
    shutil.copy(DOCS / "example.csv", files / "main-card.csv")
    assert run("migrate", "--db", store_url) == 0
    capsys.readouterr()
    assert run("setup", str(setup_file), "--dry-run", "--db", store_url) == 0
    assert capsys.readouterr().out.strip() == printed("setup docs/setup.example.json --dry-run")
    assert run("setup", str(setup_file), "--db", store_url) == 0
    capsys.readouterr()
    assert run("bank-import", "--db", store_url, "--files", str(files)) == 0
    assert capsys.readouterr().out.strip() == printed("bank-import --files ~/moneyflow-files")

    capsys.readouterr()
    assert run("to-review", "--db", store_url) == 0
    waiting = json.loads(capsys.readouterr().out.strip().splitlines()[-1])["rows"]
    assert len(waiting) == len(example())

    client = TestClient(create_app(store_url, today=date.today, gate=Local()), base_url="http://127.0.0.1")
    add_names(client, wanted)
    for row in waiting:
        if row["description"] not in wanted:  # the refund: the page shows its file whole
            shown_file = re.search(r"echo '(\{.*\})' > ~/moneyflow-files/refund\.json", page_text())
            assert shown_file, "docs/your-computer.md does not show how to write refund.json"
            entry = tmp_path / "back.json"
            entry.write_text(shown_file[1], encoding="utf-8")
            ids = set(re.findall(r"csv-[0-9a-f]{32}", page_text()))
            assert ids == {row["transaction_id"]}, f"the page shows {sorted(ids)}, the row is {row['transaction_id']}"
            capsys.readouterr()
            assert run("entries", "set", "reimbursement", str(entry), "--db", store_url) == 0
            assert capsys.readouterr().out.strip() == printed("entries set reimbursement ~/moneyflow-files/refund.json")
        else:
            category, sub = wanted[row["description"]]
            ok(client.put(f"/api/transactions/{row['transaction_id']}/category",
                          json={"category": category, "subcategory": sub}))

    capsys.readouterr()
    assert run("to-review", "--db", store_url) == 0
    assert json.loads(capsys.readouterr().out.strip().splitlines()[-1])["rows"] == []
    capsys.readouterr()
    assert run("check", "--db", store_url) == 0
    assert capsys.readouterr().out.strip() == printed("check")

    month = next(o for o in ok(client.get("/api/months"))["overview"] if o["month"] == MONTH)
    spent = {c["category"]: c["spent"] for c in ok(client.get("/api/cycle", params={"month": MONTH}))["categories"]}
    shown = {name: Decimal(month[field]) for name, field in TOTALS.items()}
    shown |= {name: Decimal(spent.get(name, "0")) for name in numbers if name not in TOTALS}
    assert shown == numbers
