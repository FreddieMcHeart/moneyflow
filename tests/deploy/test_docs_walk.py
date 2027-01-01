"""The walk of docs/your-computer.md, done with the real commands on the example files.

The page holds both tables: how each row of the example is ruled and what March 2026 then shows. Rows are ruled as a
person does it, in the app; money that came back against a spending category has no button and goes through
`entries set reimbursement`.
"""

import csv
import json
import shutil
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


def example() -> list[dict]:
    with (DOCS / "example.csv").open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def rulings() -> dict[str, tuple[str, str | None]]:
    rows = table("Categories for the example")
    assert all(len(row) == 3 for row in rows), "the columns are Description, Category, Subcategory"
    found = {description: (category, sub or None) for description, category, sub in rows}
    assert len(found) == len(rows), "a description is listed twice"
    assert set(found) == {row["description"] for row in example()}, "the table must list every description of example.csv"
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
    """The categories of the table that the setup file doesn't have, added as on the Categories page."""
    for category, sub in sorted(set(wanted.values()), key=str):
        have = {c["category"]: c["subcategories"] for c in ok(client.get("/api/categories"))["categories"]}
        if category not in have:
            ok(client.post("/api/categories", json={"name": category}))
        if sub and sub not in have.get(category, []):
            ok(client.post(f"/api/categories/{category}/subcategories", json={"name": sub}))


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
    assert run("setup", str(setup_file), "--db", store_url) == 0
    assert run("bank-import", "--db", store_url, "--files", str(files)) == 0

    capsys.readouterr()
    assert run("to-review", "--db", store_url) == 0
    waiting = json.loads(capsys.readouterr().out.strip().splitlines()[-1])["rows"]
    assert len(waiting) == len(example())

    client = TestClient(create_app(store_url, today=date.today, gate=Local()), base_url="http://127.0.0.1")
    add_names(client, wanted)
    for row in waiting:
        category, sub = wanted[row["description"]]
        if Decimal(row["amount"]) > 0 and category != "Income":
            assert sub is None, f"money back takes a category only: {row['description']}"
            entry = tmp_path / "back.json"
            entry.write_text(json.dumps({"transaction": row["transaction_id"], "category": category}), encoding="utf-8")
            assert run("entries", "set", "reimbursement", str(entry), "--db", store_url) == 0
        else:
            ok(client.put(f"/api/transactions/{row['transaction_id']}/category",
                          json={"category": category, "subcategory": sub}))

    capsys.readouterr()
    assert run("to-review", "--db", store_url) == 0
    assert json.loads(capsys.readouterr().out.strip().splitlines()[-1])["rows"] == []
    assert run("check", "--db", store_url) == 0

    month = next(o for o in ok(client.get("/api/months"))["overview"] if o["month"] == MONTH)
    spent = {c["category"]: c["spent"] for c in ok(client.get("/api/cycle", params={"month": MONTH}))["categories"]}
    shown = {name: Decimal(month[field]) for name, field in TOTALS.items()}
    shown |= {name: Decimal(spent.get(name, "0")) for name in numbers if name not in TOTALS}
    assert shown == numbers
