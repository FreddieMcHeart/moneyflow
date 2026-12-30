"""Filling an empty database from a file (MF-50/T4). Every name and amount is made up."""

import json
import unicodedata
from datetime import date, datetime
from decimal import Decimal

import pytest

from moneyflow.core.model import Account, Owner, Settings
from moneyflow.services import setup
from moneyflow.services.check import check
from moneyflow.services.entry_checks import EntryRefused
from moneyflow.storage import mongo, store
from tests.copy_helpers import put_mark, whole_store

D = Decimal
TODAY = date(2026, 3, 20)
NOW = datetime(2026, 3, 20, 12, 0)
FILLED = "the database is not empty, setup fills only an empty one"
NAME_RULE = "name must be 1-60 characters, without / or |"
GONE = object()


def a_file() -> dict:
    return {
        "currency": "EUR",
        "months": "calendar",
        "first_month": "2026-03",
        "people": [{"name": "Kim"}, {"name": "Lee", "names_in_bank": ["Lee Doe"]}],
        "accounts": [
            {"name": "Main card", "person": "Kim", "kind": "bank", "salary": True},
            {"name": "Wallet", "person": "Kim", "kind": "cash", "from": "2026-03-01", "amount": "120.00"},
        ],
        "categories": {"Food": ["Groceries", "Delivery"], "Transport": []},
    }


def changed(*changes: tuple) -> str:
    """The file with each (path, value) put into it; GONE removes the key."""
    data = a_file()
    for path, value in changes:
        *above, last = path
        target = data
        for step in above:
            target = target[step]
        if value is GONE:
            del target[last]
        else:
            target[last] = value
    return json.dumps(data, ensure_ascii=False)


def parsed(*changes: tuple, today: date = TODAY) -> setup.Setup:
    return setup.parse(changed(*changes), today=today)


def fill(conn, text: str, *, dry_run: bool = False, today: date = TODAY) -> None:
    setup.fill(conn, setup.parse(text, today=today), today=today, now=NOW, dry_run=dry_run)


def refused(conn, text: str, message: str | None = None) -> str:
    """The refusal of the file, with every document of every collection as it was."""
    before = whole_store(conn)
    with pytest.raises(EntryRefused) as refusal:
        fill(conn, text)
    assert whole_store(conn) == before
    if message is not None:
        assert str(refusal.value) == message
    return str(refusal.value)


CASH = {"name": "Wallet", "person": "Kim", "kind": "cash", "from": "2026-03-01", "amount": "1.00"}
CARD = {"name": "Main card", "person": "Kim", "kind": "bank"}
SALARY = ((("months",), "salary"), (("first_month",), GONE))
NO_SALARY = 'months "salary" needs an account with "salary": true of the first person'
FIRST_MONTH = "bad value of field: first_month, write a month from 2000-01 to 2026-03"

REFUSALS = {
    "not-json": ('{"currency": "EUR",\n  oops}', "the file is not JSON: line 2, column 3"),
    "twice-in-object": ('{"currency": "EUR", "currency": "UAH"}', "written twice in one object: currency"),
    "twice-in-inner-object": (
        '{"categories": {"Food": [], "Food": []}}', "written twice in one object: Food"),
    "not-an-object": ("[1]", "the entry is not a JSON object"),
    "person-not-an-object": (changed((("people", 0), "Kim")), "people 1 is not a JSON object"),
    "unknown-key": (changed((("colour",), "red")), "unknown field: colour"),
    "unknown-person-key": (changed((("people", 1, "nick"), "L")), "unknown field: people 2 nick"),
    "unknown-account-key": (changed((("accounts", 0, "balance"), "1.00")), "unknown field: accounts 1 balance"),
    "no-currency": (changed((("currency",), GONE)), "missing field: currency"),
    "no-people": (changed((("people",), GONE)), "missing field: people"),
    "no-accounts": (changed((("accounts",), GONE)), "missing field: accounts"),
    "no-person-name": (changed((("people", 0, "name"), GONE)), "missing field: people 1 name"),
    "no-account-name": (changed((("accounts", 0, "name"), GONE)), "missing field: accounts 1 name"),
    "no-kind": (changed((("accounts", 0, "kind"), GONE)), "missing field: accounts 1 kind"),
    "currency-type": (changed((("currency",), 978)), "wrong type of field: currency"),
    "salary-type": (changed((("accounts", 0, "salary"), "yes")), "wrong type of field: accounts 1 salary"),
    "amount-type": (changed((("accounts", 1, "amount"), 120)), "wrong type of field: accounts 2 amount"),
    "people-empty": (changed((("people",), [])), "bad value of field: people"),
    "accounts-empty": (changed((("accounts",), [])), "bad value of field: accounts"),
    "currency-small": (changed((("currency",), "eur")), "bad value of field: currency"),
    "currency-long": (changed((("currency",), "EURO")), "bad value of field: currency"),
    "months-word": (changed((("months",), "weekly")), "bad value of field: months"),
    "kind-word": (changed((("accounts", 0, "kind"), "debt")), "bad value of field: accounts 1 kind"),
    "cash-day": (changed((("accounts", 1, "from"), "2026-3-1")), "bad value of field: accounts 2 from"),
    "cash-amount": (changed((("accounts", 1, "amount"), "1,50")), "bad value of field: accounts 2 amount"),
    "currency-not-counted": (
        changed((("accounts", 0, "currency"), "USD")),
        "bad value of field: accounts 1 currency, USD can't be counted here, only EUR"),
    "no-first-month": (changed((("first_month",), GONE)), "missing field: first_month"),
    "no-first-month-no-months": (
        changed((("first_month",), GONE), (("months",), GONE)), "missing field: first_month"),
    "first-month-with-salary": (changed((("months",), "salary")), 'first_month goes only with months "calendar"'),
    "first-month-short": (changed((("first_month",), "2026-3")), FIRST_MONTH),
    "first-month-13": (changed((("first_month",), "2025-13")), FIRST_MONTH),
    "unknown-person": (
        changed((("accounts", 0, "person"), "Sam")), "bad value of field: accounts 1 person, no such person"),
    "same-account-id": (
        changed((("accounts", 1, "name"), "main  CARD")),
        "accounts 1 and 2 have the same id: main-card, give one of them another"),
    "same-account-id-given": (
        changed((("accounts", 1, "id"), "main-card")),
        "accounts 1 and 2 have the same id: main-card, give one of them another"),
    "same-person-id": (
        changed((("people", 1, "name"), "KIM")), "people 1 and 2 have the same id: kim, change one of the names"),
    "account-name-nothing-left": (
        changed((("accounts", 0, "name"), "***")),
        "bad value of field: accounts 1 name, give the account an id"),
    "person-name-nothing-left": (changed((("people", 1, "name"), "***")), "bad value of field: people 2 name"),
    "salary-nobody": (changed(*SALARY, (("accounts", 0, "salary"), GONE)), NO_SALARY),
    "salary-second-person": (changed(*SALARY, (("accounts", 0, "person"), "Lee")), NO_SALARY),
    "bank-with-from": (changed((("accounts", 0, "from"), "2026-03-01")), "bad value of field: accounts 1 from"),
    "bank-with-amount": (changed((("accounts", 0, "amount"), "1.00")), "bad value of field: accounts 1 amount"),
    "cash-without-from": (changed((("accounts", 1, "from"), GONE)), "missing field: accounts 2 from"),
    "cash-without-amount": (changed((("accounts", 1, "amount"), GONE)), "missing field: accounts 2 amount"),
    "cash-with-token": (
        changed((("accounts", 1, "token_env"), "TOKEN_KIM")), "bad value of field: accounts 2 token_env"),
    "pasted-token": (
        changed((("accounts", 0, "id"), "acc-1"), (("accounts", 0, "token_env"), "uMadeUp-token_123")),
        "bad value of field: accounts 1 token_env"),
    "token-without-id": (
        changed((("accounts", 0, "token_env"), "TOKEN_KIM")),
        "missing field: accounts 1 id, a bank account that is loaded by token needs the id from bank-accounts"),
    "id-with-space-after": (changed((("accounts", 0, "id"), "acc-1 ")), "bad value of field: accounts 1 id"),
    "id-blank": (changed((("accounts", 0, "id"), " ")), "bad value of field: accounts 1 id"),
    "id-slash": (changed((("accounts", 0, "id"), "a/b")), "bad value of field: accounts 1 id"),
    "bank-name-blank": (changed((("people", 1, "names_in_bank"), [" "])), "bad value of field: people 2 names_in_bank"),
    "account-name-blank": (
        changed((("accounts", 0, "id"), "acc-1"), (("accounts", 0, "name"), "  ")),
        "bad value of field: accounts 1 name"),
    "cash-before-first-month": (
        changed((("accounts", 1, "from"), "2026-02-28")),
        "bad value of field: accounts 2 from, it is before the first month, 2026-03"),
    "second-cash": (
        changed((("accounts",), [CASH, CASH | {"name": "Jar"}])), "accounts 2: only one cash account is possible"),
    "category-slash": (changed((("categories",), {"A/B": []})), f"bad value of field: categories A/B, {NAME_RULE}"),
    "category-bar": (changed((("categories",), {"A|B": []})), f"bad value of field: categories A|B, {NAME_RULE}"),
    "category-61": (
        changed((("categories",), {"x" * 61: []})), f"bad value of field: categories {'x' * 61}, {NAME_RULE}"),
    "category-twice": (changed((("categories",), {"Food": [], "Food ": []})), "written twice: categories Food"),
    "debts-subcategory": (
        changed((("categories",), {"Debts": ["Sam"]})),
        "bad value of field: categories Debts, its subcategories are people"),
}


@pytest.mark.parametrize("text, message", REFUSALS.values(), ids=REFUSALS.keys())
def test_a_wrong_file_is_refused_and_nothing_is_written(store_conn, text, message):
    refused(store_conn, text, message)


@pytest.mark.parametrize("name", ["A/B", "A|B", " ", "x" * 61], ids=["slash", "bar", "blank", "61"])
def test_a_wrong_subcategory_name_is_refused(store_conn, name):
    message = refused(store_conn, changed((("categories",), {"Food": [name]})))
    assert message.startswith("bad value of field: categories ") and message.endswith(NAME_RULE)


def test_a_subcategory_twice_after_trimming_is_refused(store_conn):
    message = refused(store_conn, changed((("categories",), {"Food": ["Delivery", "Delivery "]})))
    assert message.startswith("written twice: categories ")


def test_names_of_60_characters_are_taken_and_spaces_around_them_go():
    found = parsed((("categories",), {"x" * 60: [f" {'y' * 60} "], " Food ": []}))
    assert found.categories.get("x" * 60) == ("y" * 60,)
    assert "Food" in found.categories


def test_debts_without_subcategories_is_taken():
    assert parsed((("categories",), {"Debts": []})).categories.get("Debts") == ()


def test_the_fixed_categories_follow_the_file_s_own():
    found = parsed((("categories",), {"Food": ["Groceries", "Delivery"], "Income": ["Salary"], "Transport": []}))
    assert list(found.categories.items()) == [
        ("Food", ("Groceries", "Delivery")), ("Income", ("Salary",)), ("Transport", ()),
        ("Credit", ()), ("Debts", ()), ("Investments", ()),
    ]


def test_a_base_of_uah_counts_a_usd_account():
    found = parsed((("currency",), "UAH"), (("accounts", 0, "currency"), "USD"))
    assert [a.currency for a in found.accounts] == ["USD", "UAH"]


def test_salary_months_have_no_first_month():
    assert parsed(*SALARY).settings == Settings("EUR", "salary", None, D("0.01"))


def test_months_left_out_means_calendar():
    assert parsed((("months",), GONE)).settings == Settings("EUR", "calendar", "2026-03", D("0.01"))


def test_an_account_without_a_person_is_the_first_person_s():
    assert [a.owner for a in parsed((("accounts", 0, "person"), GONE)).accounts] == ["kim", "kim"]


def test_a_token_setting_makes_the_account_pulled_always():
    found = parsed((("accounts", 0, "id"), "acc-1"), (("accounts", 0, "token_env"), "TOKEN_KIM_2"))
    assert [(a.id, a.pull, a.token_env) for a in found.accounts] == [
        ("acc-1", "always", "TOKEN_KIM_2"), ("wallet", "never", None)]


@pytest.mark.parametrize("month", ["2000-01", "2026-03"], ids=["oldest", "current"])
def test_a_first_month_inside_the_range_is_taken(month):
    assert parsed((("first_month",), month)).settings.first_month == month


@pytest.mark.parametrize("month", ["1999-12", "2026-04"], ids=["before-2000", "next-month"])
def test_a_first_month_outside_the_range_is_refused(store_conn, month):
    refused(store_conn, changed((("first_month",), month)), FIRST_MONTH)


@pytest.mark.parametrize("name, made", [
    ("Main card", "main-card"),
    ("  A -- B  ", "a-b"),
    ("Картка 2", "картка-2"),
    (unicodedata.normalize("NFD", "Йод"), "йод"),
], ids=["spaces", "runs-and-ends", "other-alphabet", "nfc"])
def test_the_id_of_an_account_is_made_from_its_name(name, made):
    assert [a.id for a in parsed((("accounts", 0, "name"), name)).accounts] == [made, "wallet"]


def test_the_id_of_a_person_is_made_the_same_way():
    found = parsed((("people", 1, "name"), "Lee  Van-Doe"))
    assert [(o.id, o.display) for o in found.owners] == [("kim", "Kim"), ("lee-van-doe", "Lee  Van-Doe")]


def test_a_given_id_is_kept_when_nothing_is_left_of_the_name():
    found = parsed((("accounts", 0, "name"), "***"), (("accounts", 0, "id"), "acc-1"))
    assert [(a.id, a.name) for a in found.accounts] == [("acc-1", "***"), ("wallet", "Wallet")]


SPEC_TODAY = date(2027, 1, 20)


def spec_file() -> str:
    return changed((("first_month",), "2027-01"), (("accounts", 1, "from"), "2027-01-01"))


def test_the_spec_s_file_gives_the_documents_with_every_default(store_conn):
    fill(store_conn, spec_file(), today=SPEC_TODAY)

    inputs = store.load_inputs(store_conn, today=SPEC_TODAY)
    assert inputs.settings == Settings("EUR", "calendar", "2027-01", D("0.01"))
    assert inputs.owners == (Owner("kim", "Kim", (), True), Owner("lee", "Lee", ("Lee Doe",), False))
    assert inputs.accounts == (
        Account(
            id="main-card", name="Main card", currency="EUR", owner="kim", role="income", include=True,
            cash_from=None, fx_income_floor_step=D("0.01"), cash_opening=None, kind="bank", pull="never"),
        Account(
            id="wallet", name="Wallet", currency="EUR", owner="kim", role="spending", include=True,
            cash_from=date(2027, 1, 1), fx_income_floor_step=D("0.01"), cash_opening=D("120.00"), kind="cash",
            pull="never"),
    )
    assert store.load_category_names(store_conn) == {"Food", "Transport", "Credit", "Debts", "Income", "Investments"}
    assert store.load_category_colours(store_conn) == {}
    assert [(c, n) for c, n, _ in mongo.load_subcategories(store_conn)] == [("Food", "Delivery"), ("Food", "Groceries")]
    for name in ("transactions", "rules", "rulings", "plan_lines", "transfers", "cash_edits", "fx_rates"):
        assert store_conn.db[name].count_documents({}) == 0, name


ROWS_THAT_FILL = {
    "owners": {"id": "sam", "display": "Sam", "counterparty_strings": [], "budget": True},
    "accounts": {
        "id": "acc-old", "name": "Old", "currency": "UAH", "owner": "sam", "role": "spending", "include": True,
        "cash_from": None, "fx_income_floor_step": D("5"), "cash_opening": None, "kind": "bank",
        "opening_balance": None, "note": None},
    "transactions": {
        "id": "t-old", "account_id": "acc-old", "date": date(2026, 3, 2), "time": datetime(2026, 3, 2, 9, 0),
        "amount": D("1.00"), "currency": "UAH", "direction": "expense", "mcc": None, "description": "made-up shop",
        "comment": "", "source": "bank"},
    "plan_lines": {
        "id": "p-old", "budget_month": "2026-03", "category": "Food", "subcategory": "", "currency": "UAH",
        "amount": D("1.00"), "source": None, "handed_over": False, "due_day": None, "closed": False,
        "due_prev_month": False},
}


@pytest.fixture(params=ROWS_THAT_FILL)
def filled(store_conn, request):
    collection = request.param
    store_conn.db[collection].insert_one(store.to_document(collection, ROWS_THAT_FILL[collection]).document)
    return store_conn


@pytest.mark.parametrize("dry_run", [False, True], ids=["write", "dry-run"])
def test_a_filled_database_is_refused(filled, dry_run):
    before = whole_store(filled)
    with pytest.raises(EntryRefused) as refusal:
        fill(filled, changed(), dry_run=dry_run)
    assert str(refusal.value) == FILLED
    assert whole_store(filled) == before


def test_categories_already_there_stay_and_the_file_s_are_added(store_conn):
    food = {"_id": "Food", "name": "Food", "colour": "#112233", "created_by": "operator"}
    store_conn.db.categories.insert_one(dict(food))
    fill(store_conn, changed())
    assert store_conn.db.categories.find_one({"_id": "Food"}) == food
    assert store.load_category_names(store_conn) == {"Food", "Transport", "Credit", "Debts", "Income", "Investments"}
    assert [n for c, n, _ in mongo.load_subcategories(store_conn) if c == "Food"] == ["Delivery", "Groceries"]


def test_a_second_setup_is_refused(store_conn):
    fill(store_conn, changed())
    refused(store_conn, changed(), FILLED)


def test_a_dry_run_writes_nothing_and_the_same_file_can_then_be_written(store_conn):
    before = whole_store(store_conn)
    fill(store_conn, changed(), dry_run=True)
    assert whole_store(store_conn) == before
    fill(store_conn, changed())
    assert store_conn.db.owners.count_documents({}) == 2


@pytest.mark.parametrize("mark", ["not_live", "loading"])
def test_a_database_closed_to_changes_is_refused(store_conn, mark):
    put_mark(store_conn, mark)
    before = whole_store(store_conn)
    with pytest.raises(store.NotLive):
        fill(store_conn, changed())
    assert whole_store(store_conn) == before


def test_a_failure_in_the_middle_of_the_write_leaves_nothing(store_conn, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("made-up failure")

    monkeypatch.setattr(mongo, "_write_difference", broken)  # after the input rows, inside their transaction
    before = whole_store(store_conn)
    with pytest.raises(RuntimeError, match="made-up failure"):
        fill(store_conn, changed())
    assert whole_store(store_conn) == before


def test_a_file_without_categories_creates_only_the_fixed_ones(store_conn):
    fill(store_conn, changed((("categories",), GONE)))
    assert store.load_category_names(store_conn) == {"Credit", "Debts", "Income", "Investments"}
    assert mongo.load_subcategories(store_conn) == ()


def test_a_subcategory_already_there_stays_as_it_is(store_conn):
    store_conn.db.categories.insert_one({"_id": "Food", "name": "Food", "colour": None, "created_by": "operator"})
    groceries = {"_id": "Food|Groceries", "category": "Food", "name": "Groceries", "created_at": datetime(2025, 1, 2)}
    store_conn.db.subcategories.insert_one(dict(groceries))
    fill(store_conn, changed())
    assert store_conn.db.owners.count_documents({}) == 2
    assert store_conn.db.subcategories.find_one({"_id": "Food|Groceries"}) == groceries
    assert [n for c, n, _ in mongo.load_subcategories(store_conn) if c == "Food"] == ["Delivery", "Groceries"]


def test_a_setup_that_loses_a_race_is_refused(store_conn, monkeypatch):
    other = changed((("people",), [{"name": "Sam"}]), (("accounts",), [{"name": "Other", "kind": "bank"}]),
                    (("categories",), GONE))
    save, won = store.save, []

    def save_after_the_other(conn, **kwargs):
        if not won:
            won.append(True)
            fill(conn, other)
            won.append(whole_store(conn))
        return save(conn, **kwargs)

    monkeypatch.setattr(store, "save", save_after_the_other)
    with pytest.raises(EntryRefused) as refusal:
        fill(store_conn, changed())
    assert str(refusal.value) == FILLED
    assert whole_store(store_conn) == won[1]
    assert [d["_id"] for d in store_conn.db.owners.find()] == ["sam"]


@pytest.mark.parametrize("change, message", [
    ((("people", 1, "names_in_bank"), [5]), "bad value of field: people 2 names_in_bank"),
    ((("categories",), {"Food": "Groceries"}), "wrong type of field: categories Food"),
], ids=["bank-name", "subcategories-not-a-list"])
def test_a_wrong_list_is_refused(store_conn, change, message):
    refused(store_conn, changed(change), message)


@pytest.mark.parametrize("day", ["2026-03-01", "2026-03-20"], ids=["first-day", "today"])
def test_cash_from_the_first_month_on_is_taken(day):
    assert parsed((("accounts", 1, "from"), day)).accounts[1].cash_from == date.fromisoformat(day)


def test_salary_months_are_written_and_the_check_is_clean(store_conn):
    fill(store_conn, changed(*SALARY))
    assert store.load_settings(store_conn) == Settings("EUR", "salary", None, D("0.01"))
    differences = check(store_conn, today=TODAY).values()
    assert not [d for d in differences if d.missing or d.extra or d.changed]
