"""The accounts of a token (MF-50/T4). The bank is a fake; every id and number is made up."""

import pytest

from moneyflow.adapters import monobank
from tests.bank_load_fakes import ok, status

TOKEN = "made-up-token"


def account(id: str, number: int, type: str = "black") -> dict:
    return {"id": id, "type": type, "currencyCode": number, "balance": 100, "creditLimit": 0}


def read(*answers, slept: list | None = None, asked: list | None = None):
    left = list(answers)

    def ask(path: str, token: str, timeout: float) -> monobank.Answer:
        if asked is not None:
            asked.append((path, token, timeout))
        return left.pop(0) if len(left) > 1 else left[0]

    return monobank.read_accounts(TOKEN, sleep=(slept if slept is not None else []).append, timeout=7, ask=ask)


def test_each_account_has_its_id_type_and_currency():
    asked = []
    listed = [account("a-1", 980), account("a-2", 840, "white"), account("a-3", 978, "eur"),
              account("a-4", 826), account("a-5", 985, "fop")]
    assert read(ok({"accounts": listed, "jars": [account("jar-1", 980)]}), asked=asked) == (
        monobank.BankAccount("a-1", "black", "UAH"), monobank.BankAccount("a-2", "white", "USD"),
        monobank.BankAccount("a-3", "eur", "EUR"), monobank.BankAccount("a-4", "black", "GBP"),
        monobank.BankAccount("a-5", "fop", "PLN"),
    )
    assert asked == [("/personal/client-info", TOKEN, 7)]


def test_a_currency_that_is_not_known_stays_a_number():
    assert read(ok({"accounts": [account("a-1", 392)]})) == (monobank.BankAccount("a-1", "black", "392"),)


def test_a_limited_request_is_asked_again():
    slept = []
    assert read(status(429, retry_after="3"), ok({"accounts": [account("a-1", 980)]}), slept=slept)
    assert slept == [3]


def test_a_refused_token_is_token_refused():
    with pytest.raises(monobank.TokenRefused):
        read(status(401))


@pytest.mark.parametrize("answer", [
    status(500), ok([]), ok({}), ok({"accounts": "none"}), ok({"accounts": ["a-1"]}),
], ids=["server-error", "not-an-object", "no-accounts", "accounts-not-a-list", "account-not-an-object"])
def test_an_answer_with_nothing_to_use_is_bank_down(answer):
    with pytest.raises(monobank.BankDown):
        read(answer)
