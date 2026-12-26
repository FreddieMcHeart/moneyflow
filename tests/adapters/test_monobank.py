"""Asking the bank. No test here asks a real one: the ask is a fake and urllib is blocked.

Two tests lift the block: one talks to two servers of its own on 127.0.0.1, one is refused before it connects. Accounts, tokens and rows are synthetic.
"""

import csv
import io
import json
import threading
import time
import urllib.error
import urllib.request
from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal
from email.message import Message
from http.client import HTTPException, IncompleteRead
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from moneyflow.adapters import bank_files, monobank
from moneyflow.core.bank_plan import Statement
from moneyflow.core.model import BankBalance
from tests.core._builders import account

_OPEN = urllib.request.OpenerDirector.open  # kept for the two tests that lift the block

ACC = "synthetic-account-7Q"
TOKEN = "synthetic-token-4Z"
READ_AT = datetime(2026, 3, 31, 5, 0, tzinfo=UTC)
START = datetime(2026, 3, 1, 0, 0, tzinfo=UTC)
END = datetime(2026, 3, 31, 5, 0, tzinfo=UTC)
ASKED = Statement(ACC, "A_TOKEN", START, END)
CARD = account(ACC)


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def opened(*args, **kwargs):
        raise AssertionError("a test opened a connection")

    monkeypatch.setattr(urllib.request.OpenerDirector, "open", opened)


@pytest.fixture(params=["UTC", "Europe/Kyiv"])
def zone(request, monkeypatch):
    monkeypatch.setenv("TZ", request.param)
    time.tzset()
    yield request.param
    monkeypatch.undo()
    time.tzset()


def at(day: int, hour: int = 12, minute: int = 0, second: int = 0) -> int:
    return int(datetime(2026, 3, day, hour, minute, second, tzinfo=UTC).timestamp())


def item(id: str = "r1", amount: object = -12345, **fields) -> dict:
    """One row as the bank writes it."""
    return {"id": id, "time": at(5), "amount": amount, "operationAmount": amount, "currencyCode": 980,
            "mcc": 5411, "description": "synthetic shop", **fields}


def ok(body: object) -> monobank.Answer:
    return monobank.Answer(200, body if isinstance(body, bytes) else json.dumps(body).encode(), None)


def status(code: int, body: bytes = b"", retry_after: str | None = None) -> monobank.Answer:
    return monobank.Answer(code, body, retry_after)


class Bank:
    """A fake ask: gives the answers in turn, raising the ones that are errors, and keeps what it was asked."""

    def __init__(self, *answers) -> None:
        self.answers = list(answers)
        self.asked: list[tuple[str, str, float]] = []
        self.sleeps: list[float] = []

    def __call__(self, path: str, token: str, timeout: float) -> monobank.Answer:
        self.asked.append((path, token, timeout))
        assert self.answers, "asked more often than expected"
        answer = self.answers.pop(0)
        if isinstance(answer, BaseException):
            raise answer
        return answer


def statement_of(bank: Bank, card=CARD, asked: Statement = ASKED):
    return monobank.read_statement(asked, card, TOKEN, sleep=bank.sleeps.append, ask=bank)


def balances_of(bank: Bank, *accounts):
    return monobank.read_balances(accounts or (CARD,), TOKEN, READ_AT, sleep=bank.sleeps.append, ask=bank)


# 9. equal rows both ways

ITEMS = [
    item("income", 250000, time=at(2)),
    item("expense", -12345, time=at(3)),
    item("zero", 0, time=at(4)),
    item("last-second", -500, time=at(5, 23, 59, 59)),
    {key: value for key, value in item("no-mcc", -7, time=at(6)).items() if key != "mcc"},
    item("mcc-0", -100, time=at(7), mcc=0),
    item("null-description", -100, time=at(8), description=None),
    item("comment", -100, time=at(9), comment='one, "two"\nthree'),
    item("abroad", -41500, time=at(10), currencyCode=978, operationAmount=-1000),
]


def through_the_csv(directory, items: list[dict]):
    """The file monobank_import.py writes for these rows, read by read_raw."""
    with (directory / f"{ACC}_2026-03-02_2026-03-10.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["date", "time", "amount", "currency", "direction", "mcc",
                         "description", "comment", "category", "id"])
        for row in sorted(items, key=lambda x: x["time"]):
            amount = Decimal(row["amount"]) / Decimal(100)
            direction = "income" if amount > 0 else "expense"
            moment = datetime.fromtimestamp(row["time"], tz=timezone.utc)
            writer.writerow([moment.date().isoformat(), moment.isoformat(), f"{abs(amount):.2f}",
                             "UAH", direction, row.get("mcc", ""),
                             row.get("description", ""), row.get("comment", ""), "", row["id"]])
    return bank_files.read_raw(directory, (CARD,))


def test_the_rows_are_those_the_csv_way_gives(zone, tmp_path):
    bank = Bank(ok(ITEMS))
    found = statement_of(bank)
    expected = through_the_csv(tmp_path, ITEMS)
    assert len(found) == len(expected) == 9
    assert {row.id: row for row in found} == {row.id: row for row in expected}
    assert {row.id: str(row.amount) for row in found} == {row.id: str(row.amount) for row in expected}
    by_id = {row.id: row for row in found}
    assert (by_id["zero"].direction, str(by_id["zero"].amount)) == ("expense", "0.00")
    assert (by_id["last-second"].date, by_id["last-second"].time) == (date(2026, 3, 5), datetime(2026, 3, 5, 23, 59, 59))
    assert (by_id["no-mcc"].mcc, by_id["mcc-0"].mcc, by_id["null-description"].description) == (None, 0, "")
    assert (by_id["abroad"].currency, str(by_id["abroad"].amount)) == ("UAH", "415.00")


def test_a_null_mcc_and_comment_are_none_and_empty():
    (found,) = statement_of(Bank(ok([item(mcc=None, comment=None)])))
    assert (found.mcc, found.comment) == (None, "")


def test_a_row_takes_the_account_s_id_and_currency():
    (found,) = statement_of(Bank(ok([item(currencyCode=980)])), account(ACC, currency="USD"))
    assert (found.account_id, found.currency, found.source) == (ACC, "USD", "bank")


def test_no_rows_is_an_empty_statement():
    assert statement_of(Bank(ok([]))) == ()


# 10. equal balances both ways

HELD = [
    ("limit", "UAH", 980, 1500000, 1000000),
    ("plain", "UAH", 980, 12345, 0),
    ("below", "UAH", 980, 900000, 1000000),
    ("dollars", "USD", 840, 50005, 0),
]


def test_the_balances_are_those_the_balances_file_gives(tmp_path):
    accounts = tuple(account(name, currency=currency) for name, currency, *_ in HELD)
    listed = [{"id": name, "currencyCode": code, "balance": balance, "creditLimit": limit}
              for name, _, code, balance, limit in HELD]
    stored = {name: {"own": f"{Decimal(balance - limit) / 100:.2f}", "currency": currency,
                     "read_at": READ_AT.isoformat(), "raw_balance": balance, "raw_credit_limit": limit}
              for name, currency, _, balance, limit in HELD}
    path = tmp_path / "balances.json"
    path.write_text(json.dumps({"schema": 1, "accounts": stored, "rates": {}}, indent=2) + "\n", encoding="utf-8")
    bank = Bank(ok({"clientId": "c", "name": "n", "accounts": listed}))

    found, missing = balances_of(bank, *accounts)
    expected, _ = bank_files.read_balances(path)

    assert missing == ()
    assert {b.account_id: b for b in found} == {b.account_id: b for b in expected}
    assert len(found) == 4
    assert {b.account_id: str(b.amount) for b in found} == {
        "limit": "5000.00", "plain": "123.45", "below": "-1000.00", "dollars": "500.05"}
    assert [path for path, _, _ in bank.asked] == ["/personal/client-info"]


# 11. the request


def test_the_path_has_the_account_and_whole_seconds_in_any_zone(zone):
    bank = Bank(ok([]))
    asked = Statement(ACC, "A_TOKEN", START + timedelta(microseconds=250000), END + timedelta(microseconds=250000))
    statement_of(bank, asked=asked)
    assert bank.asked == [(f"/personal/statement/{ACC}/1772323200/1774933200", TOKEN, 30)]


def test_the_timeout_is_passed_on():
    bank = Bank(ok([]), ok({"accounts": []}))
    monobank.read_statement(ASKED, CARD, TOKEN, sleep=bank.sleeps.append, timeout=7, ask=bank)
    monobank.read_balances((CARD,), TOKEN, READ_AT, sleep=bank.sleeps.append, timeout=9, ask=bank)
    assert [timeout for _, _, timeout in bank.asked] == [7, 9]


class Response(io.BytesIO):
    status = code = 200

    def __init__(self, body: bytes) -> None:
        super().__init__(body)
        self.headers = Message()

    def getcode(self) -> int:
        return self.status


def opener(monkeypatch, outcome):
    """urllib's open that keeps each request and gives `outcome`, raising it when it is an error."""
    sent = []

    def opened(self, request, data=None, timeout=None):
        sent.append((request, timeout))
        if isinstance(outcome, BaseException):
            raise outcome
        return Response(outcome)

    monkeypatch.setattr(urllib.request.OpenerDirector, "open", opened)
    return sent


def test_the_token_goes_in_the_header_and_not_in_the_address(monkeypatch):
    sent = opener(monkeypatch, b"[]")
    assert monobank.ask_bank("/personal/client-info", TOKEN, 11) == monobank.Answer(200, b"[]", None)
    ((request, timeout),) = sent
    assert request.full_url == "https://api.monobank.ua/personal/client-info"
    assert request.get_header("X-token") == TOKEN
    assert timeout == 11


@pytest.mark.parametrize("code, retry_after", [(429, "7"), (401, None), (503, None)])
def test_an_error_status_is_an_answer(monkeypatch, code, retry_after):
    headers = Message()
    if retry_after is not None:
        headers["Retry-After"] = retry_after
    opener(monkeypatch, urllib.error.HTTPError(monobank.BANK, code, "no", headers, io.BytesIO(b"why")))
    assert monobank.ask_bank("/personal/client-info", TOKEN, 30) == monobank.Answer(code, b"why", retry_after)


@pytest.mark.parametrize("error, raised", [
    (urllib.error.URLError("no route"), OSError), (TimeoutError(), OSError), (IncompleteRead(b""), HTTPException),
], ids=["url", "timeout", "cut-off"])
def test_no_answer_stays_an_error(monkeypatch, error, raised):
    opener(monkeypatch, error)
    with pytest.raises(raised):
        monobank.ask_bank("/personal/client-info", TOKEN, 30)


def test_a_token_that_can_t_be_sent_does_not_get_into_the_error(monkeypatch):
    monkeypatch.setattr(urllib.request.OpenerDirector, "open", _OPEN)
    monkeypatch.setattr(monobank, "BANK", "http://127.0.0.1:9")  # refused before it connects
    with pytest.raises(monobank.BankDown) as raised:
        monobank.read_statement(ASKED, CARD, "secret\nTOKEN", sleep=lambda _: None)
    assert "secret" not in repr(raised.value)
    assert (raised.value.__cause__, raised.value.__context__) == (None, None)


# 12. 429


@pytest.mark.parametrize("retry_after, wait", [
    ("7", 7), ("0", 0), (None, 60), ("soon", 60), ("1.5", 60), ("-5", 60), ("120", 120), ("121", 120), ("500", 120),
], ids=["seconds", "zero", "missing", "a-word", "not-whole", "negative", "at-the-limit", "over-the-limit", "500"])
def test_429_waits_and_asks_once_more(retry_after, wait):
    bank = Bank(status(429, retry_after=retry_after), ok([item()]))
    assert [row.id for row in statement_of(bank)] == ["r1"]
    assert bank.sleeps == [wait]
    assert len(bank.asked) == 2
    assert bank.asked[0] == bank.asked[1]


def test_429_twice_is_bank_down():
    bank = Bank(status(429, retry_after="7"), status(429, retry_after="7"))
    with pytest.raises(monobank.BankDown):
        statement_of(bank)
    assert (bank.sleeps, len(bank.asked)) == ([7], 2)


# 13. no answer and 5xx

NO_ANSWER = [OSError("down"), TimeoutError(), urllib.error.URLError("no route"), HTTPException("cut off"),
             IncompleteRead(b""), status(500), status(503), status(599)]
NO_ANSWER_IDS = ["os", "timeout", "url", "http", "incomplete", "500", "503", "599"]


@pytest.mark.parametrize("failure", NO_ANSWER, ids=NO_ANSWER_IDS)
def test_no_answer_three_times_is_bank_down(failure):
    bank = Bank(failure, failure, failure)
    with pytest.raises(monobank.BankDown):
        statement_of(bank)
    assert (bank.sleeps, len(bank.asked)) == ([65, 65], 3)


@pytest.mark.parametrize("failure", NO_ANSWER, ids=NO_ANSWER_IDS)
def test_an_answer_on_the_third_try_gives_the_rows(failure):
    bank = Bank(failure, failure, ok([item()]))
    assert [row.id for row in statement_of(bank)] == ["r1"]
    assert (bank.sleeps, len(bank.asked)) == ([65, 65], 3)


@pytest.mark.parametrize("answers, sleeps", [
    ((429, 503, 503, 200), [60, 65, 65]),
    ((503, 429, 503, 200), [65, 60, 65]),
    ((503, 503, 429, 200), [65, 65, 60]),
], ids=["429-first", "429-between", "429-last"])
def test_429_and_5xx_each_have_their_own_tries(answers, sleeps):
    bank = Bank(*[ok([item()]) if code == 200 else status(code) for code in answers])
    assert [row.id for row in statement_of(bank)] == ["r1"]
    assert bank.sleeps == sleeps


@pytest.mark.parametrize("answers", [(429, 503, 503, 503), (503, 503, 429, 429), (503, 429, 503, 503)],
                         ids=["5xx-runs-out", "429-runs-out", "5xx-runs-out-after-429"])
def test_one_request_is_4_tries_at_most(answers):
    bank = Bank(*[status(code) for code in answers])
    with pytest.raises(monobank.BankDown):
        statement_of(bank)
    assert len(bank.asked) == 4
    assert len(bank.sleeps) == 3


def test_the_balances_are_asked_again_the_same_way():
    bank = Bank(status(429, retry_after="7"), OSError("down"), status(502), ok({"accounts": []}))
    assert balances_of(bank) == ((), (ACC,))
    assert bank.sleeps == [7, 65, 65]


# 14. refused and down

HTML = b"<html>blocked</html>"
OBJECT = b'{"errorDescription": "synthetic"}'
REFUSALS = [(401, OBJECT), (401, HTML), (401, b""), (401, b"[]"), (403, OBJECT), (403, b"{}")]
DOWN = [(400, OBJECT), (404, OBJECT), (422, OBJECT), (403, HTML), (403, b""), (403, b"[]"), (403, b'["a"]'),
        (403, b'"text"'), (403, b"{"), (403, b"\xff\xfe"), (499, OBJECT), (201, b"[]"), (204, b""),
        (301, b""), (302, b""), (600, b"")]


@pytest.mark.parametrize("read", [statement_of, balances_of], ids=["statement", "balances"])
@pytest.mark.parametrize("code, body", REFUSALS, ids=repr)
def test_a_refused_token_stops_at_once(read, code, body):
    bank = Bank(status(code, body))
    with pytest.raises(monobank.TokenRefused) as refused:
        read(bank)
    assert (str(refused.value), refused.value.code) == ("the bank refused the token", "token_refused")
    assert (bank.sleeps, len(bank.asked)) == ([], 1)


@pytest.mark.parametrize("read", [statement_of, balances_of], ids=["statement", "balances"])
@pytest.mark.parametrize("code, body", DOWN, ids=repr)
def test_another_answer_is_bank_down_at_once(read, code, body):
    bank = Bank(status(code, body))
    with pytest.raises(monobank.BankDown) as down:
        read(bank)
    assert (str(down.value), down.value.code) == ("the bank didn't answer", "bank_down")
    assert (bank.sleeps, len(bank.asked)) == ([], 1)


# 15. a redirect


def serve(handle):
    """A server on 127.0.0.1 that answers each GET with `handle`."""
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            handle(self)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}"


@pytest.mark.parametrize("code", [301, 302, 303, 307, 308])
def test_a_redirect_is_not_followed_so_the_token_does_not_travel(monkeypatch, code):
    monkeypatch.setattr(urllib.request.OpenerDirector, "open", _OPEN)
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    first_got, second_got = [], []

    def other(request):
        second_got.append(request.headers.get("X-Token"))
        request.send_response(200)
        request.send_header("Content-Length", "2")
        request.end_headers()
        request.wfile.write(b"[]")

    second, second_url = serve(other)

    def redirect(request):
        first_got.append((request.path, request.headers.get("X-Token")))
        request.send_response(code)
        request.send_header("Location", f"{second_url}/elsewhere")
        request.send_header("Content-Length", "0")
        request.end_headers()

    first, first_url = serve(redirect)
    monkeypatch.setattr(monobank, "BANK", first_url)
    try:
        found = monobank.ask_bank("/personal/client-info", TOKEN, 5)
    finally:
        for server in (first, second):
            server.shutdown()
            server.server_close()
    assert found.status == code
    assert first_got == [("/personal/client-info", TOKEN)]
    assert second_got == []


# 16. no data in an error

AMOUNT = 987654321
MARKER = "synthetic-marker-in-the-body"
SECRET_BODY = json.dumps({"errorDescription": MARKER, "token": TOKEN, "account": ACC, "amount": AMOUNT}).encode()
ADDRESS = f"https://api.monobank.ua/personal/statement/{ACC}/1/2 {TOKEN} {AMOUNT} {MARKER}"


def chain(error: BaseException):
    """The error with every cause and context behind it, a suppressed context too."""
    seen, waiting = [], [error]
    while waiting:
        current = waiting.pop()
        if current is not None and current not in seen:
            seen.append(current)
            waiting += [current.__cause__, current.__context__]
    return seen


def assert_says_nothing(error: BaseException):
    for part in chain(error):
        said = f"{part} {part!r} {part.args!r} {getattr(part, '__dict__', {})!r}"
        for secret in (TOKEN, ACC, str(AMOUNT), str(AMOUNT)[:7], MARKER):
            assert secret not in said, type(part).__name__


LEAKS = {
    "refused": [status(401, SECRET_BODY)],
    "another-4xx": [status(400, SECRET_BODY)],
    "429": [status(429, SECRET_BODY), status(429, SECRET_BODY)],
    "5xx": [status(503, SECRET_BODY)] * 3,
    "no-answer": [urllib.error.URLError(ADDRESS)] * 3,
    "cut-off": [IncompleteRead(SECRET_BODY)] * 3,
    "broken-body": [ok(SECRET_BODY[:-1])],
    "not-the-shape": [ok(SECRET_BODY)],
    "bad-row": [ok([item(ACC, AMOUNT + 0.5, description=MARKER, comment=TOKEN)])],
    "bad-id": [ok([{"amount": AMOUNT, "description": MARKER, "comment": f"{TOKEN} {ACC}"}])],
}


@pytest.mark.parametrize("read", [statement_of, balances_of], ids=["statement", "balances"])
@pytest.mark.parametrize("name", LEAKS)
def test_an_error_carries_no_data(read, name):
    with pytest.raises(monobank.BankError) as raised:
        read(Bank(*LEAKS[name]))
    assert_says_nothing(raised.value)


# 17. a bad statement

WITHOUT = {key: {name: value for name, value in item("bad").items() if name != key}
           for key in ("id", "time", "amount")}
BAD_BODIES = {
    "broken": b"[", "not-json": b"<html></html>", "empty": b"", "not-utf8": b"\xff\xfe",
    "object": {"accounts": []}, "null": None, "number": 1, "row-not-an-object": [1], "row-null": [None],
    "no-id": [item(), WITHOUT["id"]], "null-id": [item(), item(None)],
    "empty-id": [item(), item("")], "number-id": [item(), item(5)], "too-deep": b"[" * 100_000,
    "time-out-of-range": [item(time=10**20)], "no-time": [item(), WITHOUT["time"]], "time-text": [item(time="1772323200")],
    "time-part": [item(time=1772323200.5)], "time-true": [item(time=True)],
    "no-amount": [item(), WITHOUT["amount"]], "amount-part": [item("bad", 10.5)], "amount-true": [item("bad", True)],
    "amount-text": [item("bad", "10")], "amount-null": [item("bad", None)],
    "mcc-text": [item(), item("bad", mcc="5411")], "mcc-part": [item("bad", mcc=5411.0)], "mcc-true": [item("bad", mcc=True)],
    "description-number": [item("bad", description=5)], "comment-list": [item("bad", comment=["a"])],
}


@pytest.mark.parametrize("name", BAD_BODIES)
def test_a_bad_statement_is_bank_down_after_one_request(name):
    bank = Bank(ok(BAD_BODIES[name]))
    with pytest.raises(monobank.BankDown):
        statement_of(bank)
    assert (bank.sleeps, len(bank.asked)) == ([], 1)


# 18. balances that are not read


def listed(id: str = "a", code: object = 980, balance: object = 10000, limit: object = 0) -> dict:
    return {"id": id, "currencyCode": code, "balance": balance, "creditLimit": limit}


def without(key: str) -> dict:
    return {name: value for name, value in listed("bad").items() if name != key}


GOOD = BankBalance("good", Decimal("100.00"), "UAH", READ_AT, None)

NOT_READ = {
    "not-in-the-answer": None,
    "another-currency": listed("bad", 840),
    "no-currency": without("currencyCode"),
    "balance-part": listed("bad", balance=10.5),
    "balance-whole-float": listed("bad", balance=10.0),
    "balance-true": listed("bad", balance=True),
    "balance-text": listed("bad", balance="100"),
    "balance-null": listed("bad", balance=None),
    "no-balance": without("balance"),
    "limit-part": listed("bad", limit=0.5),
    "limit-true": listed("bad", limit=True),
    "limit-null": listed("bad", limit=None),
    "no-limit": without("creditLimit"),
    "limit-below-0": listed("bad", limit=-1),
}


@pytest.mark.parametrize("name", NOT_READ)
def test_an_account_that_is_not_read_is_alone_in_the_second_list(name):
    rows = [listed("good")] + ([NOT_READ[name]] if NOT_READ[name] else [])
    found = balances_of(Bank(ok({"accounts": rows})), account("bad"), account("good"))
    assert found == ((GOOD,), ("bad",))


def test_a_currency_the_bank_has_no_number_for_is_not_read():
    bank = Bank(ok({"accounts": [listed("bad", 756), listed("good")]}))
    assert balances_of(bank, account("bad", currency="CHF"), account("good")) == ((GOOD,), ("bad",))


@pytest.mark.parametrize("currency, code", [("UAH", 980), ("USD", 840), ("EUR", 978), ("GBP", 826), ("PLN", 985)])
def test_each_currency_has_its_number(currency, code):
    bank = Bank(ok({"accounts": [listed(code=code)]}))
    found = balances_of(bank, account("a", currency=currency))
    assert found == ((BankBalance("a", Decimal("100.00"), currency, READ_AT, None),), ())


def test_a_limit_of_0_is_none_and_a_limit_above_is_stored():
    bank = Bank(ok({"accounts": [listed("a", limit=0), listed("b", limit=1)]}))
    found, missing = balances_of(bank, account("a"), account("b"))
    assert missing == ()
    assert {b.account_id: b.credit_limit for b in found} == {"a": None, "b": Decimal("0.01")}


def test_an_account_of_the_answer_that_is_not_asked_for_is_ignored():
    bank = Bank(ok({"accounts": [listed("good"), listed("stranger")]}))
    assert balances_of(bank, account("good")) == ((GOOD,), ())


@pytest.mark.parametrize("body", [
    {}, [], None, {"accounts": None}, {"accounts": {}}, {"accounts": [1]}, b"{", b"",
], ids=repr)
def test_an_answer_without_accounts_is_bank_down(body):
    bank = Bank(ok(body))
    with pytest.raises(monobank.BankDown):
        balances_of(bank)
    assert (bank.sleeps, len(bank.asked)) == ([], 1)
