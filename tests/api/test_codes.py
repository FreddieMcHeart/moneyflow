"""Every refusal under /api has a code and its params (MF-58/T1, spec section 4). Made-up data only."""

import ast
import json
import time
from datetime import date, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from moneyflow.adapters import rates
from moneyflow.api import codes
from moneyflow.api.gate import Local
from moneyflow.api.web import create_app
from moneyflow.core import screens as core_screens
from moneyflow.core.model import BuildRefused
from moneyflow.services import bank_held, category_edit, salary, screens
from moneyflow.services.change import Busy
from moneyflow.services.entry_checks import EntryRefused
from moneyflow.services.rebuild import rebuild
from tests.api import test_web as t
from tests.api.test_access import DOWN, LISTED, Listed, _roles
from tests.api.test_bank_load import load, world  # noqa: F401  (a fixture)
from tests.api.test_gate_iap import HEADER, STRANGER, Google, _gate, _proof
from tests.api.test_who import OWNER, SECOND, Person, _seed, bank_job  # noqa: F401  (an autouse fixture)
from tests.copy_helpers import put_mark
from tests.core._builders import TODAY as BUILD_TODAY
from tests.core._builders import fx_rate
from tests.services import not_counted_seed, test_cash_edits, test_salary, test_screens, test_transfers
from tests.services.test_screens import TODAY, _e, _ledger, seed, unconvert
from tests.storage.test_category_rulings import seed_rebuildable

ROOT = Path(__file__).parents[2]
API = ROOT / "src" / "moneyflow" / "api"
CODES_JSON = ROOT / "web" / "src" / "i18n" / "codes.json"


# ---------------------------------------------------------------- the list of codes


def test_codes_json_is_the_codes_of_the_server():
    assert codes.CODES, "api/codes.py has no code"
    assert CODES_JSON.is_file(), "web/src/i18n/codes.json is missing"
    written = json.loads(CODES_JSON.read_text())
    assert list(written) == sorted(written)
    assert written == {code: list(names) for code, names in codes.CODES.items()}


def _calls(name):
    for path in sorted(API.glob("*.py")):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == name:
                yield path.name, node


def test_each_refusal_call_names_a_known_code():
    wrong = []
    calls = list(_calls("_refusal"))
    assert calls, "no call of _refusal was found"
    for file, call in calls:
        code = next((k.value for k in call.keywords if k.arg == "code"), None)
        if code is None:
            wrong.append(f"{file}:{call.lineno} has no code=")
        elif isinstance(code, ast.Constant) and code.value not in codes.CODES:
            wrong.append(f"{file}:{call.lineno} names {code.value!r}")
    for file, call in _calls("JSONResponse"):
        content = call.args[0] if call.args else next((k.value for k in call.keywords if k.arg == "content"), None)
        keys = [k.value for k in content.keys if isinstance(k, ast.Constant)] if isinstance(content, ast.Dict) else []
        if file != "codes.py" and "detail" in keys:
            wrong.append(f"{file}:{call.lineno} answers a detail without codes.body")
    assert wrong == []


def test_body_refuses_an_unknown_code():
    with pytest.raises(ValueError):
        codes.body("no_such_code", "made-up")


@pytest.mark.parametrize("code, params", [
    ("cash_moved", {}), ("cash_moved", {"then": "1.00"}), ("cash_moved", {"now": "1.00", "then": "1.00"}),
    ("sign_in", {"now": "1.00"}),
], ids=["missing", "another", "one-more", "on-a-code-with-none"])
def test_body_refuses_other_params(code, params):
    with pytest.raises(ValueError):
        codes.body(code, "made-up", **params)


# ---------------------------------------------------------------- the worlds of a refusal


def _app(url, gate=None, today=TODAY, **kwargs):
    app = create_app(url, today=lambda: today, gate=gate or Local())
    return TestClient(app, base_url="http://127.0.0.1", **kwargs)


def _raises(error):
    def run(*args, **kwargs):
        raise error

    return run


def screens_world(url, conn, mp, **kwargs):
    seed(conn, **kwargs)
    return _app(url)


def no_rate_world(url, conn, mp):
    return screens_world(url, conn, mp, rates=(fx_rate(2, "99", month=2),))


def empty_world(url, conn, mp):
    return _app(url)


def rulings_world(url, conn, mp):
    seed_rebuildable(conn)
    return _app(url, today=BUILD_TODAY)


def refusing_world(transaction=None):
    def build(url, conn, mp):
        client = rulings_world(url, conn, mp)
        mp.setattr("moneyflow.core.build.build", _raises(BuildRefused("mock refusal", transaction)))
        return client

    return build


def busy_world(url, conn, mp):
    client = rulings_world(url, conn, mp)
    mp.setattr(category_edit, "set_category", _raises(Busy()))
    return client


def copy_world(url, conn, mp):
    seed(conn)
    put_mark(conn)
    return _app(url)


def marks_world(url, conn, mp):
    not_counted_seed.seed(conn)
    return _app(url, today=BUILD_TODAY)


def split_marks_world(url, conn, mp):
    client = marks_world(url, conn, mp)
    not_counted_seed.plant_ruling(
        conn, "split:t1:1", "t1", "split",
        {"amount": "1.00", "category": "food", "subcategory": None, "label": None, "date": None})
    return client


def counted_on_world(url, conn, mp):
    client = marks_world(url, conn, mp)
    not_counted_seed.plant_ruling(conn, "counted_on:t1", "t1", "counted_on", {"part": None, "date": "2026-01-20"})
    return client


def names_world(url, conn, mp):
    mp.setattr(t._seeds, "CATEGORIES", t.CATEGORIES + ("Credit", "Debts", "Income", "Spare"))
    seed(conn)
    t._declare(conn, "Food", "Pool")
    t._declare(conn, "Debts", "Ann")
    return _app(url)


def investment_world(url, conn, mp):
    test_transfers.seed_inv(conn)
    t._declare(conn, "Investments", "Fund")
    return _app(url)


def bank_row_world(url, conn, mp):
    return t._inv_client(url, conn, test_transfers.bank("b1", "-2500.00", 15))


def fund_world(url, conn, mp):
    return t._inv_client(url, conn, opening="1100.00")


def transfers_world(url, conn, mp):
    test_transfers.seed(conn)
    return _app(url)


def cash_world(url, conn, mp):
    test_cash_edits.seed(conn)
    return _app(url)


def no_cash_world(url, conn, mp):
    test_cash_edits.seed(conn, cash=False)
    return _app(url)


def old_results_world(url, conn, mp):
    return t._old_results(url, conn)


def salary_world(url, conn, mp):
    return t._salary_client(url, conn)


def split_salary_world(url, conn, mp):
    client = salary_world(url, conn, mp)
    for n, amount in ((1, "100.00"), (2, "400.00")):
        not_counted_seed.plant_ruling(
            conn, f"split:s:{n}", "s", "split",
            {"amount": amount, "category": "food", "subcategory": None, "label": None, "date": None})
    rebuild(conn, today=test_salary.TODAY)
    return client


def entry_refused_world(url, conn, mp):
    client = salary_world(url, conn, mp)
    mp.setattr(salary, "save", _raises(EntryRefused("mock entry refusal")))
    return client


def people_world(email=OWNER, listed=LISTED, *stored):
    def build(url, conn, mp):
        _seed(conn)
        _roles(conn, *stored)
        return _app(url, Listed(email, listed))

    return build


def held_world(error=None, going=False):
    def build(url, conn, mp):
        _seed(conn)
        if going:
            conn.db.build_state.update_one(
                {"_id": "bank_load"},
                {"$set": {"state": "going", "alive_until": datetime(2099, 1, 1)}})
        if error:
            mp.setattr(bank_held, "count_as_spending", _raises(error))
        return _app(url, Person(OWNER), today=BUILD_TODAY)

    return build


def gate_world(gate):
    def build(url, conn, mp):
        return _app(url, gate())

    return build


def down_world(url, conn, mp):
    return _app(DOWN)


# ---------------------------------------------------------------- one case a row of the table


def _call(method, path, **kwargs):
    return lambda client: client.request(method, path, **kwargs)


def _get(path, **params):
    return _call("GET", path, params=params)


def _put(path, body):
    return _call("PUT", path, json=body)


def _post(path, body=None):
    return _call("POST", path, json=body)


def _delete(path):
    return _call("DELETE", path)


PLAN = {"month": "2026-02", "category": "Food", "subcategory": "Cafe", "currency": "UAH", "amount": "10.00"}
LINE = {"month": "2026-02", "category": "Food", "subcategory": "Cafe"}
DUE = {**LINE, "due_day": 5, "forward": False}
CLOSE = {**LINE, "closed": True}
TRANSFER = {"date": "2026-01-20", "from_account": "alice", "to_account": "cash", "amount": "200.00", "note": None}
CASH = {"counted": "700.00", "expected": "1000.00", "kind": "spending", "category": "Food", "subcategory": "Cafe"}
PLAIN = {**CASH, "category": None, "subcategory": None}
TX = "/api/transactions"
SALARIES = "/api/salaries"
CAME = {"month": "2026-02", "start": "2026-01-28"}
HELD = "/api/bank-load/held"
SPEND = {"category": "Misc", "subcategory": None}


def plan(**changes):
    return _put("/api/plan", {**PLAN, **changes})


def due(**changes):
    return _put("/api/plan/due-day", {**DUE, **changes})


def transfer(**changes):
    return _post("/api/transfers", {**TRANSFER, **changes})


def cash(**changes):
    return _post("/api/cash-edits", {**CASH, **changes})


CASES = {}


def case(name, world_, send, status, code, detail, params=None, extra=None):
    assert name not in CASES, name
    CASES[name] = (world_, send, status, code, detail, params, extra or {})


def bad(name, send, detail, world_=screens_world):
    case(name, world_, send, 400, "bad_request", detail)


# bad_request, by the row numbers of the survey
bad("r1-colour", _put("/api/categories/Food/colour", {"colour": "red"}), "colour must be #rrggbb, lower-case hex")
bad("r3-plan-shape", _put("/api/plan", {}), "body must have month, category, subcategory, currency and amount as strings")
bad("r4-month", plan(month="2026-13"), "month must be YYYY-MM")
bad("r5-category-empty", plan(category=" "), "category must not be empty")
bad("r6-currency", plan(currency="EUR"), "currency must be UAH or USD")
bad("r7-amount", plan(amount="x"), "amount must be a number of 0 or more with at most 2 decimals")
bad("r12-due-shape", _put("/api/plan/due-day", {}),
    "body must have month, category and subcategory as strings, due_day and forward")
bad("r13-due-day", due(due_day=32), "due_day must be a whole number from 1 to 31 or null")
bad("r14-forward", due(forward=1), "forward must be true or false")
bad("r15-previous", due(previous_month=1), "previous_month must be true or false")
bad("r16-previous-spending", due(previous_month=True), "only income can be paid in the month before")
bad("r18-closed-shape", _put("/api/plan/closed", {}),
    "body must have month, category and subcategory as strings and closed")
bad("r19-closed", _put("/api/plan/closed", {**CLOSE, "closed": 1}), "closed must be true or false")
bad("r21-category-shape", _put(f"{TX}/f2/category", {}),
    "body must have category as a string and subcategory as a string or null")
bad("r28-transfer-list", _post("/api/transfers", []), "body must be an object", transfers_world)
bad("r29-transfer-shape", _post("/api/transfers", {}),
    "body must have date, from_account, to_account and amount as strings and note as a string or null", transfers_world)
bad("r30-transfer-date", transfer(date="2026-02-30"), "date must be YYYY-MM-DD", transfers_world)
bad("r31-transfer-amount", transfer(amount="x"), "amount must be a positive number with at most 2 decimals",
    transfers_world)
bad("r31-transfer-zero", transfer(amount="0"), "amount must be a positive number with at most 2 decimals",
    transfers_world)
bad("r33-counted", cash(counted="x"), "counted must be 0 or more with at most 2 decimals", cash_world)
bad("r34-expected", cash(expected="x"), "expected must be a number with at most 2 decimals", cash_world)
bad("r35-kind", cash(kind="x"), "kind must be spending, income or correction", cash_world)
bad("r36-cash-category", cash(category=1), "category and subcategory must be strings or null", cash_world)
bad("r41-start", _get(f"{SALARIES}/s/preview", month="2026-02", start="2026-02-30"), "start must be YYYY-MM-DD",
    salary_world)
bad("r42-month-body", _put(f"{SALARIES}/s/month", {}), "body must have month and start", salary_world)
bad("r44-role", _put(f"/api/people/{SECOND}", {"role": "admin"}), "role must be owner or editor or closed",
    people_world())
bad("r75-income-category", cash(kind="income", counted="1300.00"), "income takes no category", cash_world)
bad("r75-correction-category", cash(kind="correction"), "correction takes no category", cash_world)

case("r48-unknown-path", screens_world, _get("/api/nope"), 404, "not_found", "Not Found")
case("r2-category", screens_world, _put("/api/categories/Nope/colour", {"colour": "#aabbcc"}), 404,
     "no_such_category", "no such category")
case("r27-tx-category", rulings_world, _put(f"{TX}/t1/category", {"category": "nope", "subcategory": None}), 400,
     "no_such_category", "no such category")
case("r27-tx-subcategory", rulings_world, _put(f"{TX}/t1/category", {"category": "misc", "subcategory": "cafe"}), 400,
     "no_such_subcategory", "no such subcategory")
case("r27-name-category", names_world, _delete("/api/categories/Nope"), 404, "no_such_category", "no such category")
case("r27-name-subcategory", names_world, _delete("/api/categories/Food/subcategories/Nope"), 404,
     "no_such_subcategory", "no such subcategory")
case("r23-transaction", rulings_world, _get(f"{TX}/nope/history"), 404, "no_such_transaction", "no such transaction")
case("r23-salary", salary_world, _get(f"{SALARIES}/nope"), 404, "no_such_transaction", "no such transaction")
case("r32-transfer", transfers_world, _delete("/api/transfers/nope"), 404, "no_such_transfer", "no such transfer")
case("r37-cash-edit", cash_world, _delete("/api/cash-edits/nope"), 404, "no_such_cash_edit", "no such cash edit")
case("r45-person", people_world(), _put("/api/people/stranger@example.com", {"role": "editor"}), 404,
     "no_such_person", "no such person")
case("r46-month", screens_world, _get("/api/cycle", month="1999-01"), 404, "no_such_month", "no such month")
case("r43-no-people", screens_world, _get("/api/people"), 404, "no_people_here", "no people here")

case("r8-no-open-month", empty_world, due(), 409, "no_open_month", "no open month")
case("r9-month-closed", screens_world, plan(month="2026-01"), 400, "month_closed",
     "only the open month and later can be changed")
case("r20-only-open-month", screens_world, _put("/api/plan/closed", {**CLOSE, "month": "2026-03"}), 400,
     "only_open_month", "only the open month can be changed")
case("r10-category-not-listed", screens_world, plan(category="Nope"), 400, "category_not_listed",
     "category is not in the category list")
case("r11-subcategory-not-listed", screens_world, plan(subcategory="Nope"), 400, "subcategory_not_listed",
     "subcategory is not in the category's list")
case("r17-plan-line-due", screens_world, due(subcategory="Nope"), 400, "no_plan_line",
     "no plan line for this subcategory")
case("r17-plan-line-closed", screens_world, _put("/api/plan/closed", {**CLOSE, "subcategory": "Nope"}), 400,
     "no_plan_line", "no plan line for this subcategory")
case("r22-reason", marks_world, _put(f"{TX}/t2/not-counted", {"note": ""}), 400, "reason_length",
     "the reason must be 1 to 200 characters")
case("r22-reason-held", held_world(), _post(f"{HELD}/held-1/not-counted", {"note": ""}), 400, "reason_length",
     "the reason must be 1 to 200 characters")
case("r24-no-ruling", rulings_world, _delete(f"{TX}/t1/category"), 404, "no_app_ruling", "no app ruling")
case("r25-not-categorizable", rulings_world, _put(f"{TX}/t4/category", {"category": "misc", "subcategory": None}), 409,
     "not_categorizable", "not categorizable")
case("r26-is-counted", marks_world, _delete(f"{TX}/t2/not-counted"), 404, "is_counted", "this transaction is counted")

case("r38-no-month", salary_world, _delete(f"{SALARIES}/s/month"), 404, "salary_no_month", "this salary has no month")
case("r39-month-not-offered", salary_world, _put(f"{SALARIES}/s/month", {**CAME, "month": "2026-07"}), 400,
     "month_not_offered", "this month can't be chosen")
case("r40-not-a-salary", salary_world, _get(f"{SALARIES}/e1"), 409, "not_a_salary", "this is not a salary")
case("r79-salary-split", split_salary_world, _put(f"{SALARIES}/s/month", CAME), 409, "salary_split",
     "change it with the entries command")
case("r80-only-month", salary_world, _delete(f"{SALARIES}/jan/month"), 409, "salary_only_month",
     "this is the only month, it can't be removed")
case("entry-refused", entry_refused_world, _put(f"{SALARIES}/s/month", CAME), 409, "entry_refused",
     "mock entry refusal")

case("r47-store", down_world, _get("/api/meta"), 503, "store_unavailable", "store unavailable")
case("r50-host", screens_world, _call("GET", "/api/meta", headers={"host": "evil.example"}), 403, "wrong_host",
     "wrong host")
case("r51-origin", screens_world,
     _call("POST", "/api/categories", json={"name": "Travel"}, headers={"origin": "http://evil.example"}), 403,
     "other_site", "request from another site")
case("r52-sign-in", gate_world(lambda: _gate(Google())), _get("/api/meta"), 401, "sign_in", "sign in")


def _proven(**claims):
    def send(client):
        now = int(time.time())
        return client.get("/api/meta", headers={HEADER: _proof(iat=now - 10, exp=now + 600, **claims)})

    return send


case("r53-no-keys", gate_world(lambda: _gate(Google(error=OSError("made-up")))), _proven(), 503, "sign_in_unchecked",
     "sign-in can't be checked now")
case("r54-gate-stranger", gate_world(lambda: _gate(Google())), _proven(email=STRANGER), 403, "no_access", "no access")
case("r54-waiting", people_world(SECOND, LISTED, (OWNER, "owner")), _get("/api/meta"), 403, "no_access", "no access",
     extra={"reason": "waiting", "email": SECOND})
case("r54-closed", people_world(SECOND, LISTED, (OWNER, "owner"), (SECOND, "closed")), _get("/api/meta"), 403,
     "no_access", "no access", extra={"reason": "closed"})
case("r55-owners-only", people_world(SECOND, LISTED, (OWNER, "owner"), (SECOND, "editor")), _get("/api/people"), 403,
     "owners_only", "only an owner can do this")
case("r56-address", people_world(OWNER, (OWNER, "karina")), _put("/api/people/karina", {"role": "editor"}), 400,
     "bad_address", "not an email address")
case("r57-last-owner", people_world(), _put(f"/api/people/{OWNER}", {"role": "editor"}), 409, "last_owner",
     "at least one owner must stay")

case("r58-name-rule", names_world, _post("/api/categories", {"name": ""}), 400, "name_rule",
     "name must be 1-60 characters, without / or |")
case("r59-name-taken", names_world, _post("/api/categories", {"name": "Food"}), 409, "name_taken", "already exists")
case("r60-name-fixed", names_world, _call("PATCH", "/api/categories/Income", json={"name": "Pay"}), 409, "name_fixed",
     "named in code")
case("r61-name-debt", names_world, _post("/api/categories/Debts/subcategories", {"name": "Kim"}), 409,
     "name_debt_person",
     "a debt subcategory is a debt account: add people with python -m moneyflow entries set person FILE")
case("r62-name-investment", investment_world,
     _call("PATCH", "/api/categories/Investments/subcategories/Fund", json={"name": "Pot"}), 409, "name_investment",
     "Fund is an investment account, its name can't change here", {"name": "Fund"})
case("r63-name-in-use", names_world, _delete("/api/categories/Food"), 409, "name_in_use",
     "used by: 6 ledger rows, 7 plan lines, 1 subcategories",
     {"ledger_rows": 6, "plan_lines": 7, "rules": 0, "rulings": 0, "subcategories": 1, "cash_edits": 0})

case("r64-excluded", marks_world, _put(f"{TX}/t3/not-counted", {"note": "mine"}), 409, "already_not_counted",
     "this transaction is already not counted: hold", {"reason": "hold"})


def _marked_twice(client):
    client.put(f"{TX}/t2/not-counted", json={"note": "mine"})
    return client.put(f"{TX}/t2/not-counted", json={"note": "mine"})


case("r66-marked", marks_world, _marked_twice, 409, "already_not_counted", "already not counted", {"reason": None})
case("r65-income-of-month", marks_world, _put(f"{TX}/salary/not-counted", {"note": "mine"}), 409, "is_income_of_month",
     "this income is set as the income of 2026-01, it can't be left out", {"month": "2026-01"})
case("r67-has-entry", split_marks_world, _put(f"{TX}/t1/not-counted", {"note": "mine"}), 409, "has_entry",
     "this transaction has a split entry, remove that first", {"kind": "split"})
case("r67-kind-is-the-stored-one", counted_on_world, _put(f"{TX}/t1/not-counted", {"note": "mine"}), 409, "has_entry",
     "this transaction has a counted-on entry, remove that first", {"kind": "counted_on"})
case("r68-cannot", marks_world, _put(f"{TX}/t4/not-counted", {"note": "mine"}), 409, "cannot_leave_out",
     "this transaction can't be left out")

case("r69-cash-moved", cash_world, cash(counted="999.00", expected="999.00"), 409, "cash_moved",
     "cash in hand is now 1000.00", {"now": "1000.00"})
case("r70-no-difference", cash_world, _post("/api/cash-edits", {**PLAIN, "counted": "1000.00"}), 400,
     "cash_no_difference", "no difference to save")
case("r71-spending-less", cash_world, _post("/api/cash-edits", {**PLAIN, "counted": "1300.00"}), 400,
     "cash_spending_needs_less", "spending needs less cash than the app shows")
case("r72-income-more", cash_world, _post("/api/cash-edits", {**PLAIN, "kind": "income"}), 400,
     "cash_income_needs_more", "income needs more cash than the app shows")
case("r73-needs-category", cash_world, _post("/api/cash-edits", PLAIN), 400, "cash_needs_category",
     "spending needs a category")
case("r74-bad-category", cash_world, cash(category="Debts", subcategory=None), 400, "cash_bad_category",
     "Debts can't be used for cash spending", {"name": "Debts"})
case("r76-unknown-category", cash_world, cash(category="Nope", subcategory=None), 400, "cash_unknown_category",
     "unknown category Nope", {"name": "Nope"})
case("r76-unknown-subcategory", cash_world, cash(subcategory="Nope"), 400, "cash_unknown_subcategory",
     "unknown subcategory Nope", {"name": "Nope"})
case("r77-after-today", transfers_world, transfer(date="2026-02-11"), 400, "date_after_today", "date is after today")
case("r78-unknown-account", transfers_world, transfer(from_account="nobody"), 400, "unknown_account",
     "unknown account nobody", {"account": "nobody"})

case("r81-busy", busy_world, _put(f"{TX}/t1/category", {"category": "misc", "subcategory": None}), 409, "busy",
     "another change is being saved, try again")
case("r82-copy", copy_world, _put("/api/categories/Food/colour", {"colour": "#aabbcc"}), 409, "is_copy",
     "This is a copy, changes are off")
case("r83-not-held", held_world(), _post(f"{HELD}/nobody/spending", SPEND), 404, "not_held", "not held")
case("r84-going", held_world(going=True), _post(f"{HELD}/held-1/spending", SPEND), 409, "load_going",
     "a load is going")
for _code in ("sides_differ", "no_second_side", "second_side_late", "debt_over", "not_in_a_month"):
    case(f"r85-{_code}", held_world(BuildRefused("mock refusal", None, code=_code)),
         _post(f"{HELD}/held-1/spending", SPEND), 422, _code, _code)
case("r85-other", held_world(BuildRefused("mock refusal", None)), _post(f"{HELD}/held-1/spending", SPEND), 422,
     "other", "other")
case("r86-entry", held_world(EntryRefused("mock")), _post(f"{HELD}/held-1/spending", SPEND), 422, "other", "other")
case("r87-held-no-rate", held_world(rates.NoRate(date(2026, 2, 1))), _post(f"{HELD}/held-1/spending", SPEND), 503, "no_rate",
     "no rate", {"day": None})

case("b36-no-rate", no_rate_world, _get("/api/cycle", currency="ALL"), 409, "no_rate",
     "no official rate on or before 2026-02-01", {"day": "2026-02-01"})
case("b16-month-order", salary_world, _put(f"{SALARIES}/s/month", {**CAME, "month": "2025-12"}), 409, "month_order",
     "2026-01 would start on 2026-01-05, but 2025-12 starts on 2026-01-28",
     {"month": "2026-01", "start": "2026-01-05", "before": "2025-12", "first": "2026-01-28"})
case("b76-movement", bank_row_world, _post("/api/transfers", t.PUT_IN), 409, "movement_exists",
     "Fund already has this movement: 2 500.00 on 2026-01-15, Black card. Nothing was recorded",
     {"account": "Fund", "other": "Black card", "amount": "2500.00", "currency": "UAH", "date": "2026-01-15"})
case("b77-not-enough", fund_world,
     _post("/api/transfers", {**t.PUT_IN, "from_account": "fund", "to_account": "cash", "amount": "1600.00"}), 409,
     "not_enough_held", "Fund holds 1 100.00, can't take out 1 600.00. Nothing was recorded",
     {"account": "Fund", "held": "1100.00", "amount": "1600.00", "currency": "UAH"})
case("b73-no-cash", no_cash_world, cash(), 409, "no_cash_account", "no cash account to edit")
case("b78-old-results", old_results_world, _get("/api/cycle"), 409, "old_results", t.OLD_RESULTS)
case("books-no-transaction", refusing_world(), _put(f"{TX}/t1/category", {"category": "misc", "subcategory": None}),
     409, "books_refused", "mock refusal", {"transaction": None})
case("books-a-transaction", refusing_world("t1"),
     _put(f"{TX}/t1/category", {"category": "misc", "subcategory": None}), 409, "books_refused",
     "mock refusal (transaction t1)", {"transaction": "t1"})
case("b22-own-code", transfers_world, transfer(amount="600.00"), 409, "debt_over",
     "repaid 600.00 is more than Alice owes (500.00 before this row)")


@pytest.mark.parametrize("name", CASES)
def test_a_refusal_has_its_code(name, mongo_db_url, mongo_conn, monkeypatch):
    world_, send, status, code, detail, params, extra = CASES[name]
    response = send(world_(mongo_db_url, mongo_conn, monkeypatch))
    expected = {"detail": detail, "code": code, **extra}
    if params is not None:
        expected["params"] = params
    assert (response.status_code, response.json()) == (status, expected)


# ---------------------------------------------------------------- reads, values and the framework's own answers


def test_books_refused_on_a_read_names_the_transaction(mongo_db_url, mongo_conn):
    seed(mongo_conn, ledger=(*_ledger(), _e("f8", "Food", "Cafe", "-2.00", 9, 2, currency="USD", account_id="acc_usd", uah="-80.00")))
    unconvert(mongo_conn, "f8|0")
    response = _app(mongo_db_url).get("/api/transactions", params={"currency": "ALL"})
    assert (response.status_code, response.json()) == (409, {
        "detail": "not converted to UAH (transaction f8)", "code": "books_refused", "params": {"transaction": "f8"}})


def test_month_order_has_its_four_values(mongo_db_url, mongo_conn):
    response = t._salary_client(mongo_db_url, mongo_conn).put(f"{SALARIES}/s/month", json={**CAME, "month": "2025-12"})
    assert response.status_code == 409
    assert response.json().get("params") == {
        "month": "2026-01", "start": "2026-01-05", "before": "2025-12", "first": "2026-01-28"}


def test_422_404_405_500_have_a_code(mongo_db_url, mongo_conn, monkeypatch):
    seed(mongo_conn)
    client = _app(mongo_db_url, raise_server_exceptions=False)
    invalid = client.get("/api/cycle", params={"currency": "EUR"})
    unknown = client.get("/api/nope")
    wrong_method = client.post("/api/cycle")
    monkeypatch.setattr(screens, "meta", _raises(RuntimeError("made-up")))
    broken = client.get("/api/meta")
    assert isinstance(invalid.json()["detail"], list)  # FastAPI's own list stays
    assert [(r.status_code, r.json().get("code"), "params" in r.json())
            for r in (invalid, unknown, wrong_method, broken)] == [
        (422, "bad_request", False), (404, "not_found", False), (405, "bad_request", False), (500, "internal", False)]
    assert [r.json()["detail"] for r in (unknown, wrong_method, broken)] == [
        "Not Found", "Method Not Allowed", "internal error"]


def test_a_new_code_of_build_refused_does_not_reach_a_held_row(world, mongo_db_url, monkeypatch):  # noqa: F811
    """A refusal that has only the new name, `refusal`, is `other` to the load and to the held answer."""
    real_init = BuildRefused.__init__

    def only_the_new_name(self, *args, **kwargs):
        real_init(self, *args, **kwargs)
        self.code, self.refusal = None, "month_order"
        self.params = {"month": "2026-02", "start": "2026-02-01", "before": "2026-01", "first": "2026-02-02"}

    monkeypatch.setattr(BuildRefused, "__init__", only_the_new_name)
    client = _app(mongo_db_url, Person(OWNER), today=BUILD_TODAY)
    load(world)  # the build refuses the transfer with no second side, and the load holds it
    assert [row["reason"] for row in client.get("/api/bank-load").json()["held"]] == ["other"]
    # only a row with no second side has buttons: say so, then let the answer be refused the same way
    world.db.build_state.update_one({"_id": "bank_load"}, {"$set": {"held.0.reason": "no_second_side"}})
    monkeypatch.setattr(bank_held, "count_as_spending", _raises(BuildRefused("mock refusal", "transfer-1")))
    answer = client.post(f"{HELD}/transfer-1/spending", json={"category": "food", "subcategory": "groceries"})
    assert (answer.status_code, answer.json()["detail"], answer.json().get("code")) == (422, "other", "other")


def test_only_the_added_slice_is_rest(mongo_db_url, mongo_conn, monkeypatch):
    size = core_screens._PIE_SLICES
    names = ["Other", *(f"Made up {n}" for n in range(size + 1))]
    ids = ("f1", "f2", "f3", "f4", "f6", "f7", "f8")  # the ledger rows must name stored transactions
    spent = [_e(tid, name, None, f"-{100 - n}.00", 3, 2) for n, (tid, name) in enumerate(zip(ids, names, strict=True))]
    monkeypatch.setattr(test_screens, "CATEGORIES", (*test_screens.CATEGORIES, *names))
    seed(mongo_conn, ledger=(*(e for e in _ledger() if e.category == "Income"), *spent))
    pie = _app(mongo_db_url).get("/api/cycle", params={"currency": "UAH"}).json()["pie"]
    assert [(s["label"], s.get("rest")) for s in pie] == [*((name, False) for name in names[:size]), ("Other", True)]
