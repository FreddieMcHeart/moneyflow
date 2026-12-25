"""Every document of the store at once, for a copy of it."""

from itertools import batched

from moneyflow.storage.marks import LOADING, MARKS
from moneyflow.storage.mongo import _ONE_PAGE, COLLECTIONS, INDEX_NAMES, MongoStore

_BATCH = 500
# The move of MF-36 emptied this collection and left it in the database.
_RETIRED = "people"


class UnknownCollection(Exception):
    """The database has a collection that COLLECTIONS doesn't; the text names it."""


def _holds_nothing(store: MongoStore, collection: str) -> bool:
    return collection == _RETIRED and store.db[collection].find_one() is None


def _refuse_unknown(store: MongoStore) -> None:
    found = sorted(set(store.db.list_collection_names()) - set(COLLECTIONS))
    unknown = [name for name in found if not _holds_nothing(store, name)]
    if unknown:
        raise UnknownCollection(f"the database has a collection this version doesn't know: {', '.join(unknown)}")


def _is_mark(collection: str, document: dict) -> bool:
    return collection == "build_state" and document["_id"] in MARKS


def without_marks(documents: dict[str, list[dict]]) -> dict[str, list[dict]]:
    """The same documents, the two marks left out."""
    return {name: [d for d in found if not _is_mark(name, d)] for name, found in documents.items()}


def read_all(store: MongoStore) -> dict[str, list[dict]]:
    """Every collection in one transaction, without the two marks."""
    _refuse_unknown(store)  # a transaction can't list the collections
    with store.client.start_session() as session, session.start_transaction():
        return without_marks({
            name: list(store.db[name].find({}, session=session, batch_size=_ONE_PAGE)) for name in COLLECTIONS
        })


def fill(store: MongoStore, documents: dict[str, list[dict]]) -> None:
    """Insert the documents in batches of 500."""
    for name, found in documents.items():
        for batch in batched(found, _BATCH):
            store.db[name].insert_many(list(batch))


def empty(store: MongoStore) -> None:
    """Delete every document but the `loading` mark: a load that empties the store stays closed."""
    for name in COLLECTIONS:
        store.db[name].delete_many({"_id": {"$ne": LOADING}} if name == "build_state" else {})


def has_indexes(store: MongoStore) -> bool:
    """Whether every index of the store is there."""
    return all(index in store.db[collection].index_information() for collection, index in INDEX_NAMES)
