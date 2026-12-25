"""The marks of build_state that close a store to changes: `not_live` (a copy) and `loading` (a load that runs)."""

from pymongo.client_session import ClientSession
from pymongo.database import Database

NOT_LIVE = "not_live"
LOADING = "loading"


class NotLive(Exception):
    def __init__(self) -> None:
        super().__init__("This is a copy, changes are off")


def refuse_not_live(db: Database, session: ClientSession) -> None:
    """Raise NotLive when either mark is in build_state."""


def mark_not_live(store, live_at: str | None) -> None:
    """Mark the store as a copy; `live_at` is the address of the live app."""


def clear_not_live(store) -> None:
    """Remove the mark."""


def load_not_live(store) -> dict | None:
    """`live_at` and `since` of the mark, None without it."""
    return None
