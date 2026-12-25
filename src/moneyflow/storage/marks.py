"""The marks of build_state that close a store to changes: `not_live` (a copy) and `loading` (a load that runs)."""

from datetime import UTC, datetime

from pymongo.client_session import ClientSession
from pymongo.database import Database

NOT_LIVE = "not_live"
LOADING = "loading"
MARKS = (NOT_LIVE, LOADING)


class NotLive(Exception):
    def __init__(self) -> None:
        super().__init__("This is a copy, changes are off")


def refuse_not_live(db: Database, session: ClientSession) -> None:
    """Raise NotLive when either mark is in build_state."""
    if db.build_state.find_one({"_id": {"$in": list(MARKS)}}, {"_id": 1}, session=session):
        raise NotLive


def _put(store, mark: str, fields: dict) -> None:
    store.db.build_state.replace_one({"_id": mark}, {"_id": mark, **fields}, upsert=True)


def put_not_live(store, live_at: str | None, *, since: datetime) -> None:
    """The mark with its time, a naive datetime in UTC."""
    _put(store, NOT_LIVE, {"live_at": live_at, "since": since})


def mark_not_live(store, live_at: str | None) -> None:
    """Mark the store as a copy; `live_at` is the address of the live app."""
    put_not_live(store, live_at, since=datetime.now(UTC).replace(tzinfo=None))


def clear_not_live(store) -> None:
    """Remove the mark."""
    store.db.build_state.delete_one({"_id": NOT_LIVE})


def load_not_live(store) -> dict | None:
    """`live_at` and `since` (aware UTC) of the mark, None without it."""
    found = store.db.build_state.find_one({"_id": NOT_LIVE})
    return found and {"live_at": found["live_at"], "since": found["since"].replace(tzinfo=UTC)}


def mark_loading(store) -> None:
    _put(store, LOADING, {})


def clear_loading(store) -> None:
    store.db.build_state.delete_one({"_id": LOADING})


def is_loading(store) -> bool:
    return store.db.build_state.find_one({"_id": LOADING}) is not None
