"""Which collections each page reads: only those of what it shows. Mock data only."""

import pytest
from pymongo import MongoClient, monitoring
from pymongo.uri_parser import parse_uri

from moneyflow.services import cash_edits, screens, transfers
from moneyflow.storage import mongo
from tests.services.test_screens import TODAY, seed
from tests.services.test_transfers import bank, record_ok, seed_inv

_READS = ("find", "aggregate", "count", "distinct", "getMore")


class _Reads(monitoring.CommandListener):
    """The collections read from, and how many documents each sent back."""

    def __init__(self):
        self.documents: dict[str, int] = {}

    def started(self, event):
        if event.command_name in _READS:
            key = "collection" if event.command_name == "getMore" else event.command_name
            self.documents.setdefault(event.command[key], 0)

    def failed(self, event):
        pass

    def succeeded(self, event):
        cursor = event.reply.get("cursor", {})
        name = cursor.get("ns", "").partition(".")[2]
        if name in self.documents:
            self.documents[name] += len(cursor.get("firstBatch", cursor.get("nextBatch", [])))


_ALWAYS = {"build_state", "month_summaries"}
_PAGES = {
    "meta": (
        lambda c: screens.meta(c, today=TODAY),
        _ALWAYS | {"categories", "ledger_entries"}),
    "cycle": (
        lambda c: screens.cycle(c, today=TODAY, month=None, view="ALL"),
        _ALWAYS | {"month_totals", "plan_lines", "fx_rates", "ledger_entries", "accounts", "transactions"}),
    "months": (
        lambda c: screens.months(c, today=TODAY, view="ALL"),
        _ALWAYS | {"month_totals", "plan_lines", "fx_rates"}),
    "transactions": (
        lambda c: screens.transactions(c, today=TODAY, month=None, view="ALL", category=None, text=None),
        _ALWAYS | {"ledger_entries", "accounts", "rulings"}),
    "plan": (
        lambda c: screens.plan(c, today=TODAY, view="ALL"),
        _ALWAYS | {"plan_lines", "fx_rates"}),
    "categories": (
        lambda c: screens.categories(c, today=TODAY),
        _ALWAYS | {"month_totals", "plan_lines", "categories", "subcategories"}),
    "known_subcategories": (
        lambda c: screens.known_subcategories(c),
        _ALWAYS | {"month_totals", "plan_lines", "categories", "subcategories"}),
}
_ACCOUNT_PAGES = {  # seeded with cash, debt and investment accounts, so every read has something to be for
    "accounts": (
        lambda c: transfers.accounts(c, today=TODAY),
        _ALWAYS | {"accounts", "owners", "balances", "balance_rates", "account_totals"}),
    "transfers": (
        lambda c: transfers.listing(c, today=TODAY),
        {"build_state", "accounts", "transfers", "ledger_entries"}),
    "cash_edits": (
        lambda c: cash_edits.listing(c, today=TODAY),
        {"cash_edits"}),
}


def _reads_of(url: str, call) -> dict[str, int]:
    reads = _Reads()
    with MongoClient(url, tz_aware=False, event_listeners=[reads]) as client:
        call(mongo.MongoStore(client, client[parse_uri(url)["database"]]))
    return reads.documents


@pytest.mark.parametrize("page", _PAGES)
def test_a_page_reads_only_the_collections_it_shows(store_conn, store_url, page):
    seed(store_conn)
    call, collections = _PAGES[page]
    assert set(_reads_of(store_url, call)) == collections


def test_this_cycle_takes_one_transaction_for_the_day_the_statements_reach(store_conn, store_url):
    seed(store_conn)
    reads = _reads_of(store_url, _PAGES["cycle"][0])
    assert reads["transactions"] == 1


@pytest.mark.parametrize("page", _ACCOUNT_PAGES)
def test_an_account_page_reads_only_the_collections_it_shows(store_conn, store_url, page):
    seed_inv(store_conn)
    call, collections = _ACCOUNT_PAGES[page]
    assert set(_reads_of(store_url, call)) == collections


def test_the_transfer_list_takes_only_the_investment_rows_of_the_ledger(store_conn, store_url):
    seed_inv(store_conn, bank("b1", "-200.00", 10), bank("b2", "-7.00", 11, category="Food", sub=None))
    record_ok(store_conn, "cash", "fund", "50.00")
    investments = store_conn.db.ledger_entries.count_documents({"category": "Investments"})
    assert 0 < investments < store_conn.db.ledger_entries.count_documents({})
    reads = _reads_of(store_url, _ACCOUNT_PAGES["transfers"][0])
    assert reads.get("ledger_entries") == investments
