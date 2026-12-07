"""JSON API for the web UI. Every route is a GET except one write, `PUT /api/categories/{name}/colour`; the numbers come from `services.screens`."""

import hmac
import os
import re
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Literal

import psycopg
import pymongo.errors
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from moneyflow.api import web_models as m
from moneyflow.core.model import BuildRefused
from moneyflow.services import screens
from moneyflow.storage import store
from moneyflow.storage.mongo_checks import CATEGORY_COLOUR_PATTERN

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


async def _set_colour(url: str, write_token: str, name: str, request: Request):
    if not write_token:
        return JSONResponse({"detail": "writes are off: MF_WRITE_TOKEN is not set"}, status_code=403)
    scheme, _, given = request.headers.get("authorization", "").partition(" ")
    if scheme != "Bearer" or not hmac.compare_digest(given.encode(), write_token.encode()):
        return JSONResponse({"detail": "write token missing or wrong"}, status_code=401)
    try:
        body = await request.json()
    except ValueError:
        body = None
    colour = body.get("colour") if isinstance(body, dict) else None
    if not isinstance(colour, str) or not re.fullmatch(CATEGORY_COLOUR_PATTERN, colour):
        return JSONResponse({"detail": "colour must be #rrggbb, lower-case hex"}, status_code=400)
    # ponytail: the store call is synchronous inside an async route; one local user, move it to a thread
    # if requests ever overlap.
    try:
        with store.connect(url) as conn:
            store.set_category_colour(conn, name, colour)
    except KeyError:
        return JSONResponse({"detail": "no such category"}, status_code=404)
    return {"category": name, "colour": colour}


def create_app(db_url: str | None = None, today: Callable[[], date] = date.today) -> FastAPI:
    url = db_url or os.environ.get("MONEYFLOW_DATABASE_URL")
    if not url:
        raise RuntimeError("MONEYFLOW_DATABASE_URL is not set")
    app = FastAPI(title="MoneyFlow", docs_url=None, redoc_url=None, openapi_url=None)

    @app.exception_handler(screens.NoSuchMonth)
    def _no_month(request: Request, exc: screens.NoSuchMonth) -> JSONResponse:
        return JSONResponse({"detail": "no such month"}, status_code=404)

    @app.exception_handler(BuildRefused)
    def _refused(request: Request, exc: BuildRefused) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=409)

    @app.exception_handler(psycopg.OperationalError)
    @app.exception_handler(pymongo.errors.PyMongoError)
    def _unavailable(request: Request, exc: Exception) -> JSONResponse:
        return JSONResponse({"detail": "store unavailable"}, status_code=503)

    @app.exception_handler(Exception)
    def _internal(request: Request, exc: Exception) -> JSONResponse:
        return JSONResponse({"detail": "internal error"}, status_code=500)

    @app.get("/api/meta", response_model=m.Meta)
    def meta():
        with store.connect(url) as conn:
            return screens.meta(conn, today=today())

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

    write_token = os.environ.get("MONEYFLOW_WRITE_TOKEN", "")

    @app.put("/api/categories/{name}/colour", response_model=m.ColourOut)
    async def set_colour(name: str, request: Request):
        return await _set_colour(url, write_token, name, request)

    _mount_ui(app)
    return app
