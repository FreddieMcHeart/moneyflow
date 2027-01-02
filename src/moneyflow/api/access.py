"""The role check on the routes under /api (MF-57, spec section 4)."""

from collections.abc import Callable, Mapping

from fastapi import Request

from moneyflow.api import codes
from moneyflow.api.gate import Gate
from moneyflow.core.access import CLOSED, EDITOR, OWNER, WAITING, role_of
from moneyflow.storage import store

# the lowest role of every route under /api; a route that is missing here is refused
LOWEST: Mapping[tuple[str, str], str] = {
    **dict.fromkeys((
        ("GET", "/api/accounts"),
        ("GET", "/api/bank-load"),
        ("POST", "/api/bank-load"),
        ("POST", "/api/bank-load/answers-changed/{transaction_id}/seen"),
        ("POST", "/api/bank-load/held/{transaction_id}/not-counted"),
        ("POST", "/api/bank-load/held/{transaction_id}/spending"),
        ("GET", "/api/cash-edits"),
        ("POST", "/api/cash-edits"),
        ("DELETE", "/api/cash-edits/{edit_id}"),
        ("GET", "/api/categories"),
        ("POST", "/api/categories"),
        ("DELETE", "/api/categories/{name}"),
        ("PATCH", "/api/categories/{name}"),
        ("PUT", "/api/categories/{name}/colour"),
        ("POST", "/api/categories/{name}/subcategories"),
        ("DELETE", "/api/categories/{name}/subcategories/{sub}"),
        ("PATCH", "/api/categories/{name}/subcategories/{sub}"),
        ("GET", "/api/cycle"),
        ("PUT", "/api/me/language"),
        ("GET", "/api/meta"),
        ("GET", "/api/months"),
        ("GET", "/api/plan"),
        ("PUT", "/api/plan"),
        ("PUT", "/api/plan/closed"),
        ("PUT", "/api/plan/due-day"),
        ("GET", "/api/salaries/{transaction_id}"),
        ("DELETE", "/api/salaries/{transaction_id}/month"),
        ("PUT", "/api/salaries/{transaction_id}/month"),
        ("GET", "/api/salaries/{transaction_id}/preview"),
        ("GET", "/api/transactions"),
        ("DELETE", "/api/transactions/{transaction_id}/category"),
        ("PUT", "/api/transactions/{transaction_id}/category"),
        ("GET", "/api/transactions/{transaction_id}/history"),
        ("DELETE", "/api/transactions/{transaction_id}/not-counted"),
        ("PUT", "/api/transactions/{transaction_id}/not-counted"),
        ("GET", "/api/transfers"),
        ("POST", "/api/transfers"),
        ("DELETE", "/api/transfers/{transfer_id}"),
    ), EDITOR),
    ("GET", "/api/people"): OWNER,
    ("PUT", "/api/people/{email}"): OWNER,
}

_OWNERS_ONLY = codes.body("owners_only", "only an owner can do this")


class NoAccess(Exception):
    """Answered as 403 with `body`."""

    def __init__(self, body: dict) -> None:
        super().__init__(body["detail"])
        self.body = body


def _refuse(email: str, role: str, lowest: str) -> None:
    if role == WAITING:
        raise NoAccess(codes.body("no_access", "no access") | {"reason": WAITING, "email": email})
    if role not in (OWNER, EDITOR):
        raise NoAccess(codes.body("no_access", "no access") | {"reason": CLOSED})
    if role not in (OWNER, lowest):
        raise NoAccess(_OWNERS_ONLY)


def checker(url: str, gate: Gate) -> Callable[[Request], None]:
    def check(request: Request) -> None:
        path = request.scope["route"].path
        if not path.startswith("/api/"):
            return
        if gate.people is None:
            request.state.role = OWNER  # local mode: one person on their own computer
            return
        lowest = LOWEST.get((request.method, path))
        if lowest is None:
            raise NoAccess(_OWNERS_ONLY)
        with store.connect(url) as conn:
            stored = store.load_access(conn)
        role = role_of(request.state.who, gate.people, stored)
        _refuse(request.state.who, role, lowest)
        request.state.role = role

    return check
