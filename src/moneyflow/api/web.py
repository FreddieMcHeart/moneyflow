"""JSON API for the web UI. Every route is a GET except the writes: `PUT /api/categories/{name}/colour`, `PUT /api/plan`, `PUT /api/plan/due-day` (an Income line takes `previous_month` too), `PUT /api/plan/closed`, the transaction category edits (`PUT` and `DELETE /api/transactions/{id}/category`), the not counted mark (`PUT` and `DELETE /api/transactions/{id}/not-counted`), and the category edits (`POST /api/categories`, `PATCH` and `DELETE /api/categories/{name}`, `POST`, `PATCH` and `DELETE` under `/api/categories/{name}/subcategories`), the transfers and the cash edits (`POST` and `DELETE`), the start of a bank load (`POST /api/bank-load`) and the two answers for a held row (`POST /api/bank-load/held/{id}/spending` and `.../not-counted`), the OK on a changed answer (`POST /api/bank-load/answers-changed/{id}/seen`), the role of a person (`PUT /api/people/{email}`) and the own language (`PUT /api/me/language`); the numbers come from `services.screens`. `gate.GateMiddleware` stands in front of the whole app, and `access.checker` checks the role on every route under `/api/`."""

import dataclasses
import os
import re
from collections.abc import Callable, Mapping
from datetime import UTC, date, datetime
from decimal import Decimal
from functools import partial
from importlib.metadata import version
from pathlib import Path
from typing import Literal

import pymongo.errors
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException

from moneyflow import log
from moneyflow.adapters import cloud_run, rates
from moneyflow.api import codes
from moneyflow.api import web_models as m
from moneyflow.api.access import NoAccess, checker
from moneyflow.api.gate import Gate, GateMiddleware
from moneyflow.api.log import RequestLog
from moneyflow.core import names
from moneyflow.core.access import OWNER, ROLES, AccessRefused, BadAddress, NotAnOwner, role_of
from moneyflow.core.cash_edits import INCOME
from moneyflow.core.cycles import parse_day
from moneyflow.core.model import BuildRefused
from moneyflow.services import bank_held, bank_load_state, cash_edits, category_edit, not_counted, salary, screens, transfers
from moneyflow.services.change import Busy
from moneyflow.services.entry_checks import EntryRefused
from moneyflow.storage import store
from moneyflow.storage.mongo_checks import CASH_EDITS_KIND_CHECK, CATEGORY_COLOUR_PATTERN, LANGUAGE_PATTERN

Currency = Literal["UAH", "USD", "ALL"]


def _dist() -> Path:
    return Path(os.environ.get("MONEYFLOW_WEB_DIST") or Path(__file__).parents[3] / "web" / "dist")


def _mount_ui(app: FastAPI) -> None:
    dist = _dist()
    if not (dist / "index.html").is_file():
        return
    if (dist / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def ui(path: str) -> FileResponse:
        if path == "api" or path.startswith("api/"):
            raise HTTPException(404)
        return FileResponse(dist / "index.html")


def _editing(url: str, request: Request):
    """The store of a write request: it carries the person the gate named."""
    return store.connect(url, who=request.state.who)


async def _set_colour(url: str, name: str, request: Request):
    try:
        body = await request.json()
    except ValueError:
        body = None
    colour = body.get("colour") if isinstance(body, dict) else None
    if not isinstance(colour, str) or not re.fullmatch(CATEGORY_COLOUR_PATTERN, colour):
        return _refusal("colour must be #rrggbb, lower-case hex", code="bad_request")
    # ponytail: the store call is synchronous inside an async route; one local user, move it to a thread
    # if requests ever overlap.
    try:
        with _editing(url, request) as conn:
            store.set_category_colour(conn, name, colour)
    except KeyError:
        return _refusal("no such category", 404, code="no_such_category")
    return {"category": name, "colour": colour}


_PLAN_FIELDS = ("month", "category", "subcategory", "currency", "amount")
_MONTH = re.compile(r"[0-9]{4}-(0[1-9]|1[0-2])")
_PLAN_AMOUNT = re.compile(r"[0-9]{1,12}(\.[0-9]{1,2})?")


def _refusal(detail: str, status: int = 400, *, code: str, **params: object) -> JSONResponse:
    return JSONResponse(codes.body(code, detail, **params), status_code=status)


def _bad(detail: str) -> tuple[str, str]:
    """(code, detail) of a request the app's own forms can't send."""
    return "bad_request", detail


def _plan_body_refusal(body: object, currencies: tuple[str, ...]) -> tuple[str, str] | None:
    """The first 400 detail for a plan write body that is malformed, or None; the open-month check comes later."""
    if not isinstance(body, dict) or not all(isinstance(body.get(f), str) for f in _PLAN_FIELDS):
        return _bad("body must have month, category, subcategory, currency and amount as strings")
    if not _MONTH.fullmatch(body["month"]):
        return _bad("month must be YYYY-MM")
    if not body["category"].strip():
        return _bad("category must not be empty")
    if body["currency"] not in currencies:
        return _bad(f"currency must be {' or '.join(currencies)}")
    if not _PLAN_AMOUNT.fullmatch(body["amount"]):
        return _bad("amount must be a number of 0 or more with at most 2 decimals")
    return None


def _unknown_subcategory(conn: store.Connection, body: dict) -> bool:
    """True when a non-empty subcategory is not known for the body's category."""
    sub = body["subcategory"] or None
    return sub is not None and sub not in screens.known_subcategories(conn).get(body["category"], set())


async def _set_plan_amount(url: str, request: Request, today: Callable[[], date]):
    try:
        body = await request.json()
    except ValueError:
        body = None
    # ponytail: synchronous store calls inside an async route, as in _set_colour.
    with _editing(url, request) as conn:
        refusal = _plan_body_refusal(body, store.load_settings(conn).currencies)
        if refusal:
            code, detail = refusal
            return _refusal(detail, code=code)
        open_month = screens.meta(conn, today=today()).open_month
        if open_month is None:
            return _refusal("no open month", 409, code="no_open_month")
        if body["month"] < open_month:
            return _refusal("only the open month and later can be changed", code="month_closed")
        if body["category"] not in store.load_category_names(conn):
            return _refusal("category is not in the category list", code="category_not_listed")
        if _unknown_subcategory(conn, body):
            return _refusal("subcategory is not in the category's list", code="subcategory_not_listed")
        line = store.set_plan_amount(
            conn, body["month"], body["category"], body["subcategory"], body["currency"], Decimal(body["amount"])
        )
    return {
        "month": line.budget_month, "category": line.category, "subcategory": line.subcategory,
        "currency": line.currency, "amount": line.amount,
    }


def _line_key_refusal(body: object, fields: tuple[str, ...], shape: str) -> tuple[str, str] | None:
    """The first 400 detail for a body that names a plan line key and must also carry `fields`, or None."""
    if not (
        isinstance(body, dict) and all(isinstance(body.get(f), str) for f in ("month", "category", "subcategory"))
        and all(f in body for f in fields)
    ):
        return _bad(shape)
    if not _MONTH.fullmatch(body["month"]):
        return _bad("month must be YYYY-MM")
    if not body["category"].strip():
        return _bad("category must not be empty")
    return None


def _due_day_body_refusal(body: object) -> tuple[str, str] | None:
    """The first 400 detail for a due day body that is malformed, or None; the open-month check comes later."""
    shape = "body must have month, category and subcategory as strings, due_day and forward"
    if detail := _line_key_refusal(body, ("due_day", "forward"), shape):
        return detail
    day = body["due_day"]
    if not (day is None or (type(day) is int and 1 <= day <= 31)):
        return _bad("due_day must be a whole number from 1 to 31 or null")
    if not isinstance(body["forward"], bool):
        return _bad("forward must be true or false")
    return _previous_month_refusal(body)


def _previous_month_refusal(body: dict) -> tuple[str, str] | None:
    """The 400 detail for a bad optional previous_month of a due day body, or None."""
    previous = body.get("previous_month", False)
    if not isinstance(previous, bool):
        return _bad("previous_month must be true or false")
    if previous and body["category"] != INCOME:
        return _bad("only income can be paid in the month before")
    return None


async def _set_due_day(url: str, request: Request, today: Callable[[], date]):
    try:
        body = await request.json()
    except ValueError:
        body = None
    refusal = _due_day_body_refusal(body)
    if refusal:
        code, detail = refusal
        return _refusal(detail, code=code)
    # ponytail: synchronous store calls inside an async route, as in _set_colour.
    with _editing(url, request) as conn:
        open_month = screens.meta(conn, today=today()).open_month
        if open_month is None:
            return _refusal("no open month", 409, code="no_open_month")
        if body["month"] < open_month:
            return _refusal("only the open month and later can be changed", code="month_closed")
        updated = store.set_due_day(
            conn, body["month"], body["category"], body["subcategory"], body["due_day"], body["forward"],
            body.get("previous_month", False),
        )
    if not updated:
        return _refusal("no plan line for this subcategory", code="no_plan_line")
    return {"updated": updated}


def _closed_body_refusal(body: object) -> tuple[str, str] | None:
    """The first 400 detail for a closed mark body that is malformed, or None; the open-month check comes later."""
    shape = "body must have month, category and subcategory as strings and closed"
    if detail := _line_key_refusal(body, ("closed",), shape):
        return detail
    if not isinstance(body["closed"], bool):
        return _bad("closed must be true or false")
    return None


async def _set_line_closed(url: str, request: Request, today: Callable[[], date]):
    try:
        body = await request.json()
    except ValueError:
        body = None
    refusal = _closed_body_refusal(body)
    if refusal:
        code, detail = refusal
        return _refusal(detail, code=code)
    # ponytail: synchronous store calls inside an async route, as in _set_colour.
    with _editing(url, request) as conn:
        open_month = screens.meta(conn, today=today()).open_month
        if open_month is None:
            return _refusal("no open month", 409, code="no_open_month")
        if body["month"] != open_month:
            return _refusal("only the open month can be changed", code="only_open_month")
        updated = store.set_line_closed(conn, body["month"], body["category"], body["subcategory"], body["closed"])
    if not updated:
        return _refusal("no plan line for this subcategory", code="no_plan_line")
    return {"updated": updated}


_CATEGORY_SHAPE = "body must have category as a string and subcategory as a string or null"
_REASON_SHAPE = "the reason must be 1 to 200 characters"


def _category_body_ok(body: object) -> bool:
    return (
        isinstance(body, dict) and isinstance(body.get("category"), str) and "subcategory" in body
        and (body["subcategory"] is None or isinstance(body["subcategory"], str))
    )


def _category_edit(run: Callable[[], object]):
    """Run an edit of one transaction; its refusals become 404, 409 or 400 (BuildRefused, Busy and PyMongoError have handlers)."""
    try:
        return run()
    except store.NoSuchTransaction:
        return _refusal("no such transaction", 404, code="no_such_transaction")
    except store.NoRuling:
        return _refusal("no app ruling", 404, code="no_app_ruling")
    except store.NotCategorizable:
        return _refusal("not categorizable", 409, code="not_categorizable")
    except store.CannotLeaveOut as exc:
        return _refusal(str(exc), 409, code=exc.code, **exc.params)
    except store.Counted:
        return _refusal("this transaction is counted", 404, code="is_counted")
    except names.NoSuchName as exc:
        return _refusal(f"no such {exc.kind}", code=exc.code)


_TRANSFER_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_TRANSFER_AMOUNT = re.compile(r"[0-9]{1,12}(\.[0-9]{1,2})?")


def _transfer_request(body: object) -> dict | tuple[str, str]:
    """The arguments of transfers.record read from a POST body, or (code, detail) for a malformed one."""
    if not isinstance(body, dict):
        return _bad("body must be an object")
    if not all(isinstance(body.get(f), str) for f in ("date", "from_account", "to_account", "amount")) or not (
        body.get("note") is None or isinstance(body["note"], str)
    ):
        return _bad("body must have date, from_account, to_account and amount as strings and note as a string or null")
    if not _TRANSFER_DATE.fullmatch(body["date"]):
        return _bad("date must be YYYY-MM-DD")
    if not _TRANSFER_AMOUNT.fullmatch(body["amount"]):
        return _bad("amount must be a positive number with at most 2 decimals")
    try:
        day = date.fromisoformat(body["date"])
    except ValueError:
        return _bad("date must be YYYY-MM-DD")
    return {
        "date": day, "from_account": body["from_account"], "to_account": body["to_account"],
        "amount": Decimal(body["amount"]), "note": body["note"],
    }


def _transfer_row(conn: store.Connection, transfer_id: str, today: date) -> dict:
    return next(r for r in transfers.listing(conn, today=today) if r["id"] == transfer_id)


_NAME_REFUSALS: dict[type[Exception], int] = {
    names.BadName: 400, names.NameTaken: 409, names.NamedInCode: 409, names.InUse: 409,
}


def _name_refusal(exc: Exception) -> JSONResponse:
    """The JSON answer for an error from the name edits: 400, 404 or 409."""
    if isinstance(exc, names.NoSuchName):
        return _refusal(f"no such {exc.kind}", 404, code=exc.code)
    detail = getattr(exc, "detail", None) or str(exc)
    return _refusal(detail, _NAME_REFUSALS[type(exc)], code=exc.code, **exc.params)


async def _json_body(request: Request) -> object:
    """The body as JSON; None when it isn't JSON."""
    try:
        return await request.json()
    except ValueError:
        return None


async def _new_name(request: Request) -> str:
    body = await _json_body(request)
    return names.clean_name(body.get("name") if isinstance(body, dict) else None)


async def _edit(url: str, request: Request, run: Callable[..., dict], *, ok: int = 200, named: bool = True):
    """A category edit: the new name (when the route takes one), then `run(conn, name)`."""
    try:
        new = await _new_name(request) if named else None
        # ponytail: synchronous store calls inside an async route, as in _set_colour.
        with _editing(url, request) as conn:
            return JSONResponse(run(conn, new), status_code=ok)
    except (*_NAME_REFUSALS, names.NoSuchName) as exc:
        return _name_refusal(exc)


def _add_category(conn, new):
    store.add_category(conn, new)
    return {"category": new}


def _rename_category(old: str):
    def run(conn, new):
        store.rename_category(conn, old, new)
        return {"category": new}
    return run


def _remove_category(name: str):
    def run(conn, _):
        store.remove_category(conn, name)
        return {"removed": name}
    return run


def _add_subcategory(category: str):
    def run(conn, new):
        store.add_subcategory(conn, category, new)
        return {"category": category, "subcategory": new}
    return run


def _rename_subcategory(category: str, old: str):
    def run(conn, new):
        store.rename_subcategory(conn, category, old, new)
        return {"category": category, "subcategory": new}
    return run


def _remove_subcategory(category: str, sub: str):
    def run(conn, _):
        store.remove_subcategory(conn, category, sub)
        return {"removed": sub}
    return run


def _transfer_routes(app: FastAPI, url: str, today: Callable[[], date]) -> None:
    @app.get("/api/accounts", response_model=m.AccountsOut)
    def accounts():
        with store.connect(url) as conn:
            return transfers.accounts(conn, today=today())

    @app.get("/api/transfers", response_model=list[m.TransferOut])
    def list_transfers():
        with store.connect(url) as conn:
            return transfers.listing(conn, today=today())

    @app.post("/api/transfers", response_model=m.TransferOut, status_code=201)
    async def record_transfer(request: Request):
        try:
            body = await request.json()
        except ValueError:
            body = None
        args = _transfer_request(body)
        if isinstance(args, tuple):
            code, detail = args
            return _refusal(detail, code=code)
        # ponytail: synchronous store calls inside an async route, as in _set_colour.
        with _editing(url, request) as conn:
            try:
                made = transfers.record(
                    conn, **args, today=today(), now=datetime.now())
            except transfers.BadRequest as exc:
                return _refusal(str(exc), code=exc.code, **exc.params)
            return _transfer_row(conn, made.id, today())

    @app.delete("/api/transfers/{transfer_id}", status_code=204)
    async def undo_transfer(transfer_id: str, request: Request):
        with _editing(url, request) as conn:
            try:
                transfers.undo(conn, transfer_id, today=today())
            except transfers.NoSuchTransfer:
                return _refusal("no such transfer", 404, code="no_such_transfer")
        return Response(status_code=204)


_CASH_EXPECTED = re.compile(r"-?[0-9]{1,12}(\.[0-9]{1,2})?")


def _is_amount(value: object, pattern: re.Pattern[str]) -> bool:
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def _cash_edit_request(body: object) -> dict | tuple[str, str]:
    """The arguments of cash_edits.record read from a POST body, or (code, detail) for a malformed one."""
    if not isinstance(body, dict):
        return _bad("body must be an object")
    if not _is_amount(body.get("counted"), _PLAN_AMOUNT):
        return _bad("counted must be 0 or more with at most 2 decimals")
    if not _is_amount(body.get("expected"), _CASH_EXPECTED):
        return _bad("expected must be a number with at most 2 decimals")
    if body.get("kind") not in tuple(CASH_EDITS_KIND_CHECK):
        return _bad("kind must be spending, income or correction")
    if not all(isinstance(body.get(f), str | None) for f in ("category", "subcategory")):
        return _bad("category and subcategory must be strings or null")
    return {
        "counted": Decimal(body["counted"]), "expected": Decimal(body["expected"]), "kind": body["kind"],
        "category": body.get("category"), "subcategory": body.get("subcategory"),
    }


def _cash_edit_routes(app: FastAPI, url: str, today: Callable[[], date]) -> None:
    @app.get("/api/cash-edits", response_model=list[m.CashEditOut])
    def list_cash_edits():
        with store.connect(url) as conn:
            return [dataclasses.asdict(e) for e in cash_edits.listing(conn, today=today())]

    @app.post("/api/cash-edits", response_model=m.CashEditOut, status_code=201)
    async def record_cash_edit(request: Request):
        try:
            body = await request.json()
        except ValueError:
            body = None
        args = _cash_edit_request(body)
        if isinstance(args, tuple):
            code, detail = args
            return _refusal(detail, code=code)
        # ponytail: synchronous store calls inside an async route, as in _set_colour.
        with _editing(url, request) as conn:
            try:
                made = cash_edits.record(
                    conn, **args, today=today(), now=datetime.now())
            except cash_edits.BadRequest as exc:
                return _refusal(str(exc), code=exc.code, **exc.params)
            except cash_edits.Stale as exc:
                return _refusal(str(exc), 409, code=exc.code, **exc.params)
            return dataclasses.asdict(made)

    @app.delete("/api/cash-edits/{edit_id}", status_code=204)
    async def undo_cash_edit(edit_id: str, request: Request):
        with _editing(url, request) as conn:
            try:
                cash_edits.undo(conn, edit_id, today=today())
            except cash_edits.NoSuchCashEdit:
                return _refusal("no such cash edit", 404, code="no_such_cash_edit")
        return Response(status_code=204)


def _note(body: object) -> str | None:
    """The trimmed reason of a not-counted body, or None when it isn't 1 to 200 characters."""
    note = body.get("note") if isinstance(body, dict) else None
    if not isinstance(note, str):
        return None
    note = note.strip()
    return note if 0 < len(note) <= 200 else None


def _not_counted_routes(app: FastAPI, url: str, today: Callable[[], date]) -> None:
    def edit(request: Request, transaction_id: str, note: str | None, run: Callable[[store.Connection], object]):
        def answer():
            run(conn)
            return {"transaction_id": transaction_id, "note": note}

        # ponytail: synchronous store calls inside an async route, as in _set_colour.
        with _editing(url, request) as conn:
            return _category_edit(answer)

    @app.put("/api/transactions/{transaction_id}/not-counted", response_model=m.NotCountedOut)
    async def leave_transaction_out(transaction_id: str, request: Request):
        note = _note(await _json_body(request))
        if note is None:
            return _refusal(_REASON_SHAPE, code="reason_length")
        return edit(
            request, transaction_id, note,
            lambda conn: not_counted.leave_out(conn, transaction_id, note, today=today()))

    @app.delete("/api/transactions/{transaction_id}/not-counted", response_model=m.NotCountedOut)
    async def count_transaction_again(transaction_id: str, request: Request):
        return edit(
            request, transaction_id, None,
            lambda conn: not_counted.count_again(conn, transaction_id, today=today()))


def _salary_answer(run: Callable[[], object]):
    """Run a read or an edit of a salary's month; its refusals become 404, 400 or 409."""
    try:
        return run()
    except store.NoSuchTransaction:
        return _refusal("no such transaction", 404, code="no_such_transaction")
    except salary.NoAnswer:
        return _refusal("this salary has no month", 404, code="salary_no_month")
    except salary.MonthNotOffered:
        return _refusal("this month can't be chosen", code="month_not_offered")
    except salary.NotASalary:
        return _refusal("this is not a salary", 409, code="not_a_salary")
    except (salary.SplitSalary, salary.OnlyMonth) as exc:
        return _refusal(str(exc), 409, code=exc.code)
    except EntryRefused as exc:
        return _refusal(str(exc), 409, code="entry_refused")


def _month_request(query: Mapping[str, str]) -> dict | tuple[str, str]:
    """month and start read from a preview's query or a PUT body, or (code, detail) for a malformed one."""
    month, start = query.get("month"), query.get("start")
    if not isinstance(month, str) or not _MONTH.fullmatch(month):
        return _bad("month must be YYYY-MM")
    if start is not None and parse_day(start) is None:
        return _bad("start must be YYYY-MM-DD")
    return {"month": month, "start": parse_day(start)}


def _month_body(body: object) -> dict | tuple[str, str]:
    """The arguments of salary.save read from a PUT body, or (code, detail) for a malformed one."""
    if not isinstance(body, dict) or body.get("start") is None:
        return _bad("body must have month and start")
    return _month_request(body)  # type: ignore[return-value]  # a start that is there parses or is refused


def _salary_routes(app: FastAPI, url: str, today: Callable[[], date]) -> None:
    @app.get("/api/salaries/{transaction_id}", response_model=m.SalaryOut)
    def read_salary(transaction_id: str):
        with store.connect(url) as conn:
            return _salary_answer(lambda: salary.read(conn, transaction_id))

    @app.get("/api/salaries/{transaction_id}/preview", response_model=m.EffectOut)
    def preview_salary_month(transaction_id: str, request: Request):
        with store.connect(url) as conn:
            if request.query_params.get("remove") == "true":
                return _salary_answer(lambda: salary.preview_removal(conn, transaction_id, today=today()))
            asked = _month_request(request.query_params)
            if isinstance(asked, tuple):
                code, detail = asked
                return _refusal(detail, code=code)
            return _salary_answer(lambda: salary.preview(conn, transaction_id, **asked, today=today()))

    @app.put("/api/salaries/{transaction_id}/month", response_model=m.EffectOut)
    async def set_salary_month(transaction_id: str, request: Request):
        asked = _month_body(await _json_body(request))
        if isinstance(asked, tuple):
            code, detail = asked
            return _refusal(detail, code=code)
        # ponytail: synchronous store calls inside an async route, as in _set_colour.
        with _editing(url, request) as conn:
            return _salary_answer(lambda: salary.save(conn, transaction_id, **asked, today=today()))

    @app.delete("/api/salaries/{transaction_id}/month", response_model=m.EffectOut)
    async def remove_salary_month(transaction_id: str, request: Request):
        with _editing(url, request) as conn:
            return _salary_answer(lambda: salary.remove(conn, transaction_id, today=today()))


def _bank_job() -> str | None:
    """The full name of the bank job; None where the app can't start one."""
    return os.environ.get("MONEYFLOW_BANK_JOB") or None


def _bank_load(conn) -> m.BankLoadOut:
    found = bank_load_state.read(conn, now=datetime.now(UTC))
    return m.BankLoadOut(can_load=_bank_job() is not None, **dataclasses.asdict(found))


def _start_bank_load(conn) -> int:
    """Start a run if the app can; the status of the answer."""
    job = _bank_job()
    if job is None:
        return 503
    started = bank_load_state.start(
        conn, now=datetime.now(UTC), run_job=lambda: cloud_run.run_job(job), say=log.line)
    return {None: 409, True: 202, False: 503}[started]


def _bank_load_routes(app: FastAPI, url: str, today: Callable[[], date]) -> None:
    @app.get("/api/bank-load", response_model=m.BankLoadOut)
    def read_bank_load():
        with store.connect(url) as conn:
            return _bank_load(conn)

    @app.post("/api/bank-load", response_model=m.BankLoadOut, status_code=202)
    def start_bank_load(request: Request):
        with _editing(url, request) as conn:
            status = _start_bank_load(conn)
            return JSONResponse(_bank_load(conn).model_dump(mode="json"), status_code=status)

    _held_routes(app, url, today)
    _changed_answer_routes(app, url)


def _changed_answer_routes(app: FastAPI, url: str) -> None:
    @app.post("/api/bank-load/answers-changed/{transaction_id}/seen", response_model=m.BankLoadOut)
    def see_changed_answer(transaction_id: str, request: Request):
        def answer():
            with _editing(url, request) as conn:
                store.take_answer_changed(conn, transaction_id, now=datetime.now(UTC))
                return _bank_load(conn)

        return _refused_answer(answer)


def _refused_answer(run: Callable[[], object]):
    """Run a write on the load, an answer for a held row or the OK on a changed one; its refusals become 404, 409, 422 or 503. The text of one never goes out."""
    try:
        return run()
    except store.NotHeld:
        return _refusal("not held", 404, code="not_held")
    except store.BankLoadGoing:
        return _refusal("a load is going", 409, code="load_going")
    except BuildRefused as exc:
        return _refusal(exc.code or "other", 422, code=exc.code or "other")
    except EntryRefused:
        return _refusal("other", 422, code="other")
    except rates.NoRate:
        return _refusal("no rate", 503, code="no_rate", day=None)


async def _answer_held(url: str, request: Request, save: Callable[..., None], today: Callable[[], date]):
    """Run `save(conn, ...)` in the thread pool, as it may ask for rates; the answer is the state of the load."""

    def answer():
        with _editing(url, request) as conn:
            save(conn, today=today(), now=lambda: datetime.now(UTC), fetch=rates.fetch_url)
            return _bank_load(conn)

    return await run_in_threadpool(_refused_answer, answer)


def _held_routes(app: FastAPI, url: str, today: Callable[[], date]) -> None:
    @app.post("/api/bank-load/held/{transaction_id}/spending", response_model=m.BankLoadOut)
    async def count_held_as_spending(transaction_id: str, request: Request):
        body = await _json_body(request)
        if not _category_body_ok(body):
            return _refusal(_CATEGORY_SHAPE, code="bad_request")
        save = partial(
            bank_held.count_as_spending, transaction_id=transaction_id, category=body["category"],
            subcategory=body["subcategory"])
        return await _answer_held(url, request, save, today)

    @app.post("/api/bank-load/held/{transaction_id}/not-counted", response_model=m.BankLoadOut)
    async def leave_held_out(transaction_id: str, request: Request):
        note = _note(await _json_body(request))
        if note is None:
            return _refusal(_REASON_SHAPE, code="reason_length")
        save = partial(bank_held.leave_out, transaction_id=transaction_id, note=note)
        return await _answer_held(url, request, save, today)


def _person(email: str, listed: tuple[str, ...], stored: Mapping[str, str], you: str) -> m.PersonOut:
    on_list = email in listed
    role = role_of(email, listed, stored) if on_list else stored[email]
    return m.PersonOut(email=email, role=role, listed=on_list, you=email == you)


def _listed(gate: Gate) -> tuple[str, ...]:
    if gate.people is None:
        refused = HTTPException(404, "no people here")
        refused.code = "no_people_here"
        raise refused
    return gate.people


async def _set_role(url: str, email: str, request: Request, listed: tuple[str, ...]):
    body = await _json_body(request)
    role = body.get("role") if isinstance(body, dict) else None
    if role not in ROLES:
        return _refusal(f"role must be {' or '.join(ROLES)}", code="bad_request")
    email = email.strip().lower()
    # ponytail: synchronous store calls inside an async route, as in _set_colour.
    with _editing(url, request) as conn:
        if email not in listed and email not in store.load_access(conn):
            return _refusal("no such person", 404, code="no_such_person")
        try:
            store.set_access(conn, email, role, listed=listed, actor=request.state.who)
        except BadAddress as refused:
            return _refusal(str(refused), code="bad_address")
        except NotAnOwner as refused:
            return _refusal(str(refused), 403, code="owners_only")
        except AccessRefused as refused:
            return _refusal(str(refused), 409, code="last_owner")
        return _person(email, listed, store.load_access(conn), request.state.who)


async def _set_language(url: str, request: Request):
    body = await _json_body(request)
    chosen = body.get("language") if isinstance(body, dict) else None
    if not isinstance(chosen, str) or not re.fullmatch(LANGUAGE_PATTERN, chosen):
        return _refusal("language must be two letters a to z", code="bad_request")
    with _editing(url, request) as conn:
        store.set_language(conn, request.state.who, chosen)
    return {"language": chosen}


def _language_routes(app: FastAPI, url: str) -> None:
    @app.put("/api/me/language", response_model=m.LanguageOut)
    async def set_language(request: Request):
        return await _set_language(url, request)


def _people_routes(app: FastAPI, url: str, gate: Gate) -> None:
    @app.get("/api/people", response_model=list[m.PersonOut])
    def people(request: Request):
        listed = _listed(gate)
        with store.connect(url) as conn:
            stored = store.load_access(conn)
        off_list = [email for email in stored if email not in listed]
        return [_person(email, listed, stored, request.state.who) for email in (*listed, *off_list)]

    @app.put("/api/people/{email}", response_model=m.PersonOut)
    async def set_role(email: str, request: Request):
        return await _set_role(url, email, request, _listed(gate))


def _refusal_handlers(app: FastAPI) -> None:
    """Every refusal that is raised, not returned, gets its code here."""

    @app.exception_handler(NoAccess)
    def _no_access(request: Request, exc: NoAccess) -> JSONResponse:
        return JSONResponse(exc.body, status_code=403)

    @app.exception_handler(screens.NoSuchMonth)
    def _no_month(request: Request, exc: screens.NoSuchMonth) -> JSONResponse:
        return _refusal("no such month", 404, code="no_such_month")

    @app.exception_handler(BuildRefused)
    def _refused(request: Request, exc: BuildRefused) -> JSONResponse:
        code = exc.refusal or exc.code or "books_refused"
        params = {"transaction": exc.transaction_id} if code == "books_refused" else exc.params
        return _refusal(str(exc), 409, code=code, **params)

    @app.exception_handler(Busy)
    def _busy(request: Request, exc: Busy) -> JSONResponse:
        return _refusal(str(exc), 409, code="busy")

    @app.exception_handler(store.NotLive)
    def _not_live(request: Request, exc: store.NotLive) -> JSONResponse:
        return _refusal(str(exc), 409, code="is_copy")

    @app.exception_handler(RequestValidationError)
    def _invalid(request: Request, exc: RequestValidationError) -> JSONResponse:
        return _refusal(jsonable_encoder(exc.errors()), 422, code="bad_request")

    @app.exception_handler(StarletteHTTPException)
    def _http(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        status = exc.status_code
        default = "not_found" if status == 404 else "internal" if status >= 500 else "bad_request"
        body = codes.body(getattr(exc, "code", default), exc.detail)
        return JSONResponse(body, status_code=status, headers=exc.headers)

    @app.exception_handler(pymongo.errors.PyMongoError)
    def _unavailable(request: Request, exc: Exception) -> JSONResponse:
        log.line("ERROR", error=type(exc).__name__, code=getattr(exc, "code", None))
        return _refusal("store unavailable", 503, code="store_unavailable")


def create_app(db_url: str | None, today: Callable[[], date], gate: Gate) -> FastAPI:
    url = db_url or os.environ.get("MONEYFLOW_DATABASE_URL")
    if not url:
        raise RuntimeError("MONEYFLOW_DATABASE_URL is not set")
    app = FastAPI(
        title="MoneyFlow", docs_url=None, redoc_url=None, openapi_url=None,
        dependencies=[Depends(checker(url, gate))],
    )
    app.add_middleware(GateMiddleware, gate=gate)
    # added last, so it is outside the gate
    app.add_middleware(RequestLog)

    _refusal_handlers(app)

    @app.get("/api/meta", response_model=m.Meta)
    def meta(request: Request):
        role = request.state.role
        who = request.state.who
        with store.connect(url) as conn:
            found = dataclasses.asdict(screens.meta(conn, today=today()))
            me = m.MeOut(
                email=who, role=role, people=gate.people is not None and role == OWNER,
                language=store.language_of(conn, who))
            return found | {"not_live": store.load_not_live(conn), "version": version("moneyflow"), "me": me}

    @app.get("/api/cycle", response_model=m.CycleScreen)
    def cycle(month: str | None = None, currency: Currency = "ALL"):
        with store.connect(url) as conn:
            return screens.cycle(conn, today=today(), month=month, view=currency)

    @app.get("/api/months", response_model=m.MonthsScreen)
    def months(currency: Currency = "ALL"):
        with store.connect(url) as conn:
            return screens.months(conn, today=today(), view=currency)

    @app.get("/api/transactions", response_model=m.TransactionsScreen)
    def transactions(
        month: str | None = None, category: str | None = None, text: str | None = None, currency: Currency = "ALL"
    ):
        with store.connect(url) as conn:
            return screens.transactions(
                conn, today=today(), month=month, view=currency, category=category, text=text)

    @app.get("/api/plan", response_model=m.PlanScreen)
    def plan(currency: Currency = "ALL"):
        with store.connect(url) as conn:
            return screens.plan(conn, today=today(), view=currency)

    @app.get("/api/categories", response_model=m.CategoriesScreen)
    def categories():
        with store.connect(url) as conn:
            return screens.categories(conn, today=today())

    @app.put("/api/categories/{name}/colour", response_model=m.ColourOut)
    async def set_colour(name: str, request: Request):
        return await _set_colour(url, name, request)

    @app.put("/api/plan", response_model=m.PlanLineOut)
    async def set_plan_amount(request: Request):
        return await _set_plan_amount(url, request, today)

    @app.put("/api/plan/due-day", response_model=m.PlanDueDayOut)
    async def set_due_day(request: Request):
        return await _set_due_day(url, request, today)

    @app.put("/api/plan/closed", response_model=m.PlanClosedOut)
    async def set_line_closed(request: Request):
        return await _set_line_closed(url, request, today)

    @app.post("/api/categories")
    async def add_category(request: Request):
        return await _edit(url, request, _add_category, ok=201)

    @app.patch("/api/categories/{name}")
    async def rename_category(name: str, request: Request):
        return await _edit(url, request, _rename_category(name))

    @app.delete("/api/categories/{name}")
    async def remove_category(name: str, request: Request):
        return await _edit(url, request, _remove_category(name), named=False)

    @app.post("/api/categories/{name}/subcategories")
    async def add_subcategory(name: str, request: Request):
        return await _edit(url, request, _add_subcategory(name), ok=201)

    @app.patch("/api/categories/{name}/subcategories/{sub}")
    async def rename_subcategory(name: str, sub: str, request: Request):
        return await _edit(url, request, _rename_subcategory(name, sub))

    @app.delete("/api/categories/{name}/subcategories/{sub}")
    async def remove_subcategory(name: str, sub: str, request: Request):
        return await _edit(url, request, _remove_subcategory(name, sub), named=False)

    @app.put("/api/transactions/{transaction_id}/category", response_model=m.RulingChangeOut)
    async def set_transaction_category(transaction_id: str, request: Request):
        try:
            body = await request.json()
        except ValueError:
            body = None
        if not _category_body_ok(body):
            return _refusal(_CATEGORY_SHAPE, code="bad_request")
        # ponytail: synchronous store calls inside an async route, as in _set_colour.
        with _editing(url, request) as conn:
            return _category_edit(lambda: category_edit.set_category(
                conn, transaction_id, body["category"], body["subcategory"], today=today()))

    @app.delete("/api/transactions/{transaction_id}/category", response_model=m.RulingChangeOut)
    async def clear_transaction_category(transaction_id: str, request: Request):
        with _editing(url, request) as conn:
            return _category_edit(lambda: category_edit.clear_category(conn, transaction_id, today=today()))

    @app.get("/api/transactions/{transaction_id}/history", response_model=list[m.RulingChangeOut])
    def transaction_history(transaction_id: str):
        with store.connect(url) as conn:
            if not store.transaction_exists(conn, transaction_id):
                return _refusal("no such transaction", 404, code="no_such_transaction")
            return store.load_ruling_changes(conn, transaction_id)

    _not_counted_routes(app, url, today)
    _salary_routes(app, url, today)
    _bank_load_routes(app, url, today)
    _transfer_routes(app, url, today)
    _cash_edit_routes(app, url, today)
    _people_routes(app, url, gate)
    _language_routes(app, url)

    _mount_ui(app)
    return app
