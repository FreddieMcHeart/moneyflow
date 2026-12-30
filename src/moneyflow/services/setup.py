"""Filling an empty database from the file a person wrote."""

import json
import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime
from decimal import Decimal

from pymongo.client_session import ClientSession

from moneyflow.core.cash_edits import INCOME
from moneyflow.core.cycles import parse_day
from moneyflow.core.kinds import debt, investment
from moneyflow.core.model import Account, Inputs, Owner, Settings, StoredDocument
from moneyflow.core.names import FIXED_CATEGORIES, BadName, clean_name
from moneyflow.services.change import Proposed, change, current, no_check
from moneyflow.services.entry_checks import EntryRefused, bad, day, fields, money
from moneyflow.storage import store
from moneyflow.storage.mongo_checks import CURRENCY_PATTERN

_FIXED = FIXED_CATEGORIES | {INCOME, investment.CATEGORY}
_STEP = Decimal("0.01")
_OLDEST_MONTH = "2000-01"
_SETTING_NAME = re.compile(r"[A-Z][A-Z0-9_]*")
_ACCOUNT_ID = re.compile(r"[\w-]+")  # it goes into a file name and into the bank's address
_CASH_FIELDS = ("from", "amount")
_FILE = {
    "currency": (str, True), "months": (str, False), "first_month": (str, False), "people": (list, True),
    "accounts": (list, True), "categories": (dict, False),
}
_PERSON = {"name": (str, True), "names_in_bank": (list, False)}
_ACCOUNT = {
    "name": (str, True), "person": (str, False), "kind": (str, True), "currency": (str, False), "id": (str, False),
    "salary": (bool, False), "token_env": (str, False), "from": (str, False), "amount": (str, False),
}


@dataclass(frozen=True)
class Setup:
    settings: Settings
    owners: tuple[Owner, ...]
    accounts: tuple[Account, ...]
    categories: Mapping[str, tuple[str, ...]]  # with the four fixed names, in the file's order, then the missing ones


def is_setting_name(text: str) -> bool:
    """Whether the text can name a setting; a pasted token can't."""
    return _SETTING_NAME.fullmatch(text) is not None


def _once(pairs: list[tuple[str, object]]) -> dict:
    found: dict = {}
    for name, value in pairs:
        if name in found:
            raise EntryRefused(f"written twice in one object: {name}")
        found[name] = value
    return found


def _json(text: str) -> object:
    try:
        return json.loads(text, object_pairs_hook=_once)
    except json.JSONDecodeError as error:
        raise EntryRefused(f"the file is not JSON: line {error.lineno}, column {error.colno}") from error


def _first_month(value: str | None, months: str, today: date) -> str | None:
    if months == "salary":
        if value is not None:
            raise EntryRefused('first_month goes only with months "calendar"')
        return None
    if value is None:
        raise EntryRefused("missing field: first_month")
    newest = f"{today:%Y-%m}"
    if parse_day(f"{value}-01") is None or not _OLDEST_MONTH <= value <= newest:
        raise EntryRefused(f"{bad('first_month')}, write a month from {_OLDEST_MONTH} to {newest}")
    return value


def _settings(entry: dict, today: date) -> Settings:
    if not re.fullmatch(CURRENCY_PATTERN, entry["currency"]):
        raise bad("currency")
    months = "calendar" if entry["months"] is None else entry["months"]
    if months not in ("salary", "calendar"):
        raise bad("months")
    return Settings(entry["currency"], months, _first_month(entry["first_month"], months, today), _STEP)


def _id_of(name: str) -> str:
    """Small letters and digits of any alphabet, one hyphen for every run of anything else."""
    return re.sub(r"[\W_]+", "-", unicodedata.normalize("NFC", name).lower()).strip("-")


def _person(raw: object, number: int) -> Owner:
    where = f"people {number} "
    entry = fields(raw, _PERSON, where)
    bank_names = entry["names_in_bank"] or []
    if any(type(text) is not str or not text.strip() for text in bank_names):
        raise bad(f"{where}names_in_bank")
    person_id = _id_of(entry["name"])
    if not person_id:
        raise bad(f"{where}name")
    return Owner(person_id, entry["name"], tuple(bank_names), number == 1)


def _refuse_same_id(what: str, ids: Sequence[str], advice: str) -> None:
    for number, one in enumerate(ids, 1):
        first = ids.index(one) + 1
        if first != number:
            raise EntryRefused(f"{what} {first} and {number} have the same id: {one}, {advice}")


def _owner_of(person: str | None, owners: Sequence[Owner], where: str) -> str:
    if person is None:
        return owners[0].id
    for owner in owners:
        if owner.display == person:
            return owner.id
    raise EntryRefused(f"{bad(where + 'person')}, no such person")


def _currency_of(currency: str | None, settings: Settings, where: str) -> str:
    if currency is None:
        return settings.base_currency
    if currency not in settings.currencies:
        only = " and ".join(settings.currencies)
        raise EntryRefused(f"{bad(where + 'currency')}, {currency} can't be counted here, only {only}")
    return currency


def _cash(entry: dict, settings: Settings, where: str) -> tuple[date | None, Decimal | None]:
    """A cash account needs both cash fields, a bank account takes neither."""
    if entry["kind"] == "bank":
        for name in _CASH_FIELDS:
            if entry[name] is not None:
                raise bad(where + name)
        return None, None
    for name in _CASH_FIELDS:
        if entry[name] is None:
            raise EntryRefused(f"missing field: {where}{name}")
    start = day(entry["from"], f"{where}from")
    if settings.first_month and start[:7] < settings.first_month:  # cash spent before it would not be subtracted
        raise EntryRefused(f"{bad(where + 'from')}, it is before the first month, {settings.first_month}")
    return date.fromisoformat(start), Decimal(money(entry["amount"], f"{where}amount", zero=True))


def _token(entry: dict, where: str) -> str | None:
    name = entry["token_env"]
    if name is None:
        return None
    if entry["kind"] == "cash" or not is_setting_name(name):
        raise bad(f"{where}token_env")
    if entry["id"] is None:
        raise EntryRefused(
            f"missing field: {where}id, a bank account that is loaded by token needs the id from bank-accounts")
    return name


def _account_id(entry: dict, where: str) -> str:
    if entry["id"] is not None:
        if not _ACCOUNT_ID.fullmatch(entry["id"]):
            raise bad(f"{where}id")
        return entry["id"]
    account_id = _id_of(entry["name"])
    if not account_id:
        raise EntryRefused(f"{bad(where + 'name')}, give the account an id")
    return account_id


def _account(raw: object, number: int, settings: Settings, owners: Sequence[Owner]) -> Account:
    where = f"accounts {number} "
    entry = fields(raw, _ACCOUNT, where)
    if entry["kind"] not in ("bank", "cash"):
        raise bad(f"{where}kind")
    if not entry["name"].strip():
        raise bad(f"{where}name")
    cash_from, cash_opening = _cash(entry, settings, where)
    token_env = _token(entry, where)
    return Account(
        id=_account_id(entry, where), name=entry["name"],
        currency=_currency_of(entry["currency"], settings, where), owner=_owner_of(entry["person"], owners, where),
        role="income" if entry["salary"] else "spending", include=True, cash_from=cash_from,
        fx_income_floor_step=_STEP, cash_opening=cash_opening, kind=entry["kind"],
        pull="always" if token_env else "never", token_env=token_env,
    )


def _accounts(raw: list, settings: Settings, owners: Sequence[Owner]) -> tuple[Account, ...]:
    found = tuple(_account(one, number, settings, owners) for number, one in enumerate(raw, 1))
    _refuse_same_id("accounts", [a.id for a in found], "give one of them another")
    cash = [number for number, a in enumerate(found, 1) if a.kind == "cash"]
    if len(cash) > 1:
        raise EntryRefused(f"accounts {cash[1]}: only one cash account is possible")
    if settings.months == "salary" and not any(a.role == "income" and a.owner == owners[0].id for a in found):
        raise EntryRefused('months "salary" needs an account with "salary": true of the first person')
    return found


def _name(raw: object, where: str) -> str:
    try:
        return clean_name(raw)
    except BadName as refusal:
        raise EntryRefused(f"{bad(where)}, {refusal}") from refusal


def _unique_names(raw: Sequence[object], where: str) -> tuple[str, ...]:
    """The names trimmed; `where` goes before each in a refusal."""
    found: list[str] = []
    for one in raw:
        name = _name(one, f"{where}{one}")
        if name in found:
            raise EntryRefused(f"written twice: {where}{name}")
        found.append(name)
    return tuple(found)


def _subcategories(category: str, raw: object) -> tuple[str, ...]:
    if not isinstance(raw, list):
        raise EntryRefused(f"wrong type of field: categories {category}")
    if raw and category == debt.CATEGORY:
        raise EntryRefused(f"{bad(f'categories {category}')}, its subcategories are people")
    return _unique_names(raw, f"categories {category} ")


def _categories(raw: dict) -> dict[str, tuple[str, ...]]:
    names = _unique_names(tuple(raw), "categories ")
    found = {name: _subcategories(name, subs) for name, subs in zip(names, raw.values(), strict=True)}
    return found | {name: () for name in sorted(_FIXED - found.keys())}


def parse(text: str, *, today: date) -> Setup:
    """EntryRefused names the field."""
    entry = fields(_json(text), _FILE)
    settings = _settings(entry, today)
    for name in ("people", "accounts"):
        if not entry[name]:
            raise bad(name)
    owners = tuple(_person(one, number) for number, one in enumerate(entry["people"], 1))
    _refuse_same_id("people", [o.id for o in owners], "change one of the names")
    accounts = _accounts(entry["accounts"], settings, owners)
    return Setup(settings, owners, accounts, _categories(entry["categories"] or {}))


def _owner_document(owner: Owner) -> StoredDocument:
    return store.to_document("owners", {
        "id": owner.id, "display": owner.display, "counterparty_strings": list(owner.counterparty_strings),
        "budget": owner.budget,
    })


def _account_document(account: Account) -> StoredDocument:
    return store.to_document("accounts", vars(account) | {"opening_balance": None, "note": None})


def _category_documents(
    categories: Mapping[str, tuple[str, ...]], conn: store.Connection, now: datetime
) -> list[StoredDocument]:
    """The categories and subcategories that aren't stored yet; a stored one stays as it is."""
    names = store.load_category_names(conn)
    pairs = {(category, name) for category, name, _ in store.load_subcategories(conn)}
    new = [
        store.to_document("categories", {"id": name, "name": name, "colour": None, "created_by": "operator"})
        for name in categories if name not in names
    ]
    return new + [
        StoredDocument(
            "subcategories", {"_id": f"{category}|{name}", "category": category, "name": name, "created_at": now})
        for category, subs in categories.items() for name in subs if (category, name) not in pairs
    ]


def _filled(conn: store.Connection, inputs: Inputs) -> bool:
    return bool(inputs.owners or inputs.accounts or inputs.transactions or store.load_plan_lines(conn))


def fill(conn: store.Connection, setup: Setup, *, today: date, now: datetime, dry_run: bool) -> None:
    """EntryRefused when the database is filled."""

    def propose(inputs: Inputs) -> Proposed[None]:
        if _filled(conn, inputs):
            raise EntryRefused("the database is not empty, setup fills only an empty one")
        documents = (
            *map(_owner_document, setup.owners), *map(_account_document, setup.accounts),
            *_category_documents(setup.categories, conn, now),
        )

        def write(session: ClientSession) -> None:
            store.put_settings(conn, setup.settings, session=session)
            store.replace_documents(conn, (), documents, session=session)

        proposed = replace(
            store.with_documents(inputs, (), documents),
            settings=setup.settings, categories=inputs.categories | set(setup.categories),
        )
        return Proposed(proposed, write, no_check)

    (current if dry_run else change)(conn, propose, today=today)


def _person_line(owner: Owner) -> str:
    bank_names = f", names in bank: {', '.join(owner.counterparty_strings)}" if owner.counterparty_strings else ""
    return f"person {owner.id}: {owner.display}{', budget' if owner.budget else ''}{bank_names}"


def _account_line(account: Account) -> str:
    cash = f", from {account.cash_from} with {account.cash_opening}" if account.kind == "cash" else ""
    token = f", token setting {account.token_env}" if account.token_env else ""
    return (
        f"account {account.id}: {account.name}, {account.kind}, {account.currency}, {account.role}, "
        f"person {account.owner}{cash}{token}"
    )


def lines(setup: Setup) -> tuple[str, ...]:
    """What is written, for people."""
    settings = setup.settings
    first = f" from {settings.first_month}" if settings.first_month else ""
    return (
        f"currency {settings.base_currency}, months {settings.months}{first}",
        *map(_person_line, setup.owners),
        *map(_account_line, setup.accounts),
        *(f"category {name}: {', '.join(subs)}".removesuffix(": ") for name, subs in setup.categories.items()),
    )
