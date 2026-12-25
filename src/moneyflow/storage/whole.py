"""Every document of the store at once, for a copy of it."""


class UnknownCollection(Exception):
    """The database has a collection that COLLECTIONS doesn't; the text names it."""


def read_all(store) -> dict[str, list[dict]]:
    """Every collection in one transaction, without the two marks."""
    return {}


def fill(store, documents: dict[str, list[dict]]) -> None:
    """Insert the documents in batches of 500."""


def empty(store) -> None:
    """Delete every document."""


def has_indexes(store) -> bool:
    """Whether every index of the store is there."""
    return False
