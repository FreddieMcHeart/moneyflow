"""The documents `language:<email>` in build_state: the language each person chose (MF-58)."""

import re

from pymongo.client_session import ClientSession
from pymongo.errors import DuplicateKeyError

from moneyflow.storage.mongo import MongoStore, _in_transaction, _record
from moneyflow.storage.mongo_checks import LANGUAGE_PATTERN


def language_of(store: MongoStore, email: str, *, session: ClientSession | None = None) -> str | None:
    """None when nothing was chosen, or what is stored isn't a language code."""
    found = store.db.build_state.find_one({"_id": f"language:{email}"}, session=session) or {}
    chosen = found.get("language")
    return chosen if isinstance(chosen, str) and re.fullmatch(LANGUAGE_PATTERN, chosen) else None


def set_language(store: MongoStore, email: str, language: str) -> None:
    """Raises NotLive."""
    key = {"_id": f"language:{email}"}

    def body(session: ClientSession) -> None:
        old = language_of(store, email, session=session)
        store.db.build_state.replace_one(key, {**key, "language": language}, upsert=True, session=session)
        _record(store, session, "me.language", email, old, language)

    try:
        _in_transaction(store, body)
    except DuplicateKeyError:
        # another first save inserted the document meanwhile: a new try replaces it
        _in_transaction(store, body)
