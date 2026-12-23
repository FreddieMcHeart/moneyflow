"""The documents a build is stored as: derived from the ledger and the inputs, rounded, checked and encoded."""

from collections import Counter
from collections.abc import Iterable
from dataclasses import replace
from decimal import Decimal

from moneyflow.core.model import Inputs, Ledger, LedgerEntry
from moneyflow.core.reports import MonthSummary
from moneyflow.core.totals import AccountTotal, TotalCell, account_totals, month_totals
from moneyflow.core.transfers import expand
from moneyflow.storage import mongo
from moneyflow.storage.mongo_checks import check_ledger

_SUMMARY_MONEY = ("income", "total_actual")


def _entry_doc(e: LedgerEntry) -> dict:
    return {
        "_id": f"{e.transaction_id}|{e.part}", "transaction_id": e.transaction_id, "part": e.part, "date": e.date,
        "account_id": e.account_id, "category": e.category, "subcategory": e.subcategory or "", "amount": e.amount,
        "currency": e.currency, "status": e.status, "reason": e.reason, "decided_by": e.decided_by,
        "direction": e.direction, "via": e.via, "budget_month": e.budget_month, "amount_uah": e.amount_uah,
        "rate": e.rate, "rate_kind": e.rate_kind,
    }


def _ruling_owners(inputs: Inputs) -> dict[str, str]:
    """Transaction id to the created_by of its category ruling; "import" wins when a transaction has both."""
    owners: dict[str, str] = {}
    for ruling in inputs.rulings:
        if ruling.kind == "category" and owners.get(ruling.transaction_id) != "import":
            owners[ruling.transaction_id] = ruling.created_by
    return owners


def _entry_docs(ledger: Ledger, inputs: Inputs) -> list[dict]:
    """The entry documents with the copies the transactions page needs, so it reads no other collection.

    An entry of an unknown transaction gets no text and no time; `check_ledger` refuses it.
    """
    transactions = {t.id: t for t in expand(inputs).transactions}  # transfers and cash edits have minted ones
    owners = _ruling_owners(inputs)
    parts = Counter(e.transaction_id for e in ledger)
    docs = []
    for e in ledger:
        t = transactions.get(e.transaction_id)
        docs.append(_entry_doc(e) | {
            "description": t and t.description,
            "comment": t and (t.comment or ""),  # a transfer with no note is minted with none
            "time": t and mongo._instant(t.time),
            "mcc": t and t.mcc, "whole_row": parts[e.transaction_id] == 1 and e.part == 0,
            "ruling_owner": owners.get(e.transaction_id),
        })
    return docs


def _summary_docs(s: MonthSummary) -> list[dict]:
    """Only what stays the same on any day: nothing about the open cycle or the days left."""
    return [
        {
            "_id": f"{s.budget_month}|{currency}", "budget_month": s.budget_month, "currency": currency,
            "income": s.income.get(currency, Decimal(0)), "total_actual": s.total_actual.get(currency, Decimal(0)),
            "cycle_start": s.cycle_start, "cycle_end": s.cycle_end,
        }
        for currency in sorted(set(s.income) | set(s.total_actual))
    ]


def _encode_entry(doc: dict) -> dict:
    return doc | {
        "date": mongo._day(doc["date"]), "amount": mongo._money(doc["amount"]),
        "amount_uah": mongo._money(doc["amount_uah"]), "rate": mongo._rate(doc["rate"]),
    }


def _encode_summary(doc: dict) -> dict:
    return doc | {
        "income": mongo._money(doc["income"]), "total_actual": mongo._money(doc["total_actual"]),
        "cycle_start": mongo._day(doc["cycle_start"]), "cycle_end": mongo._day(doc["cycle_end"]),
    }


def _cell_doc(c: TotalCell) -> dict:
    return {
        "category": c.category, "subcategory": c.subcategory or "", "currency": c.currency,
        "spent": mongo._money(c.spent), "spent_uah": mongo._money(c.spent_uah), "spent_count": c.spent_count,
        "income": mongo._money(c.income), "income_uah": mongo._money(c.income_uah), "income_count": c.income_count,
        "last_kept": mongo._day(c.last_kept),
    }


def _month_docs(ledger: Ledger) -> list[dict]:
    return [
        {"_id": month or "none", "cells": [_cell_doc(c) for c in cells]}
        for month, cells in month_totals(ledger).items()
    ]


def _account_doc(total: AccountTotal) -> dict:
    """Only the fields of the account's kind."""
    if total.kind == "debt":
        return {"_id": total.account_id, "moved": mongo._money(total.moved)}
    if total.kind == "investment":
        return {
            "_id": total.account_id, "contributed": mongo._money(total.contributed),
            "withdrawn": mongo._money(total.withdrawn),
        }
    days = [{"date": mongo._day(day), "amount": mongo._money(amount)} for day, amount in total.days or ()]
    return {"_id": total.account_id, "days": days}


def result_documents(ledger: Ledger, *, summaries: Iterable[MonthSummary], inputs: Inputs) -> mongo.Results:
    """The documents to be stored: rounded, checked and encoded, or StoreRefused.

    The totals add up the rounded rows, so they agree with the stored entries to the cent.
    """
    rounded = tuple(replace(e, amount=mongo._cents(e.amount), amount_uah=mongo._cents(e.amount_uah)) for e in ledger)
    entries = _entry_docs(rounded, inputs)
    rows = [mongo._rounded(doc, _SUMMARY_MONEY) for s in summaries for doc in _summary_docs(s)]
    check_ledger(entries, rows, **mongo.references(inputs))  # first: the totals need whole rows
    return {
        "ledger_entries": [_encode_entry(d) for d in entries],
        "month_summaries": [_encode_summary(d) for d in rows],
        "month_totals": _month_docs(rounded),
        "account_totals": [_account_doc(t) for t in account_totals(rounded, inputs)],
    }
