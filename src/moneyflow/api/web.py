"""Read-only JSON API for the screens (MF-10/T1). Stub: no routes yet."""

from collections.abc import Callable
from datetime import date

from fastapi import FastAPI


def create_app(db_url: str | None = None, today: Callable[[], date] = date.today) -> FastAPI:
    return FastAPI()
