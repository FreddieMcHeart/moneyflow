"""What the tests of a bank load share: a made-up bank on `ask`, a clock that only moves by sleep, and a store.

Every account, token, row and amount is made up. Anna (owner "o") has two cards and a FOP account that is asked
on demand, Bob (owner "p") has one card. A row of Anna's that names "partner" is a transfer to Bob.
"""

import dataclasses
import json
from datetime import UTC, datetime, timedelta

from moneyflow.adapters import monobank
from moneyflow.services import bank_load as service
from moneyflow.services.bank_import import Options
from moneyflow.services.rebuild import rebuild
from moneyflow.storage import store
from tests.copy_helpers import whole_store
from tests.core._builders import account, owner, tx
from tests.services.test_bank_import import Pages
from tests.services.test_change import TODAY

START = datetime(2026, 2, 20, 10, 0, tzinfo=UTC)
CARD, SECOND, BOB, FOP = "acc-anna-card", "acc-anna-second", "acc-bob-card", "acc-anna-fop"
TOKENS = {"TOKEN_ANNA": "made-up-token-anna", "TOKEN_BOB": "made-up-token-bob"}
ANNA_TOKEN, BOB_TOKEN = TOKENS.values()
FOP_DESCRIPTION = "З гривневого рахунку ФОП"


def _pulled(id: str, token_env: str, pull: str = "always", **over):
    return dataclasses.replace(account(id, **over), name=f"Made-up {id}", pull=pull, token_env=token_env)


def seed(conn) -> None:
    """Three accounts asked every run on two tokens, one on demand, and two old rows of Bob's."""
    store.replace_imported(
        conn,
        owners=(owner(counterparty_strings=("orig",)), owner("p", budget=False, counterparty_strings=("partner",))),
        accounts=(
            _pulled(CARD, "TOKEN_ANNA"), _pulled(SECOND, "TOKEN_ANNA"),
            dataclasses.replace(_pulled(BOB, "TOKEN_BOB"), owner="p"),
            _pulled(FOP, "TOKEN_ANNA", "on-demand", role="income"),
        ),
        transactions=(
            tx("bob-old-1", account_id=BOB, amount="1.00", day=5, description="cafe there"),
            tx("bob-old-2", account_id=BOB, amount="2.00", day=19, month=2, description="cafe there"),
        ),
        rules=(), rulings=(), categories=("Income", "food", "misc"), fx_rates=(), category_colours={})
    rebuild(conn, today=TODAY)


def item(id: str, when: datetime, cents: int = -1500, description: str = "made-up shop") -> dict:
    """A row as the bank gives it; below 0 is an expense."""
    return {"id": id, "time": int(when.timestamp()), "amount": cents, "description": description}


class FakeClock:
    """Time that moves only when somebody sleeps; `before_sleep` looks at each wait."""

    def __init__(self, start: datetime = START) -> None:
        self.at, self.slept, self.before_sleep = start, [], None

    def now(self) -> datetime:
        return self.at

    def sleep(self, seconds: float) -> None:
        if self.before_sleep:
            self.before_sleep(seconds)
        self.slept.append(seconds)
        self.at += timedelta(seconds=seconds)

    def later(self, **span) -> None:
        self.at += timedelta(**span)

    def clock(self) -> service.Clock:
        return service.Clock(self.now, self.sleep)


@dataclasses.dataclass(frozen=True)
class Request:
    path: str
    token: str
    at: datetime
    timeout: float

    @property
    def kind(self) -> str:
        return "balances" if self.path == "/personal/client-info" else "statement"

    @property
    def account(self) -> str:
        return self.path.split("/")[3]

    @property
    def start(self) -> datetime:
        return datetime.fromtimestamp(int(self.path.split("/")[4]), UTC)

    @property
    def end(self) -> datetime:
        return datetime.fromtimestamp(int(self.path.split("/")[5]), UTC)


class FakeBank:
    """`ask` of the adapter. `hook(request)` may return an Answer or raise; None lets the bank answer."""

    def __init__(self, clock: FakeClock) -> None:
        self.clock, self.hook = clock, None
        self.accounts = {ANNA_TOKEN: [CARD, SECOND, FOP], BOB_TOKEN: [BOB]}
        self.rows: dict[str, list[dict]] = {}
        self.requests: list[Request] = []

    def add(self, account_id: str, *rows: dict) -> None:
        self.rows.setdefault(account_id, []).extend(rows)

    def __call__(self, path: str, token: str, timeout: float) -> monobank.Answer:
        request = Request(path, token, self.clock.now(), timeout)
        self.requests.append(request)
        if self.hook and (answer := self.hook(request)) is not None:
            return answer
        if token not in self.accounts:
            return status(401, b'{"errorDescription": "made-up"}')
        if request.kind == "balances":
            listed = [{"id": i, "currencyCode": 980, "balance": 123400, "creditLimit": 0} for i in self.accounts[token]]
            return ok({"accounts": listed})
        if request.account not in self.accounts[token]:
            return status(400)
        first, last = request.start.timestamp(), request.end.timestamp()
        found = [r for r in self.rows.get(request.account, []) if first <= r["time"] <= last]
        return ok(sorted(found, key=lambda r: r["time"], reverse=True)[:500])

    def statements(self, account_id: str | None = None) -> list[Request]:
        return [r for r in self.requests if r.kind == "statement" and account_id in (None, r.account)]


def ok(body: object) -> monobank.Answer:
    return monobank.Answer(200, json.dumps(body).encode(), None)


def status(code: int, body: bytes = b"", retry_after: str | None = None) -> monobank.Answer:
    return monobank.Answer(code, body, retry_after)


def run_load(
    conn, bank: FakeBank, *, tokens=TOKENS, asked=None, held_only=False, options=None, fetch=None, said=None,
) -> None:
    """One run of the service on the fake bank and its clock."""
    lines = [] if said is None else said
    service.load(
        conn, tokens, service.Wanted(asked or {}, held_only, options or Options(), 30), clock=bank.clock.clock(),
        fetch=fetch or Pages(), ask=bank, say=lambda **fields: lines.append(fields))


def beside_the_load(conn) -> dict[str, list[str]]:
    """The whole store without the document `bank_load`."""
    found = whole_store(conn)
    state = [d for d in found.pop("build_state", []) if '"_id": "bank_load"' not in d]
    return {**found, "build_state": state}


def stored(conn, transaction_id: str) -> dict | None:
    return conn.db.transactions.find_one({"_id": transaction_id})


def status_of(conn, transaction_id: str) -> str | None:
    return (conn.db.ledger_entries.find_one({"transaction_id": transaction_id}) or {}).get("status")
