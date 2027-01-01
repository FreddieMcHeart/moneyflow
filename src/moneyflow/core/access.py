"""Who may do what: the roles of the people on the list (MF-57)."""

from collections.abc import Mapping, Sequence

OWNER, EDITOR, CLOSED, WAITING = "owner", "editor", "closed", "waiting"
ROLES = (OWNER, EDITOR, CLOSED)


class BadAddress(ValueError):
    def __init__(self) -> None:
        super().__init__("not an email address")


class AccessRefused(Exception):
    """A refused change; the text is the refusal."""


class NotAnOwner(Exception):
    def __init__(self) -> None:
        super().__init__("only an owner can do this")


def address(text: str) -> str:
    found = text.strip().lower()
    parts = found.split("@")
    if len(parts) != 2 or not all(parts) or len(found.split()) != 1:
        raise BadAddress
    return found


def role_of(email: str, listed: Sequence[str], stored: Mapping[str, str]) -> str:
    """The role of an address that is on the list."""
    email = email.lower()
    if email in stored:
        return stored[email] if stored[email] in ROLES else CLOSED
    # the first owner: the first on the list while nobody on the list is a stored owner
    if email == listed[0] and OWNER not in map(stored.get, listed):
        return OWNER
    return WAITING


def changed(
    stored: Mapping[str, str], email: str, role: str, listed: Sequence[str] | None
) -> dict[str, str]:
    """The roles after the change. `listed` is None from the command, which doesn't know the list."""
    roles = dict(stored)
    if roles.get(email) == role:
        return roles
    if listed is not None and role_of(listed[0], listed, stored) == OWNER:
        roles.setdefault(listed[0], OWNER)
    roles[email] = role
    if OWNER not in (roles.values() if listed is None else map(roles.get, listed)):
        had_owner = listed is not None or OWNER in stored.values()
        raise AccessRefused("at least one owner must stay" if had_owner else "name an owner first")
    return roles
