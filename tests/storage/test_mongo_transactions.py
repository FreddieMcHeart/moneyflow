"""Firestore refuses the second page of a cursor inside a transaction (MF-49/T2). Synthetic data only."""

from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal

from pymongo import MongoClient, monitoring
from pymongo.uri_parser import parse_uri

from moneyflow.services import category_edit, transfers
from moneyflow.services.rebuild import rebuild
from moneyflow.storage import mongo, store
from tests.core._builders import TODAY, account, attribute_ruling, debt_account, owner, rule, tx

# more than the 101 documents of a first page
_COUNT = 300


class _Commands(monitoring.CommandListener):
    def __init__(self) -> None:
        self.sent: list[tuple[str, dict]] = []

    def started(self, event) -> None:
        self.sent.append((event.command_name, dict(event.command)))

    def succeeded(self, event) -> None:
        pass

    def failed(self, event) -> None:
        pass


def _replace_inputs(conn, amount: str) -> None:
    cash = replace(account("cash", kind="cash", cash_from=date(2026, 1, 1)), cash_opening=Decimal("1000.00"))
    salary = tx("salary", account_id="inc", direction="income", amount="500000.00", day=5, hour=9)
    expenses = tuple(tx(f"t{n:03}", amount=amount, day=6 + n % 20) for n in range(_COUNT))
    store.replace_imported(
        conn, owners=(owner(),),
        accounts=(account(), account("inc", role="income"), cash, debt_account("alice", "Alice", "500.00")),
        transactions=(salary, *expenses),
        rules=(replace(rule("r1", 10, 0, "Food", "cafe", description_contains="shop"), created_by="import"),),
        rulings=(replace(attribute_ruling("salary", "2026-01"), created_by="import"),),
        categories=("Debts", "Food", "Other"), fx_rates=(), category_colours={})


def test_no_write_reads_a_second_page_inside_a_transaction(store_conn, store_url):
    _replace_inputs(store_conn, "10.00")
    commands = _Commands()
    # its own client: a listener is fixed when a client is made, and `connect` may hand out an older one
    client: MongoClient = MongoClient(store_url, tz_aware=False, event_listeners=[commands])
    try:
        conn = mongo.MongoStore(client, client[parse_uri(store_url)["database"]])
        rebuild(conn, today=TODAY)
        _replace_inputs(conn, "11.00")
        rebuild(conn, today=TODAY)
        store.rename_category(conn, "Food", "Meals")
        category_edit.set_category(conn, "t000", "Other", None, today=TODAY)
        transfers.record(
            conn, date=date(2026, 1, 20), from_account="alice", to_account="cash", amount=Decimal("200.00"),
            note=None, today=TODAY, now=datetime(2026, 1, 20, 14, 30))
        store.set_plan_amount(conn, "2026-01", "Meals", "cafe", "UAH", Decimal("100.00"))
        store.set_due_day(conn, "2026-01", "Meals", "cafe", 10, False)
        store.set_line_closed(conn, "2026-01", "Meals", "cafe", True)
    finally:
        client.close()

    in_transaction = [(name, command) for name, command in commands.sent if "txnNumber" in command]
    assert any(name == "find" for name, _ in in_transaction)
    # the first page has room for everything, also in the collections that are small here
    small_pages = sorted({
        command["find"] for name, command in in_transaction
        if name == "find" and not command.get("singleBatch") and command.get("batchSize", 101) < 100_000})
    assert small_pages == []
    second_pages = sorted({command["collection"] for name, command in in_transaction if name == "getMore"})
    assert second_pages == []
