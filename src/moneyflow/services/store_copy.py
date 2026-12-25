"""The encrypted copy of the store in one file."""

from datetime import datetime
from pathlib import Path

from moneyflow.storage import store


class CopyRefused(Exception):
    """The copy is not saved or not loaded; the text says why."""


def save_copy(conn: store.Connection, path: Path, passphrase: str, *, now: datetime) -> dict[str, int]:
    """Write the copy; the count of documents per collection."""
    return {}


def load_copy(conn: store.Connection, path: Path, passphrase: str, *, live: bool, now: datetime) -> dict[str, int]:
    """Load the copy into an empty store; the count of documents per collection."""
    return {}


def check_copy(conn: store.Connection, path: Path, passphrase: str) -> dict[str, tuple[int, int, int]]:
    """(missing, extra, different) per collection, comparing the store with the file."""
    return {}
