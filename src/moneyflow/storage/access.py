"""The document `access` in build_state: the stored role of each person (MF-57)."""

from collections.abc import Sequence

from pymongo.client_session import ClientSession
from pymongo.errors import DuplicateKeyError

from moneyflow.core.access import CLOSED, OWNER, ROLES, NotAnOwner, address, changed, role_of
from moneyflow.storage.mongo import MongoStore, _in_transaction, _record

_ID = {"_id": "access"}


def load_access(store: MongoStore, *, session: ClientSession | None = None) -> dict[str, str]:
    """In the order the people were first stored; an unknown word is closed."""
    found = store.db.build_state.find_one(_ID, session=session) or {"people": []}
    return {p["email"]: p["role"] if p["role"] in ROLES else CLOSED for p in found["people"]}


def set_access(
    store: MongoStore, email: str, role: str, *, listed: Sequence[str] | None, actor: str | None
) -> str | None:
    """Give the role and answer the one stored before.

    `actor` is who asks; they must still be an owner inside the transaction.
    Raises BadAddress, NotAnOwner, AccessRefused, NotLive, ValueError.
    """
    if role not in ROLES:
        raise ValueError(f"unknown role {role!r}")
    email = address(email)

    def body(session: ClientSession) -> str | None:
        stored = load_access(store, session=session)
        if actor is not None and role_of(actor, listed, stored) != OWNER:
            raise NotAnOwner
        roles = changed(stored, email, role, listed)
        if roles != stored:
            people = [{"email": e, "role": r} for e, r in roles.items()]
            store.db.build_state.replace_one(_ID, {**_ID, "people": people}, upsert=True, session=session)
            # the target last: the record of a first owner added by this change comes before it
            for person in sorted(roles, key=lambda e: e == email):
                if roles[person] != stored.get(person):
                    _record(store, session, "access.role", person, stored.get(person), roles[person])
        return stored.get(email)

    try:
        return _in_transaction(store, body)
    except DuplicateKeyError:
        # another first change inserted the document meanwhile: a new try reads it
        return _in_transaction(store, body)
