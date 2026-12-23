"""Readers for the old repo's data files. Every reader is read-only and builds core model objects."""

import ast
import csv
import itertools
import json
import re
from collections import Counter
from datetime import UTC, date, datetime, time
from decimal import Decimal
from pathlib import Path

import yaml

from moneyflow.core.cycles import is_part, parse_day
from moneyflow.core.model import Account, BalanceRate, BankBalance, FxRate, Owner, Rule, Ruling, Transaction

_DIRECTIONS = ("income", "expense")
_AMOUNT_KEYS = ("amount_lt", "amount_gte")
_DEFAULT_FLOOR_STEP = Decimal("5")
_FOP_FLOOR_STEP = Decimal("100")


def _load(path: Path) -> dict:
    with open(path, encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def read_accounts(path: Path) -> tuple[Account, ...]:
    """The accounts of the old accounts.yaml. `cash_from`, `cash_opening` and the FX floor step come from the
    old `finance/` sources (`read_cash`, `read_fx_floor_steps`); the importer sets them."""
    return tuple(
        Account(
            id=str(a["id"]), name=str(a["name"]), currency=str(a["currency"]),
            owner=str(a["owner"]), role=str(a["role"]), include=bool(a["include"]),
            cash_from=None,
            fx_income_floor_step=_DEFAULT_FLOOR_STEP, cash_opening=None, kind="bank",
        )
        for a in _load(path)["accounts"]
    )


def read_categories(path: Path) -> frozenset[str]:
    return frozenset(str(c["name"]) for c in _load(path)["categories"])


_COLOUR = re.compile(r"#[0-9a-f]{6}")


def read_category_colours(path: Path) -> dict[str, str]:
    """name -> colour for the entries that carry a `colour` key; a present value must be a #rrggbb string."""
    colours: dict[str, str] = {}
    for c in _load(path)["categories"]:
        if "colour" not in c:
            continue
        value = c["colour"]
        if not isinstance(value, str) or _COLOUR.fullmatch(value) is None:
            raise ValueError(f"category {c['name']!s}: colour must be a quoted lower-case #rrggbb string")
        colours[str(c["name"])] = value
    return colours


def _match(raw: dict) -> dict[str, object]:
    """Amount thresholds are stored as strings so no float ever reaches the database."""
    return {k: (str(v) if k in _AMOUNT_KEYS else v) for k, v in raw.items()}


def read_rules(path: Path) -> tuple[Rule, ...]:
    return tuple(
        Rule(
            id=str(r["name"]), kind="categorize", priority=int(r["priority"]), ordinal=i,
            match=_match(r["match"]),
            result={"category": r["category"], "subcategory": r.get("subcategory")},
            active=True, created_by="import",
        )
        for i, r in enumerate(_load(path)["rules"])
    )


def _utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        return parsed
    return parsed.astimezone(UTC).replace(tzinfo=None)


def _transaction(row: dict, account: Account) -> Transaction:
    tid = row["id"]
    amount = Decimal(row["amount_uah"] if "amount_uah" in row else row["amount"])
    if amount < 0:
        raise ValueError(f"negative amount (transaction {tid})")
    if row["direction"] not in _DIRECTIONS:
        raise ValueError(f"direction {row['direction']!r} is not income or expense (transaction {tid})")
    declared = (row.get("currency") or "").strip()
    if declared and declared != account.currency:
        raise ValueError(f"currency {declared!r} differs from account {account.id} ({account.currency}) (transaction {tid})")
    return Transaction(
        id=tid, account_id=account.id, date=date.fromisoformat(row["date"]), time=_utc(row["time"]),
        amount=amount, currency=account.currency, direction=row["direction"],
        mcc=int(row["mcc"]) if row["mcc"] else None,
        description=row["description"], comment=row["comment"], source="bank",
    )


def _file_rows(path: Path, accounts: dict[str, Account]) -> list[Transaction]:
    account_id = path.name.rsplit("_", 2)[0]
    if account_id not in accounts:
        raise ValueError(f"raw file {path.name} belongs to unknown account {account_id!r}")
    with open(path, encoding="utf-8", newline="") as handle:
        return [_transaction(row, accounts[account_id]) for row in csv.DictReader(handle)]


def read_raw(directory: Path, accounts: tuple[Account, ...]) -> tuple[Transaction, ...]:
    """`directory/*.csv`, no recursion. Last copy of an id wins; ids whose copies differ are printed."""
    by_id = {a.id: a for a in accounts}
    kept: dict[str, Transaction] = {}
    differing: list[str] = []
    for path in sorted(Path(directory).glob("*.csv")):
        for t in _file_rows(path, by_id):
            if t.id in kept and kept[t.id] != t and t.id not in differing:
                differing.append(t.id)
            kept[t.id] = t
    print(f"differing duplicates: {len(differing)}")
    for tid in differing:
        print(f"  {tid}")
    return tuple(kept.values())


def read_owners(path: Path) -> tuple[Owner, ...]:
    """`owners:` and `budget_owner:` of the old accounts.yaml; exactly one owner gets `budget=True`."""
    doc = _load(path)
    owners = doc.get("owners")
    if not owners:
        raise ValueError("owners: missing in accounts.yaml")
    budget = doc.get("budget_owner")
    if budget not in owners:
        raise ValueError(f"budget_owner {budget!r} is not a key of owners: in the old accounts.yaml")
    return tuple(
        Owner(
            id=str(key), display=str(o["display"]),
            counterparty_strings=tuple(str(s) for s in (o.get("counterparty_strings") or ())),
            budget=key == budget,
        )
        for key, o in owners.items()
    )


def _constants(path: Path) -> dict[str, ast.expr]:
    """Module-level `NAME = <expr>` assignments of an old source file, parsed and never executed."""
    out: dict[str, ast.expr] = {}
    for node in ast.parse(Path(path).read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            out[node.targets[0].id] = node.value
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value is not None:
            out[node.target.id] = node.value
    return out


def _constant(constants: dict[str, ast.expr], name: str, path: Path) -> ast.expr:
    if name not in constants:
        raise ValueError(f"{name} not found in {Path(path).name} of the old repo")
    return constants[name]


def _decimal_call(node: ast.expr, name: str) -> Decimal:
    if not (isinstance(node, ast.Call) and getattr(node.func, "id", None) == "Decimal" and len(node.args) == 1):
        raise ValueError(f"{name} is not a Decimal(...) call in the old cash.py")
    return Decimal(str(ast.literal_eval(node.args[0])))


def read_cash(cash_source: Path) -> tuple[str, date, Decimal]:
    """The cash account id, its cutover date and its opening balance, read from the old `finance/cash.py` source."""
    constants = _constants(cash_source)
    account = ast.literal_eval(_constant(constants, "CASH_ACCOUNT", cash_source))
    call = _constant(constants, "CASH_CUTOVER", cash_source)
    if not (isinstance(call, ast.Call) and getattr(call.func, "id", None) == "date"):
        raise ValueError("CASH_CUTOVER is not a date(...) call in the old cash.py")
    opening = _decimal_call(_constant(constants, "CASH_OPENING", cash_source), "CASH_OPENING")
    return str(account), date(*(ast.literal_eval(a) for a in call.args)), opening


def read_fx_floor_steps(fx_source: Path, accounts: tuple[Account, ...]) -> dict[str, Decimal]:
    """Account id -> the floor step of a USD income row: 100 on `FOP_USD_ACCOUNT` of the old `finance/fx.py`, 5 elsewhere."""
    fop = str(ast.literal_eval(_constant(_constants(fx_source), "FOP_USD_ACCOUNT", fx_source)))
    return {a.id: _FOP_FLOOR_STEP if a.id == fop else _DEFAULT_FLOOR_STEP for a in accounts}


def read_attribute_rulings(manual: Path) -> tuple[Ruling, ...]:
    """`attribution:` (transaction id -> "YYYY-MM") as `attribute` rulings."""
    return tuple(
        Ruling(id=f"attribute:{tx}", transaction_id=str(tx), kind="attribute",
               payload={"budget_month": str(month)}, created_by="import")
        for tx, month in (_load(manual).get("attribution") or {}).items()
    )


def _counted_on(tx: str, part: str | None, day: object) -> Ruling:
    if parse_day(str(day)) is None:
        raise ValueError(f"counted_on {tx}: the date is not of the form YYYY-MM-DD")
    if not is_part(part):
        raise ValueError(f"counted_on {tx}: the part is not a number of 1 or more")
    suffix = "" if part is None else f":{part}"
    return Ruling(id=f"counted_on:{tx}{suffix}", transaction_id=tx, kind="counted_on",
                  payload={"date": str(day), "part": part}, created_by="import")


def read_counted_on_rulings(manual: Path) -> tuple[Ruling, ...]:
    """`counted_on:` (transaction id -> date, or {split part: date}) as `counted_on` rulings."""
    rulings: list[Ruling] = []
    for tx, entry in (_load(manual).get("counted_on") or {}).items():
        parts = entry if isinstance(entry, dict) else {None: entry}
        rulings += (_counted_on(str(tx), None if n is None else str(n), day) for n, day in parts.items())
    return tuple(rulings)


def read_fx_rates(path: Path) -> tuple[FxRate, ...]:
    """`data/history/usd_rate.csv`, one `fx_rates` row per live line with `id = row_id`.

    A row another row `supersedes` is dropped (the old `read_observations`). A repeated `row_id`
    refuses, and so does more than one live sell or official row on one date: `rate_for` would
    otherwise pick by row order, which `order by id` does not preserve.
    """
    with open(path, encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    seen: set[str] = set()
    for row in rows:
        if row["row_id"] in seen:
            raise ValueError(f"duplicate row_id {row['row_id']} in {Path(path).name}")
        seen.add(row["row_id"])
    superseded = {r["supersedes"] for r in rows if r.get("supersedes")}
    rows = [r for r in rows if r["row_id"] not in superseded]
    live = Counter((r["date"], r["kind"]) for r in rows if r["kind"] in ("sell", "official"))
    for (day, kind), count in sorted(live.items()):
        if count > 1:
            raise ValueError(f"more than one live {kind} rate for {day} in {Path(path).name}")
    return tuple(
        FxRate(id=r["row_id"], date=date.fromisoformat(r["date"]), rate=Decimal(r["rate"]), kind=r["kind"], method=r["method"])  # type: ignore[arg-type]
        for r in rows
    )


_REGEX_META = frozenset("\\^$.|?*+()[]{}")


def _regex_source(constants: dict[str, ast.expr], name: str, path: Path) -> str:
    call = _constant(constants, name, path)
    if not (isinstance(call, ast.Call) and call.args):
        raise ValueError(f"{name} is not a re.compile(...) call in the old {Path(path).name}")
    return str(ast.literal_eval(call.args[0]))


def _expand_optional(text: str) -> list[str]:
    """`н?` becomes two literals: the letter present and absent."""
    out = [""]
    i = 0
    while i < len(text):
        if i + 1 < len(text) and text[i + 1] == "?":
            out = [prefix + tail for prefix in out for tail in (text[i], "")]
            i += 2
        else:
            out = [prefix + text[i] for prefix in out]
            i += 1
    return out


def _alternatives(pattern: str) -> list[str]:
    """One literal per regex alternative; refuses an alternative that still holds a metacharacter."""
    if pattern.startswith("(") and pattern.endswith(")"):
        pattern = pattern[1:-1]
    literals: list[str] = []
    for alternative in pattern.split("|"):
        for literal in _expand_optional(alternative.replace("\\s+", " ")):
            if _REGEX_META & set(literal):
                raise ValueError(f"regex alternative {alternative!r} holds a regex metacharacter after the swap")
            literals.append(literal)
    return literals


def read_exclude_rules(exclusions_source: Path) -> tuple[Rule, ...]:
    """A10, A11 and A14 regexes of the old `finance/exclusions.py`, one `exclude` rule per alternative.

    Note on A10: the old regex read the description only; `description_contains` reads description and
    comment. 0 live rows differ. No new match key was added for it. The "розстрочка на картку"
    alternative of A14 never becomes a rule: an instalment drawdown is excluded only through its id (A15).
    """
    constants = _constants(exclusions_source)
    instalment = set(_alternatives(_regex_source(constants, "_INSTALMENT_DRAWDOWN", exclusions_source)))
    # (constant, reason, income only, needs the expense partner)
    plan = (
        ("_MILES", "miles-to-charity", True, True),
        ("_CASHBACK", "cashback-roundup", False, False),
        ("_CREDIT_DRAWDOWN", "credit-drawdown", True, False),
    )
    rules: list[Rule] = []
    ordinal = itertools.count()
    for name, reason, income_only, paired in plan:
        literals = [lit for lit in _alternatives(_regex_source(constants, name, exclusions_source)) if lit not in instalment]
        for n, literal in enumerate(literals, start=1):
            match: dict[str, object] = {"description_contains": literal}
            if income_only:
                match["direction"] = "income"
            result: dict[str, str | bool | None] = {"reason": reason}
            if paired:
                result["paired"] = True
            rules.append(Rule(
                id=f"import-exclude-{reason}-{n}", kind="exclude", priority=0, ordinal=next(ordinal),
                match=match, result=result, active=True, created_by="import",
            ))
    return tuple(rules)


def _notes(path: Path, block: str) -> dict[str, str]:
    return {str(k): str(v) for k, v in (_load(path).get(block) or {}).items()}


def read_exclude_rulings(manual: Path, exclusions_source: Path) -> tuple[Ruling, ...]:
    """`unpaired_transfers:`, `unpaired_internal:` and the old excepted instalment ids as `exclude` rulings."""
    constants = _constants(exclusions_source)
    excepted = ast.literal_eval(_constant(constants, "_EXCEPTED_INSTALMENT_IDS", exclusions_source).args[0])  # type: ignore[attr-defined]
    sources = (
        ("cross-owner-unpaired", _notes(manual, "unpaired_transfers")),
        ("internal-transfer", _notes(manual, "unpaired_internal")),
        ("credit-drawdown", {str(i): "excepted instalment drawdown (old exclusions.py)" for i in sorted(excepted)}),
    )
    return tuple(
        Ruling(id=f"exclude:{reason}:{tx}", transaction_id=tx, kind="exclude",
               payload={"reason": reason, "note": note}, created_by="import")
        for reason, notes in sources for tx, note in notes.items()
    )


def read_white_card_rulings(manual: Path) -> tuple[Ruling, ...]:
    """`white_card` rulings. A leg that also has a split needs nothing else: A4 accepts the split ruling."""
    return tuple(
        Ruling(id=f"white_card:{tx}", transaction_id=str(tx), kind="white_card", payload={}, created_by="import")
        for tx in (_load(manual).get("white_card_spending") or {})
    )


def read_split_rulings(manual: Path) -> tuple[Ruling, ...]:
    """One `split:<tx>:<n>` ruling per part. A part named by `description` keeps it as `label`, with no subcategory."""
    rulings: list[Ruling] = []
    for tx, entry in (_load(manual).get("splits") or {}).items():
        for n, part in enumerate(entry["parts"], start=1):
            day = part.get("date")
            payload = {
                "amount": str(part["amount"]), "category": part["category"], "subcategory": part.get("subcategory"),
                "label": part.get("description"), "date": None if day is None else str(day),
            }
            rulings.append(Ruling(id=f"split:{tx}:{n}", transaction_id=str(tx), kind="split", payload=payload, created_by="import"))
    return tuple(rulings)


def read_reimbursement_rulings(manual: Path) -> tuple[Ruling, ...]:
    return tuple(
        Ruling(id=f"reimbursement:{tx}", transaction_id=str(tx), kind="reimbursement",
               payload={"category": str(category)}, created_by="import")
        for tx, category in (_load(manual).get("reimbursements") or {}).items()
    )


def read_debt_rulings(manual: Path) -> tuple[Ruling, ...]:
    return tuple(
        Ruling(id=f"debt:{tx}", transaction_id=str(tx), kind="debt",
               payload={"person": str(d["person"]), "kind": str(d["kind"]), "note": d.get("note")}, created_by="import")
        for tx, d in (_load(manual).get("debts") or {}).items()
    )


def read_debt_accounts(manual: Path, owner: str) -> tuple[Account, ...]:
    """`debt_people:` as debt accounts of `owner`; the person's name is both id and name, as the old pipeline wrote it."""
    return tuple(
        Account(
            id=str(name), name=str(name), currency="UAH", owner=owner, role="debt", include=False, cash_from=None,
            fx_income_floor_step=Decimal("1"), cash_opening=None, kind="debt",
            opening_balance=Decimal(str(p["opening_balance"])), note=p.get("note"),
        )
        for name, p in (_load(manual).get("debt_people") or {}).items()
    )


def _manual_transaction(key: str, entry: dict, accounts: dict[str, Account]) -> Transaction:
    account = accounts.get(entry["account"])
    if account is None:
        raise ValueError(f"manual_expenses {key}: account {entry['account']!r} is not among the imported accounts")
    day = date.fromisoformat(str(entry["date"]))
    return Transaction(
        id=str(key), account_id=account.id, date=day, time=datetime.combine(day, time(12, 0)),
        amount=Decimal(str(entry["amount"])), currency=account.currency, direction=entry.get("direction", "expense"),
        mcc=None, description=entry["description"], comment=entry["note"], source="manual",
    )


def read_manual_transactions(manual: Path, accounts: tuple[Account, ...]) -> tuple[tuple[Transaction, ...], tuple[Ruling, ...]]:
    """One manual transaction and one `manual:<tx>` category ruling per `manual_expenses:` entry.

    Not ported: the old loader's `new_subcategory` flag only validates that a (category, subcategory) pair is
    produced somewhere; it changes no ledger value, so it is not read.
    """
    by_id = {a.id: a for a in accounts}
    entries = (_load(manual).get("manual_expenses") or {}).items()
    transactions = tuple(_manual_transaction(str(k), e, by_id) for k, e in entries)
    rulings = tuple(
        Ruling(id=f"manual:{k}", transaction_id=str(k), kind="category",
               payload={"category": e["category"], "subcategory": e.get("subcategory") or None, "note": e["note"]}, created_by="import")
        for k, e in entries
    )
    return transactions, rulings


def _literal(source: Path, name: str) -> object:
    return ast.literal_eval(_constant(_constants(source), name, source))


def _investment_literal(source: Path) -> str:
    literals = _alternatives(_regex_source(_constants(source), "INVESTMENT_WITHDRAWAL", source))
    if len(literals) != 1:
        raise ValueError(f"INVESTMENT_WITHDRAWAL has {len(literals)} alternatives in the old {Path(source).name}, expected 1")
    return literals[0]


def _person_return_rule(description: str, target: tuple[str, str], ordinal: int) -> Rule:
    category, name = target
    if not name.endswith("-return"):
        raise ValueError(f"person return rule name {name!r} does not end in -return")
    return Rule(
        id=name, kind="person_return", priority=0, ordinal=ordinal, match={"description_equals": description},
        result={"person": name.removesuffix("-return"), "category": category}, active=True, created_by="import",
    )


def read_reclassify_rules(source: Path) -> tuple[Rule, ...]:
    """A16, A20, A21 and A22 as rules, read from the constants of the old `finance/` modules, never executed."""
    source = Path(source)
    single = (
        ("import-credit-repayment", "credit_repayment", {"description_prefix": _literal(source / "exclusions.py", "_REPAYMENT_PREFIX")}),
        ("import-cancellation", "cancellation", {"description_prefix": _literal(source / "refunds.py", "REFUND_PREFIX")}),
        ("import-investment-withdrawal", "investment_withdrawal",
         {"description_contains": _investment_literal(source / "investment_withdrawals.py"), "direction": "income"}),
    )
    rules = [
        Rule(id=rid, kind=kind, priority=0, ordinal=0, match=match, result={}, active=True, created_by="import")  # type: ignore[arg-type]
        for rid, kind, match in single
    ]
    returns = _literal(source / "person_returns.py", "PERSON_RETURNS")
    rules += [_person_return_rule(d, t, i) for i, (d, t) in enumerate(returns.items())]  # type: ignore[attr-defined]
    return tuple(rules)


def read_balances(path: Path) -> tuple[tuple[BankBalance, ...], tuple[BalanceRate, ...]]:
    """The bank balances and rates of `data/balances.json`; a ValueError reason never carries an amount."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (ValueError, RecursionError):
        raise ValueError("not JSON") from None
    except OSError:
        raise ValueError("the file can't be read") from None
    if type(_field(data, "schema", "file")) is not int or data["schema"] != 1:
        raise ValueError("schema is not 1")
    accounts, rates = (_field(data, name, "file") for name in ("accounts", "rates"))
    if not isinstance(accounts, dict) or not isinstance(rates, dict):
        raise ValueError("accounts and rates must be objects")
    return (
        tuple(
            BankBalance(
                account_id, _number(entry, "own", account_id, 2), _string(entry, "currency", account_id),
                _read_at(entry, account_id), _credit_limit(entry, account_id),
            )
            for account_id, entry in accounts.items()
        ),
        tuple(
            BalanceRate(currency, _number(entry, "rate", currency, 4), _day_of(entry, currency))
            for currency, entry in rates.items()
        ),
    )


def _field(entry: object, name: str, where: str) -> object:
    if not isinstance(entry, dict):
        raise ValueError(f"{where}: not an object")
    if name not in entry:
        raise ValueError(f"{where}: no {name}")
    return entry[name]


def _string(entry: object, name: str, where: str) -> str:
    value = _field(entry, name, where)
    if not isinstance(value, str):
        raise ValueError(f"{where}: {name} is not a string")
    return value


def _number(entry: object, name: str, where: str, decimals: int) -> Decimal:
    """A plain number the store can hold as it is: up to 12 integer digits and `decimals` more."""
    text = _string(entry, name, where)
    if not re.fullmatch(rf"-?[0-9]{{1,12}}(\.[0-9]{{1,{decimals}}})?", text):
        raise ValueError(f"{where}: {name} is not a number with up to {decimals} decimals")
    return Decimal(text)


def _credit_limit(entry: dict, where: str) -> Decimal | None:
    value = entry.get("raw_credit_limit", 0)
    if type(value) is not int or not 0 <= value < 10**14:
        raise ValueError(f"{where}: raw_credit_limit is not a whole number of up to 14 digits")
    return Decimal(value).scaleb(-2) if value else None


def _read_at(entry: object, where: str) -> datetime:
    text = _string(entry, "read_at", where)
    try:
        value = datetime.fromisoformat(text)
        if value.tzinfo is not None:
            return value.astimezone(UTC)
    except (ValueError, OverflowError):
        pass
    raise ValueError(f"{where}: read_at is not a time with an offset")


def _day_of(entry: object, where: str) -> date:
    text = _string(entry, "date", where)
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise ValueError(f"{where}: date is not a date") from None
