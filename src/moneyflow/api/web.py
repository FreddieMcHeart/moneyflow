"""Read-only JSON API for the web UI. Every route is a GET; the numbers come from `services.screens`."""

import os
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
    def categories(month: str | None = None, currency: Currency = "ALL"):
        with store.connect(url) as conn:
            return screens.categories(conn, today=today(), month=month, view=currency)

    _mount_ui(app)
    return app
