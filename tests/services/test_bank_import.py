"""`bank-import`: the rows of a pull, the rates they need and the entries they can't be built without (MF-48/T5).

Synthetic data only. Owner "o" pays owner "p", whose account has rows from 1 January to 19 February, so an expense of
acc1 naming "partner" in that span is a cross-owner transfer. The bank and both rate pages are fakes.
"""

import dataclasses
import json
import re
from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest

from moneyflow.adapters import rates
from moneyflow.core import build as core_build
from moneyflow.core.model import BuildRefused, FxRate
from moneyflow.services import bank_import as service
from moneyflow.services import category_edit, entries, not_counted
from moneyflow.services.change import Busy, change
from moneyflow.services.entry_checks import EntryRefused
from moneyflow.services.rebuild import rebuild
from moneyflow.storage import mongo, store
from tests.core._builders import account, attribute_ruling, debt_account, debt_ruling, owner, rule, ruling, tx
from tests.services.test_change import (
    TODAY,
    assert_results_are_a_fresh_build,
    dump,
    move_the_version,
)
from tests.settings_helpers import CALENDAR_MESSAGE, by_calendar, in_currency, put_settings
from tests.store_rows import insert_row

COLUMNS = "id,date,time,amount,direction,mcc,description,comment"
SELL_TODAY = f"sell-{TODAY.isoformat()}"


def cash_account():
    return dataclasses.replace(account("cash", kind="cash", cash_from=date(2026, 1, 1)), cash_opening=Decimal("1000.00"))


STORED = {
    "pay1": tx("pay1", account_id="inc", direction="income", amount="5000.00", day=1),
    "s1": tx("s1", amount="10.00", day=5, description="cafe latte"),
    "r1": tx("r1", amount="20.00", day=6, description="ruled one"),
    "m1": tx("m1", amount="30.00", day=7, description="cafe by hand", source="manual"),
    "o1": tx("o1", account_id="other", amount="1.00", day=1, description="cafe there"),
    "o2": tx("o2", account_id="other", amount="2.00", day=19, month=2, description="cafe there"),
    "c1": tx("c1", account_id="cash", amount="50.00", day=22, month=2, description="cafe later", source="manual"),
}


def seed(conn):
    store.replace_imported(
        conn,
        owners=(owner(counterparty_strings=("orig",)), owner("p", budget=False, counterparty_strings=("partner",))),
        accounts=(
            account("acc1"), account("inc", role="income"), account("usd", currency="USD"),
            dataclasses.replace(account("other"), owner="p"), cash_account(),
        ),
        transactions=tuple(STORED.values()),
        rules=(dataclasses.replace(rule("cafe", 10, 0, "food", "cafe", description_contains="cafe"), created_by="import"),),
        rulings=tuple(dataclasses.replace(r, created_by="import") for r in (
            attribute_ruling("pay1", "2026-01"), ruling("override:r1", "r1", "food"))),
        categories=("Income", "food", "misc"), fx_rates=(), category_colours={})
    rebuild(conn, today=TODAY)


@pytest.fixture
def seeded(store_conn):
    store_conn.db.entry_changes.delete_many({})
    seed(store_conn)
    yield store_conn
    store_conn.db.entry_changes.delete_many({})


@pytest.fixture
def conn(seeded):
    return seeded


class Pages:
    """NBU and Monobank; a rate of None is a page that does not answer."""

    def __init__(self, official="41.50", sell="42.00", before_nbu=lambda: None):
        self.official, self.sell, self.before_nbu = official, sell, before_nbu
        self.urls: list[str] = []

    def __call__(self, url: str) -> bytes:
        self.urls.append(url)
        if "bank.gov.ua" in url:
            self.before_nbu()
            if self.official is None:
                raise OSError("no answer")
            day = datetime.strptime(re.search(r"date=(\d{8})", url)[1], "%Y%m%d")
            return f'[{{"cc": "USD", "rate": {self.official}, "exchangedate": "{day:%d.%m.%Y}"}}]'.encode()
        assert "api.monobank.ua/bank/currency" in url
        if self.sell is None:
            raise OSError("no answer")
        return json.dumps([{"currencyCodeA": 840, "currencyCodeB": 980, "rateBuy": 40.0, "rateSell": float(self.sell)}]).encode()

    @property
    def nbu_days(self) -> list[str]:
        return [u[u.index("date=") + 5:][:8] for u in self.urls if "bank.gov.ua" in u]

    @property
    def mono_asked(self) -> bool:
        return any("monobank" in u for u in self.urls)


def row(id, day="2026-01-10", amount="15.00", direction="expense", description="shop", time="12:00:00"):
    return f"{id},{day},{day}T{time},{amount},{direction},,{description},"


def stored_row(id, **over):
    t = STORED[id]
    over = {"amount": str(t.amount), "description": t.description, **over}
    return row(id, day=t.date.isoformat(), direction=t.direction, **over)


def pull(directory, **files):
    """One CSV per account: `pull(dir, acc1=[row, ...])`."""
    directory.mkdir(exist_ok=True)
    for account_id, rows in files.items():
        (directory / f"{account_id}_2026-01-01_2026-02-20.csv").write_text("\n".join([COLUMNS, *rows]) + "\n")
    return directory


@pytest.fixture
def files(tmp_path):
    return lambda **accounts: pull(tmp_path / "files", **accounts)


def run(conn, directory, fetch=None, today=TODAY, **options):
    return service.bank_import(conn, directory, service.Options(**options), today=today, fetch=fetch or Pages())


def everything(conn):
    return dump(conn, *mongo.COLLECTIONS, "entry_changes")


def refused(conn, directory, *texts, error=EntryRefused, fetch=None, **options) -> str:
    """The run raises, every collection stays equal, and the message has each of `texts`."""
    before = everything(conn)
    with pytest.raises(error) as refusal:
        run(conn, directory, fetch, **options)
    assert everything(conn) == before
    said = str(refusal.value)
    for text in texts:
        assert text in said
    return said


def document(conn, collection, id):
    return conn.db[collection].find_one({"_id": id})


def entry_of(conn, transaction_id):
    return conn.db.ledger_entries.find_one({"transaction_id": transaction_id}) or {}


# ---------------------------------------------------------------- rows


def test_new_rows_are_added_and_counted(conn, files):
    result = run(conn, files(acc1=[row("n2", description="cafe two"), row("n1", amount="16.00")]))
    assert (result.added, result.changed) == (("n1", "n2"), ())
    assert entry_of(conn, "n2")["status"] == "kept"
    assert entry_of(conn, "n1")["status"] == "unresolved"
    assert_results_are_a_fresh_build(conn)


def test_a_changed_row_is_replaced_named_and_keeps_its_ruling(conn, files):
    ruled = document(conn, "rulings", "override:r1")
    result = run(conn, files(acc1=[stored_row("r1", amount="25.00"), stored_row("s1")]))
    assert (result.added, result.changed) == ((), ("r1",))
    assert document(conn, "transactions", "r1")["amount"].to_decimal() == Decimal("25.00")
    assert document(conn, "rulings", "override:r1") == ruled
    assert entry_of(conn, "r1")["category"] == "food"
    assert_results_are_a_fresh_build(conn)


def test_a_row_that_is_only_in_the_database_stays(conn, files):
    before = dump(conn, "transactions")["transactions"]
    result = run(conn, files(acc1=[row("n1")]))
    assert result.added == ("n1",)
    after = dump(conn, "transactions")["transactions"]
    assert {i: after[i] for i in before} == before


def test_an_id_in_two_files_counts_once_and_the_last_file_wins(conn, tmp_path):
    directory = pull(tmp_path / "files", acc1=[row("n1", amount="15.00")])
    (directory / "acc1_2026-02-01_2026-02-20.csv").write_text(f"{COLUMNS}\n{row('n1', amount='19.00')}\n")
    result = run(conn, directory)
    assert result.added == ("n1",)
    assert document(conn, "transactions", "n1")["amount"].to_decimal() == Decimal("19.00")


def test_a_rebuild_right_after_writes_nothing(conn, files):
    version = store.load_version(conn)
    run(conn, files(acc1=[row("n2", amount="3.10"), row("n1", amount="4.00", description="cafe")]))
    assert store.load_version(conn) == version + 1
    rebuild(conn, today=TODAY)
    assert store.load_version(conn) == version + 1


def test_the_same_directory_twice_writes_nothing_the_second_time(conn, files):
    directory = files(acc1=[row("n1")])
    assert run(conn, directory).added == ("n1",)
    assert document(conn, "fx_rates", SELL_TODAY) is not None
    before = everything(conn)
    result = run(conn, directory)
    assert (result.added, result.changed, result.rates, result.entries) == ((), (), (), ())
    assert everything(conn) == before


def test_the_same_options_again_add_nothing_to_the_log(conn, files):
    directory = files(acc1=[row("n1")])
    run(conn, directory, exclude={"n1": "internal-transfer"})
    assert [c.kind for c in entries.log(conn)] == ["exclude"]
    before = everything(conn)
    assert run(conn, directory, exclude={"n1": "internal-transfer"}).entries == ()
    assert everything(conn) == before


def test_with_nothing_to_write_stale_results_are_brought_up_to_date_as_rebuild_does(conn, files):
    """The day after: today's sell rate can't be read and the rows are stored, only the stored results lag."""
    fresh = dump(conn, "ledger_entries", "month_summaries")
    conn.db.month_summaries.delete_many({})
    run(conn, files(acc1=[stored_row("s1")]), Pages(sell=None), today=TODAY + timedelta(days=1))
    assert dump(conn, "ledger_entries", "month_summaries") == fresh


def test_a_row_marked_not_counted_stays_marked_when_it_comes_again(conn, files):
    not_counted.leave_out(conn, "s1", "", today=TODAY)
    mark = document(conn, "rulings", "exclude:operator:s1")
    result = run(conn, files(acc1=[stored_row("s1", amount="12.00")]))
    assert result.changed == ("s1",)
    assert document(conn, "rulings", "exclude:operator:s1") == mark
    assert entry_of(conn, "s1")["status"] == "excluded"
    assert_results_are_a_fresh_build(conn)


# ---------------------------------------------------------------- rates


def test_a_day_of_usd_rows_is_asked_once_and_the_amounts_use_it(conn, files):
    pages = Pages(official="41.55")
    result = run(conn, files(usd=[row("u1", amount="10.00"), row("u2", amount="20.00")]), pages)
    assert pages.nbu_days == ["20260110"]
    stored = document(conn, "fx_rates", "official-2026-01-10")
    assert (stored["kind"], stored["method"]) == ("official", "nbu")
    assert isinstance(stored["observed_at"], datetime)
    assert "official-2026-01-10" in [r.id for r in result.rates]
    assert entry_of(conn, "u1")["amount_uah"].to_decimal() == Decimal("-415.00")
    assert_results_are_a_fresh_build(conn)


def plant_rate(conn, kind, day, rate):
    insert_row(conn, "fx_rates", {
        "id": f"{kind}-{day.isoformat()}", "date": day, "rate": Decimal(rate), "kind": kind, "method": "planted",
        "observed_at": datetime(2026, 2, 1)})


def test_a_day_with_a_usable_stored_rate_is_never_asked(conn, files):
    plant_rate(conn, "sell", date(2026, 1, 10), "40.00")
    pages = Pages()
    result = run(conn, files(usd=[row("u1", amount="10.00"), row("u2", day="2026-01-11")]), pages)
    assert result.added == ("u1", "u2")
    assert pages.nbu_days == ["20260111"]
    assert entry_of(conn, "u1")["amount_uah"].to_decimal() == Decimal("-400.00")


def test_usd_income_on_a_day_with_only_a_sell_rate_asks_the_official_one(conn, files):
    plant_rate(conn, "sell", date(2026, 1, 10), "40.00")
    pages = Pages(official="41.50")
    run(conn, files(usd=[row("u1", amount="10.00", direction="income")]), pages)
    assert pages.nbu_days == ["20260110"]
    assert entry_of(conn, "u1")["amount_uah"].to_decimal() == Decimal("415.00")


def test_an_excluded_usd_row_asks_for_no_rate(conn, files):
    pages = Pages()
    result = run(conn, files(usd=[row("u1")]), pages, exclude={"u1": "internal-transfer"})
    assert result.added == ("u1",)
    assert pages.nbu_days == []


def test_todays_sell_rate_is_added_when_there_is_none(conn, files):
    result = run(conn, files(acc1=[row("n1")]), Pages(sell="42.25"))
    stored = document(conn, "fx_rates", SELL_TODAY)
    assert stored is not None
    assert (stored["kind"], stored["method"], stored["rate"].to_decimal()) == ("sell", "bank-currency", Decimal("42.25"))
    assert [r.id for r in result.rates] == [SELL_TODAY]
    assert result.no_sell_rate is False


def test_monobank_is_not_asked_when_today_has_a_sell_rate(conn, files):
    plant_rate(conn, "sell", TODAY, "40.00")
    pages = Pages()
    result = run(conn, files(acc1=[row("n1")]), pages)
    assert result.added == ("n1",)
    assert not pages.mono_asked
    assert conn.db.fx_rates.count_documents({}) == 1


def test_no_answer_from_monobank_saves_the_rest(conn, files):
    result = run(conn, files(acc1=[row("n1")]), Pages(sell=None))
    assert result.no_sell_rate is True
    assert result.added == ("n1",)
    assert document(conn, "transactions", "n1") is not None
    assert document(conn, "fx_rates", SELL_TODAY) is None


def test_no_rate_from_nbu_writes_nothing(conn, files):
    refused(conn, files(usd=[row("u1")]), "2026-01-10", error=rates.NoRate, fetch=Pages(official=None))


def test_a_usd_row_saved_meanwhile_with_no_rate_for_its_day_is_refused(conn, files):
    saved: list = []

    def another_writer():
        if not saved:
            late = tx("late", account_id="usd", currency="USD", day=12)
            insert_row(conn, "transactions", dataclasses.asdict(late))
            move_the_version(conn)
            saved.append(everything(conn))

    with pytest.raises((EntryRefused, BuildRefused, rates.NoRate)):
        run(conn, files(usd=[row("u1")]), Pages(before_nbu=another_writer))
    assert [everything(conn)] == saved


# ---------------------------------------------------------------- refusals of the files


def test_a_directory_that_is_not_there_is_refused(conn, tmp_path):
    refused(conn, tmp_path / "nowhere")


def test_a_file_of_an_account_that_is_not_stored_is_refused(conn, files):
    refused(conn, files(acc1=[row("n1")], ghost7=[row("n2")]), "ghost7")


def test_a_file_of_an_account_that_is_not_a_bank_account_is_refused(conn, files):
    refused(conn, files(cash=[row("n1")]), "cash")


@pytest.mark.parametrize("broken", [
    row("n1", day="2026-13-01"), row("n1", amount="ten"), "n1,2026-01-10",
], ids=["no-such-day", "amount-not-a-number", "short-row"])
def test_a_broken_row_is_refused(conn, files, broken):
    refused(conn, files(acc1=[row("n0"), broken]))


# ---------------------------------------------------------------- a CSV file of any bank


def csv_file(directory, name, header, *rows):
    directory.mkdir(exist_ok=True)
    (directory / name).write_text("\n".join([header, *rows]) + "\n")
    return directory


MINIMAL = "date,amount,direction,description"
SPAN = "acc1_2026-01-01_2026-02-20.csv"


def test_a_file_with_no_id_and_no_time_loads_once_whatever_its_name(conn, tmp_path):
    rows = ["2026-01-10,15.00,expense,cafe two", "2026-01-10,15.00,expense,cafe two"]
    directory = csv_file(tmp_path / "files", SPAN, MINIMAL, *rows)
    try:
        result = run(conn, directory)
    except EntryRefused as refusal:
        pytest.fail(f"the file was refused: {refusal}")
    assert len(result.added) == 2 and all(i.startswith("csv-") for i in result.added)
    stored = [document(conn, "transactions", i) for i in result.added]
    assert [d["time"].replace(tzinfo=None) for d in stored] == [datetime(2026, 1, 10)] * 2
    assert_results_are_a_fresh_build(conn)
    before = everything(conn)
    csv_file(directory, "acc1.csv", MINIMAL, *rows)
    try:
        again = run(conn, directory)
    except EntryRefused as refusal:
        pytest.fail(f"the same rows under the account's name were refused: {refusal}")
    assert again.added == ()
    assert everything(conn) == before


def test_a_bad_cell_is_said_by_file_line_and_column_and_nothing_is_stored(conn, tmp_path):
    directory = csv_file(tmp_path / "files", SPAN, COLUMNS, row("n1"), row("n2", amount="-77.31"))
    said = refused(conn, directory)
    assert said == f"{SPAN}, line 3: amount must be a number like 123.45, without a sign"


def test_a_missing_column_is_said_and_nothing_is_stored(conn, tmp_path):
    directory = csv_file(tmp_path / "files", SPAN, "date;amount;direction;description", "2026-01-10;1.00;expense;shop")
    said = refused(conn, directory)
    assert said.startswith(f"{SPAN}: no column ")
    assert said.endswith(", columns are separated by commas")


def test_a_file_that_is_not_utf8_is_said(conn, tmp_path):
    directory = csv_file(tmp_path / "files", SPAN, MINIMAL)
    (directory / SPAN).write_bytes(f"{MINIMAL}\n2026-01-10,1.00,expense,Кава\n".encode("cp1251"))
    assert refused(conn, directory) == f"{SPAN} can't be read as a UTF-8 CSV file"


def test_a_file_of_no_account_is_refused_by_its_name_next_to_a_good_one(conn, tmp_path):
    directory = csv_file(tmp_path / "files", "acc1.csv", COLUMNS, row("n1"))
    csv_file(directory, "nobody.csv", COLUMNS, row("n2"))
    refused(conn, directory, "nobody.csv")


def test_a_bank_row_with_the_id_of_a_manual_transaction_is_refused(conn, files):
    refused(conn, files(acc1=[row("m1")]), "m1")


# ---------------------------------------------------------------- salaries


def salary(id, day, amount="5100.00"):
    return row(id, day=day, amount=amount, direction="income", time="09:00:00")


def test_salaries_with_no_month_are_saved_and_wait(conn, files):
    directory = files(inc=[salary("payA", "2026-02-02"), salary("payB", "2026-02-03", "5200.00")],
                      acc1=[row("n1", day="2026-02-04")])
    result = run(conn, directory)
    assert result.added == ("n1", "payA", "payB")
    for key in ("payA", "payB"):
        found = entry_of(conn, key)
        assert (found["status"], found["budget_month"]) == ("waiting", None)
    assert_results_are_a_fresh_build(conn)


def test_a_salary_with_its_month_is_saved_as_the_month_entry(conn, files):
    result = run(conn, files(inc=[salary("payA", "2026-02-02")]), months={"payA": "2026-02"})
    assert result.added == ("payA",)
    assert_entry(conn, result, "month", "payA", {"attribute:payA": ("attribute", {"budget_month": "2026-02"})})
    assert entry_of(conn, "payA")["budget_month"] == "2026-02"
    assert_results_are_a_fresh_build(conn)


def test_a_salary_dated_on_the_first_of_its_month_needs_no_counted_on(conn, files):
    result = run(conn, files(inc=[salary("payA", "2026-02-01")]), months={"payA": "2026-02"})
    assert result.added == ("payA",)


def early():
    """A salary of 29 January and an expense on each side of 1 February."""
    return {
        "inc": [salary("payE", "2026-01-29")],
        "acc1": [row("mid", day="2026-01-30"), row("feb", day="2026-02-01", amount="17.00")],
    }


def months_of(conn):
    return entry_of(conn, "mid").get("budget_month"), entry_of(conn, "feb").get("budget_month")


def test_an_early_salary_with_no_counted_on_is_refused(conn, files):
    refused(conn, files(**early()), "payE", "--month=", "--counted-on=", months={"payE": "2026-02"})


def test_an_early_salary_counted_on_the_first_starts_the_month_that_day(conn, files):
    result = run(conn, files(**early()), months={"payE": "2026-02"}, counted_on={"payE": "2026-02-01"})
    assert_entry(conn, result, "counted-on", "payE",
                 {"counted_on:payE": ("counted_on", {"date": "2026-02-01", "part": None})})
    assert months_of(conn) == ("2026-01", "2026-02")
    assert_results_are_a_fresh_build(conn)


def test_an_early_salary_counted_on_its_own_day_is_accepted(conn, files):
    run(conn, files(**early()), months={"payE": "2026-02"}, counted_on={"payE": "2026-01-29"})
    assert months_of(conn) == ("2026-02", "2026-02")


def test_an_early_salary_whose_counted_on_is_stored_needs_none_again(conn, files):
    directory = files(**early())
    run(conn, directory, months={"payE": "2026-02"}, counted_on={"payE": "2026-02-01"})
    assert months_of(conn) == ("2026-01", "2026-02")
    before = everything(conn)
    run(conn, directory, months={"payE": "2026-02"})
    assert everything(conn) == before


# ---------------------------------------------------------------- options


def assert_entry(conn, result, kind, key, rulings):
    """The documents and the log line of one entry, as `entries set` writes them."""
    found = [c for c in entries.log(conn) if (c.kind, c.key) == (kind, key)]
    assert len(found) == 1, f"no {kind} entry of {key} in the log"
    logged = found[0]
    assert logged.seq in result.entries
    assert logged.before == ()
    docs = {d.document["_id"]: d.document for d in logged.after}
    assert docs == {i: document(conn, "rulings", i) for i in rulings}
    assert {i: {k: v for k, v in d.items() if k != "created_at"} for i, d in docs.items()} == {
        i: {"_id": i, "id": i, "transaction_id": key, "kind": k, "payload": payload, "created_by": "operator"}
        for i, (k, payload) in rulings.items()
    }


def test_exclude_is_the_exclude_entry_and_can_be_undone(conn, files):
    result = run(conn, files(acc1=[row("n1", description="cafe")]), exclude={"n1": "internal-transfer"})
    assert_entry(conn, result, "exclude", "n1", {
        "exclude:internal-transfer:n1": ("exclude", {"reason": "internal-transfer", "note": "bank-import"})})
    assert entry_of(conn, "n1")["status"] == "excluded"
    change(conn, entries.to_undo(conn, result.entries[0]), today=TODAY)
    assert entry_of(conn, "n1")["status"] == "kept"


def test_an_option_for_a_stored_row_that_is_not_in_the_files_is_applied(conn, files):
    run(conn, files(acc1=[row("n1")]), exclude={"s1": "internal-transfer"})
    assert entry_of(conn, "s1")["status"] == "excluded"


def transfer_row(id="t1"):
    return row(id, day="2026-01-15", amount="100.00", description="to partner")


@pytest.mark.parametrize("subcategory", ["cafe", None], ids=["with-subcategory", "category-only"])
def test_white_card_is_the_white_card_entry(conn, files, subcategory):
    result = run(conn, files(acc1=[transfer_row()]), white_cards={"t1": ("food", subcategory)})
    assert_entry(conn, result, "white-card", "t1", {
        "white_card:t1": ("white_card", {}),
        "category:t1": ("category", {"category": "food", "subcategory": subcategory, "note": None}),
    })
    assert entry_of(conn, "t1")["status"] == "kept"
    assert_results_are_a_fresh_build(conn)


def test_a_white_card_entry_of_the_pull_can_be_undone(conn, files):
    result = run(conn, files(acc1=[transfer_row()]), white_cards={"t1": ("food", None)})
    assert [c.kind for c in entries.log(conn)] == ["white-card"]
    # undone alone it would be an unpaired transfer again, which the build refuses: stop naming "partner" first
    conn.db.owners.update_one({"_id": "p"}, {"$set": {"counterparty_strings": ["someone else"]}})
    change(conn, entries.to_undo(conn, result.entries[0]), today=TODAY)
    assert document(conn, "rulings", "white_card:t1") is None
    assert document(conn, "rulings", "category:t1") is None


def test_all_options_are_one_change(conn, files):
    version = store.load_version(conn)
    directory = files(inc=[salary("payE", "2026-01-29")], acc1=[transfer_row(), row("n1")])
    result = run(conn, directory, months={"payE": "2026-02"}, counted_on={"payE": "2026-02-01"},
                 exclude={"n1": "internal-transfer"}, white_cards={"t1": ("food", None)})
    assert store.load_version(conn) == version + 1
    assert sorted(result.entries) == sorted(c.seq for c in entries.log(conn))
    assert sorted(c.kind for c in entries.log(conn)) == ["counted-on", "exclude", "month", "white-card"]


@pytest.mark.parametrize("options", [
    {"months": {"payA": "2026-1"}},
    {"months": {"payA": "2026-13"}},
    {"months": {"payA": "2026-02"}, "counted_on": {"payA": "2026-2-02"}},
    {"months": {"payA": "2026-02"}, "exclude": {"n1": "holiday"}},
], ids=["month-short", "month-13", "day-short", "unknown-reason"])
def test_a_wrong_value_of_an_option_is_refused(conn, files, options):
    refused(conn, files(inc=[salary("payA", "2026-02-02")], acc1=[row("n1")]), **options)


@pytest.mark.parametrize(("option", "value"), [
    ("months", "2026-02"), ("counted_on", "2026-02-01"), ("exclude", "internal-transfer"),
    ("white_cards", ("food", None)),
])
def test_an_option_for_an_unknown_transaction_is_refused(conn, files, option, value):
    refused(conn, files(acc1=[row("n1")]), "nobody9", **{option: {"nobody9": value}})


def test_white_card_for_a_stored_row_that_is_not_in_the_files_is_refused(conn, files):
    directory = files(acc1=[transfer_row()])
    run(conn, directory, white_cards={"t1": ("food", None)})
    refused(conn, pull(directory.parent / "next", acc1=[row("n1")]), "t1", white_cards={"t1": ("misc", None)})


@pytest.mark.parametrize("names", [("nothing", None), ("food", "nothing")], ids=["category", "subcategory"])
def test_white_card_with_an_unknown_name_is_refused(conn, files, names):
    refused(conn, files(acc1=[transfer_row()]), white_cards={"t1": names})


def test_white_card_on_a_row_that_is_no_transfer_is_refused_by_the_build(conn, files):
    refused(conn, files(acc1=[row("n1")]), "n1", error=BuildRefused, white_cards={"n1": ("food", None)})


def test_an_unpaired_transfer_with_no_option_is_refused_and_names_it(conn, files):
    refused(conn, files(acc1=[transfer_row()]), "t1", "--white-card=", error=(EntryRefused, BuildRefused))


# ---------------------------------------------------------------- two writers


def test_busy_when_somebody_saves_in_every_try(conn, files, monkeypatch):
    real = core_build.build

    def build_while_others_save(inputs):
        move_the_version(conn)
        return real(inputs)

    directory = files(acc1=[row("n1")])
    before = dump(conn, *(c for c in mongo.COLLECTIONS if c != "build_state"), "entry_changes")
    monkeypatch.setattr(core_build, "build", build_while_others_save)
    with pytest.raises(Busy):
        run(conn, directory)
    assert dump(conn, *before) == before


def test_one_save_meanwhile_keeps_both_changes(conn, files, monkeypatch):
    real, builds = core_build.build, []

    def build_after_another_edit(inputs):
        builds.append(1)
        if len(builds) == 1:
            category_edit.set_category(conn, "s1", "misc", None, today=TODAY)
        return real(inputs)

    directory = files(acc1=[row("n1")])
    monkeypatch.setattr(core_build, "build", build_after_another_edit)
    run(conn, directory)
    assert document(conn, "transactions", "n1") is not None
    assert entry_of(conn, "s1")["category"] == "misc"
    assert_results_are_a_fresh_build(conn)


# ---------------------------------------------------------------- found by breaking the code and by the review


def test_todays_sell_rate_alone_is_saved(conn, files):
    """No row moves, so the results are the same: the rate is still a change to save."""
    result = run(conn, files(acc1=[stored_row("s1")]))
    assert [r.id for r in result.rates] == [SELL_TODAY]
    assert document(conn, "fx_rates", SELL_TODAY) is not None


@pytest.mark.parametrize("stored", [
    FxRate("sell-before", TODAY - timedelta(days=1), Decimal("41.00"), "sell", "bank-currency"),
    FxRate("official-today", TODAY, Decimal("41.00"), "official", "nbu")])
def test_only_a_sell_rate_of_today_stops_the_question(conn, files, stored):
    insert_row(conn, "fx_rates", dataclasses.asdict(stored))
    pages = Pages()
    run(conn, files(acc1=[row("n1")]), pages)
    assert pages.mono_asked
    assert document(conn, "fx_rates", SELL_TODAY) is not None


def test_a_rate_somebody_saved_meanwhile_stays_and_is_not_reported(conn, files):
    theirs = FxRate("official-2026-01-10", date(2026, 1, 10), Decimal("41.00"), "official", "nbu")

    def another_writer():
        if document(conn, "fx_rates", theirs.id) is None:
            insert_row(conn, "fx_rates", dataclasses.asdict(theirs))
            move_the_version(conn)

    result = run(conn, files(usd=[row("u1")]), Pages(before_nbu=another_writer))
    assert document(conn, "fx_rates", theirs.id)["rate"].to_decimal() == Decimal("41.00")
    assert [r.id for r in result.rates] == [SELL_TODAY]
    assert_results_are_a_fresh_build(conn)


def test_an_option_replaces_the_stored_entry_and_undo_puts_it_back(conn, files):
    directory = files(**early())
    run(conn, directory, months={"payE": "2026-02"}, counted_on={"payE": "2026-02-01"})
    before = [d for d in everything(conn)["rulings"].values() if d["transaction_id"] == "payE"]
    result = run(conn, directory, counted_on={"payE": "2026-02-02"})
    ruled = [d["payload"]["date"] for d in conn.db.rulings.find({"transaction_id": "payE", "kind": "counted_on"})]
    assert ruled == ["2026-02-02"]
    change(conn, entries.to_undo(conn, result.entries[0]), today=TODAY)
    assert [d for d in everything(conn)["rulings"].values() if d["transaction_id"] == "payE"] == before


def income_there(id):
    return transfer_row().replace("t1,", f"{id},", 1).replace("expense", "income").replace("partner", "orig")


def test_a_transfer_with_two_incomes_there_is_not_called_spending(conn, files):
    said = refused(conn, files(acc1=[transfer_row()], other=[income_there("p1"), income_there("p2")]),
                   "t1", "2 income", "--exclude=t1=cross-owner-unpaired", error=BuildRefused)
    assert "--white-card" not in said


def test_white_card_on_a_transfer_that_arrived_is_refused_with_no_amount(conn, files):
    said = refused(conn, files(acc1=[transfer_row()], other=[income_there("p1")]), "t1", "reached", error=BuildRefused,
                   white_cards={"t1": ("food", None)})
    assert "--white-card" not in said
    assert transfer_row().split(",")[3] not in said


def test_a_repayment_that_grew_over_the_debt_is_refused_with_no_amount(conn, files):
    insert_row(conn, "categories", {"name": "Debts", "colour": None, "created_by": "import"})
    insert_row(conn, "accounts", dataclasses.asdict(debt_account(opening_balance="60.00")))
    insert_row(conn, "transactions", dataclasses.asdict(tx("back", direction="income", amount="50.00", day=8)))
    insert_row(conn, "rulings", dataclasses.asdict(debt_ruling("back", kind="repaid")))
    said = refused(conn, files(acc1=[row("back", day="2026-01-08", amount="77.31", direction="income")]),
                   "back", "owed", error=BuildRefused)
    assert "77.31" not in said and "60.00" not in said


# ---------------------------------------------------------------- settings (MF-50/T3)

def test_with_calendar_months_bank_import_gives_no_row_a_month(conn, files):
    put_settings(conn, by_calendar("2026-01"))
    directory = files(inc=[row("n1", day="2026-02-02", direction="income", amount="900.00")])
    refused(conn, directory, CALENDAR_MESSAGE, months={"n1": "2026-02"})


def test_with_a_base_of_eur_an_import_asks_no_rate_address_and_saves(store_conn, files):
    store.replace_imported(
        store_conn, owners=(owner(),), accounts=(account("eur", currency="EUR"),), transactions=(), rules=(),
        rulings=(), categories=("food",), fx_rates=(), category_colours={})
    put_settings(store_conn, in_currency("EUR"))
    pages = Pages()
    try:
        run(store_conn, files(eur=[row("n1", amount="7.31")]), pages)
    except BuildRefused:
        pass  # the asserts below say what was wrong
    assert pages.urls == []
    assert store_conn.db.transactions.count_documents({"_id": "n1"}) == 1
