"""Synthetic builders shared by the core stage tests."""

from datetime import date, datetime
from decimal import Decimal

from moneyflow.core.model import NO_SETTINGS, Account, FxRate, Inputs, Owner, Rule, Ruling, Settings, Transaction

TODAY = date(2026, 1, 31)


def account(
    id: str = "acc1", currency: str = "UAH", include: bool = True, role: str = "main", income_floor_step: str = "5",
    kind: str = "bank", cash_from: date | None = None,
) -> Account:
    return Account(id=id, name=id, currency=currency, owner="o", role=role, include=include, cash_from=cash_from,
                   fx_income_floor_step=Decimal(income_floor_step), cash_opening=None, kind=kind)


def debt_account(id: str = "alice", name: str = "Alice", opening_balance: str = "0") -> Account:
    """A debt account with the values of spec lead default 1 (MF-36)."""
    return Account(id=id, name=name, currency="UAH", owner="o", role="debt", include=False, cash_from=None,
                   fx_income_floor_step=Decimal("1"), cash_opening=None, kind="debt",
                   opening_balance=Decimal(opening_balance))


def investment_account(id: str = "fund", name: str = "Fund", opening_balance: str = "0") -> Account:
    """An investment account with the values of MF-40 spec 3.7."""
    return Account(id=id, name=name, currency="UAH", owner="o", role="investment", include=False, cash_from=None,
                   fx_income_floor_step=Decimal("1"), cash_opening=None, kind="investment",
                   opening_balance=Decimal(opening_balance))


def owner(id: str = "o", budget: bool = True, counterparty_strings: tuple[str, ...] = ()) -> Owner:
    return Owner(id=id, display=id, counterparty_strings=counterparty_strings, budget=budget)


def tx(
    id: str = "t1",
    account_id: str = "acc1",
    amount: str = "10.00",
    currency: str = "UAH",
    direction: str = "expense",
    description: str = "shop",
    day: int = 1,
    source: str = "bank",
    month: int = 1,
    hour: int = 12,
    comment: str = "",
) -> Transaction:
    return Transaction(
        id=id,
        account_id=account_id,
        date=date(2026, month, day),
        time=datetime(2026, month, day, hour, 0),
        amount=Decimal(amount),
        currency=currency,
        direction=direction,  # type: ignore[arg-type]
        mcc=None,
        description=description,
        comment=comment,
        source=source,  # type: ignore[arg-type]
    )


def rule(id: str, priority: int, ordinal: int, category: str, subcategory: str | None = None, **match: object) -> Rule:
    return Rule(
        id=id,
        kind="categorize",
        priority=priority,
        ordinal=ordinal,
        match=match,
        result={"category": category, "subcategory": subcategory},
        active=True,
        created_by="test",
    )


def ruling(id: str, transaction_id: str, category: str, subcategory: str | None = None) -> Ruling:
    return Ruling(
        id=id,
        transaction_id=transaction_id,
        kind="category",
        payload={"category": category, "subcategory": subcategory},
        created_by="test",
    )


def exclude_ruling(id: str, transaction_id: str, reason: str) -> Ruling:
    return Ruling(id=id, transaction_id=transaction_id, kind="exclude", payload={"reason": reason, "note": None}, created_by="test")


def white_card_ruling(id: str, transaction_id: str) -> Ruling:
    return Ruling(id=id, transaction_id=transaction_id, kind="white_card", payload={}, created_by="test")


def split_ruling(
    transaction_id: str,
    n: int,
    amount: str,
    category: str,
    subcategory: str | None = None,
    label: str | None = None,
    date: str | None = None,
) -> Ruling:
    payload = {"amount": amount, "category": category, "subcategory": subcategory, "label": label, "date": date}
    return Ruling(id=f"split:{transaction_id}:{n}", transaction_id=transaction_id, kind="split", payload=payload, created_by="test")


def reimbursement_ruling(transaction_id: str, category: str, id: str | None = None) -> Ruling:
    return Ruling(
        id=id or f"reimbursement:{transaction_id}",
        transaction_id=transaction_id,
        kind="reimbursement",
        payload={"category": category},
        created_by="test",
    )


def debt_ruling(transaction_id: str, person: str = "alice", kind: str = "lent", id: str | None = None) -> Ruling:
    return Ruling(
        id=id or f"debt:{transaction_id}",
        transaction_id=transaction_id,
        kind="debt",
        payload={"person": person, "kind": kind},
        created_by="test",
    )


def attribute_ruling(transaction_id: str, month: str | None) -> Ruling:
    return Ruling(
        id=f"attribute:{transaction_id}",
        transaction_id=transaction_id,
        kind="attribute",
        payload={"budget_month": month},
        created_by="test",
    )


def counted_on_ruling(transaction_id: str, day: str | None, part: int | str | None = None) -> Ruling:
    suffix = "" if part is None else f":{part}"
    return Ruling(
        id=f"counted_on:{transaction_id}{suffix}",
        transaction_id=transaction_id,
        kind="counted_on",
        payload={"date": day, "part": None if part is None else str(part)},
        created_by="test",
    )


def fx_rate(day: int, rate: str, kind: str = "official", id: str | None = None, month: int = 1) -> FxRate:
    return FxRate(id=id or f"{kind}-{month}-{day}", date=date(2026, month, day), rate=Decimal(rate), kind=kind, method="test")  # type: ignore[arg-type]


def inputs(
    transactions: tuple[Transaction, ...] = (),
    rules: tuple[Rule, ...] = (),
    rulings: tuple[Ruling, ...] = (),
    accounts: tuple[Account, ...] = (),
    categories: frozenset[str] = frozenset({"food", "misc"}),
    owners: tuple[Owner, ...] = (),
    fx_rates: tuple[FxRate, ...] = (),
    settings: Settings = NO_SETTINGS,
) -> Inputs:
    return Inputs(
        owners=owners or (owner(),),
        accounts=accounts or (account(),),
        transactions=transactions,
        rules=rules,
        rulings=rulings,
        categories=categories,
        fx_rates=fx_rates,
        today=TODAY,
        transfers=(),
        cash_edits=(),
        settings=settings,
    )
