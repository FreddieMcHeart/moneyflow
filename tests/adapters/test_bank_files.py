"""The readers of the bank pull's files, and the balances side file as bank-import saves it. Synthetic data only."""

import json
from datetime import datetime
from decimal import Decimal

import pytest

from moneyflow.adapters.bank_files import read_balances, read_raw
from moneyflow.services.bank_import import import_balances
from moneyflow.storage import store
from tests.core._builders import account, owner

_HEADER = "date,time,amount,currency,direction,mcc,description,comment,category,id"
_HEADER_UAH = "date,time,amount_uah,direction,mcc,description,comment,category,id"

_ACCOUNTS = (account("acc1"),)


def _row(tid: str, amount: str = "10.50", direction: str = "expense", day: int = 5, currency: str = "UAH") -> str:
    return f"2026-01-{day:02d},2026-01-{day:02d}T12:00:00+02:00,{amount},{currency},{direction},5411,shop,note,,{tid}"


def _csv(*rows: str, header: str = _HEADER) -> str:
    return "\n".join([header, *rows]) + "\n"


def _raw(tmp_path, **files):
    directory = tmp_path / "files"
    directory.mkdir(parents=True)
    for name, body in files.items():
        (directory / f"{name}.csv").write_text(body)
    return directory


def test_account_from_filename_and_currency_from_registry(tmp_path):
    raw = _raw(tmp_path, **{"my_acc_2026-01-01_2026-01-31": _csv(_row("t1", currency="USD"))})
    (t,) = read_raw(raw, (account("my_acc", currency="USD"),))
    assert (t.account_id, t.currency) == ("my_acc", "USD")
    assert (t.amount, t.direction, t.mcc) == (Decimal("10.50"), "expense", 5411)
    assert t.date.isoformat() == "2026-01-05"
    assert t.time.isoformat() == "2026-01-05T10:00:00"  # naive UTC


def test_dedupe_last_file_wins_and_differing_copies_reported(tmp_path, capsys):
    raw = _raw(tmp_path, **{
        "acc1_2026-01-01_2026-01-10": _csv(_row("t1", "1.00"), _row("t2", "2.00")),
        "acc1_2026-01-05_2026-01-31": _csv(_row("t1", "9.00"), _row("t2", "2.00")),
    })
    txs = read_raw(raw, _ACCOUNTS)
    assert {t.id: t.amount for t in txs} == {"t1": Decimal("9.00"), "t2": Decimal("2.00")}
    out = capsys.readouterr().out
    assert "differing duplicates: 1" in out
    assert "t1" in out


def test_subdirectory_csvs_ignored(tmp_path):
    raw = _raw(tmp_path, **{"acc1_2026-01-01_2026-01-31": _csv(_row("t1"))})
    (raw / "categorized").mkdir()
    (raw / "categorized" / "ghost_2026-01-01_2026-01-31.csv").write_text(_csv(_row("t9")))
    (raw / "README.md").write_text("notes")
    assert [t.id for t in read_raw(raw, _ACCOUNTS)] == ["t1"]


def test_unknown_account_file_raises(tmp_path):
    raw = _raw(tmp_path, **{"nobody_2026-01-01_2026-01-31": _csv(_row("t1"))})
    with pytest.raises(ValueError, match="nobody"):
        read_raw(raw, _ACCOUNTS)


def test_amount_uah_header_is_read(tmp_path):
    uah = _csv("2026-01-05,2026-01-05T12:00:00+02:00,123.40,expense,5411,shop,note,,t1", header=_HEADER_UAH)
    got = read_raw(_raw(tmp_path / "a", **{"acc1_2026-01-01_2026-01-31": _csv(_row("t1", "123.40"))}), _ACCOUNTS)
    got_uah = read_raw(_raw(tmp_path / "b", **{"acc1_2026-01-01_2026-01-31": uah}), _ACCOUNTS)
    assert got_uah == got
    assert got_uah[0].amount == Decimal("123.40")


def test_unknown_direction_raises_with_id(tmp_path):
    raw = _raw(tmp_path, **{"acc1_2026-01-01_2026-01-31": _csv(_row("bad-id-7", direction="reimbursement"))})
    with pytest.raises(ValueError, match="bad-id-7"):
        read_raw(raw, _ACCOUNTS)


def test_negative_amount_raises_with_id(tmp_path):
    raw = _raw(tmp_path, **{"acc1_2026-01-01_2026-01-31": _csv(_row("neg-1", amount="-5.00"))})
    with pytest.raises(ValueError, match="neg-1"):
        read_raw(raw, _ACCOUNTS)


def test_row_currency_differing_from_account_raises_with_id(tmp_path):
    """A USD row in a UAH account must never be summed as UAH."""
    raw = _raw(tmp_path, **{"acc1_2026-01-01_2026-01-31": _csv(_row("usd-1", currency="USD"))})
    with pytest.raises(ValueError, match="usd-1"):
        read_raw(raw, _ACCOUNTS)


def _times(tmp_path, time: str):
    row = f"2026-01-05,{time},10.50,UAH,expense,5411,shop,note,,t1"
    return read_raw(_raw(tmp_path, **{"acc1_2026-01-01_2026-01-31": _csv(row)}), _ACCOUNTS)


def test_naive_time_read_as_utc(tmp_path):
    (naive,) = _times(tmp_path / "n", "2026-01-05T12:00:00")
    (aware,) = _times(tmp_path / "a", "2026-01-05T14:00:00+02:00")
    assert naive.time == aware.time == datetime(2026, 1, 5, 12, 0, 0)


def test_unparsable_time_refuses(tmp_path):
    with pytest.raises(ValueError):
        _times(tmp_path, "not a time")


# ---------------------------------------------------------------- balances.json

_READ_AT = "2026-12-19T18:05:00+00:00"
_AMOUNTS = ("73190", "985")  # must never reach the output


def _entry(own="73190.25", currency="UAH", read_at=_READ_AT):
    return {"own": own, "currency": currency, "read_at": read_at, "raw_balance": 7319025, "raw_credit_limit": 0}


def _balances_file(directory, accounts=None, rates=None, schema=1) -> None:
    (directory / "balances.json").write_text(json.dumps({
        "schema": schema, "accounts": {"acc1": _entry()} if accounts is None else accounts,
        "rates": {"USD": {"rate": "45.0000", "date": "2026-12-19"}} if rates is None else rates}))


@pytest.fixture
def conn(store_conn):
    store.replace_imported(
        store_conn, owners=(owner(),), accounts=(account("acc1"), account("cash-test")), transactions=(), rules=(),
        rulings=(), categories=("food",), fx_rates=(), category_colours={})
    return store_conn


def _stored_amounts(conn):
    balances, rates = store.load_balances(conn)
    return {k: v.amount for k, v in balances.items()}, {k: v.rate for k, v in rates.items()}


def _run_output(directory, conn, capsys):
    capsys.readouterr()
    import_balances(directory / "balances.json", conn)
    captured = capsys.readouterr()
    text = captured.out + captured.err
    assert not [a for a in _AMOUNTS if a in text]
    return text.splitlines()


def test_balances_are_saved_with_the_rate_and_the_read_time(conn, tmp_path, capsys):
    _balances_file(tmp_path)
    _run_output(tmp_path, conn, capsys)
    assert _stored_amounts(conn) == ({"acc1": Decimal("73190.25")}, {"USD": Decimal("45.0000")})
    read_at = store.load_balances(conn)[0]["acc1"].read_at
    assert read_at.replace(tzinfo=None) == datetime(2026, 12, 19, 18, 5)


def test_no_balances_file_is_said_and_the_stored_rows_stay(conn, tmp_path, capsys):
    _balances_file(tmp_path)
    import_balances(tmp_path / "balances.json", conn)
    (tmp_path / "balances.json").unlink()
    assert "balances: no file" in _run_output(tmp_path, conn, capsys)
    assert _stored_amounts(conn) == ({"acc1": Decimal("73190.25")}, {"USD": Decimal("45.0000")})


def _text(body):
    return lambda directory: (directory / "balances.json").write_text(body)


def _file(**kw):
    return lambda directory: _balances_file(directory, **kw)


def _without(field):
    return _file(accounts={"cash-test": _entry(), "acc1": {k: v for k, v in _entry().items() if k != field}})


_BROKEN = {
    "not_json": _text('{"schema": 1, "accounts": {"acc1": {"own": "73190.25"'),
    "schema_2": _file(schema=2),
    "no_own": _without("own"),
    "no_currency": _without("currency"),
    "no_read_at": _without("read_at"),
    "bad_amount": _file(accounts={"cash-test": _entry(), "acc1": _entry(own="73190.2.5")}),
    "bad_rate": _file(rates={"USD": {"rate": "45,0", "date": "2026-12-19"}}),
    "no_rate_date": _file(rates={"USD": {"rate": "45.0000"}}),
    "huge_amount": _file(accounts={"cash-test": _entry(), "acc1": _entry(own="1e1000000")}),
    "nan_amount": _file(accounts={"cash-test": _entry(), "acc1": _entry(own="NaN")}),
    "amount_with_three_decimals": _file(accounts={"cash-test": _entry(), "acc1": _entry(own="73190.255")}),
    "zero_rate": _file(rates={"USD": {"rate": "0", "date": "2026-12-19"}}),
    "rate_longer_than_a_stored_number": _file(rates={"USD": {"rate": "45." + "0" * 35 + "1", "date": "2026-12-19"}}),
    "rate_with_five_decimals": _file(rates={"USD": {"rate": "0.00001", "date": "2026-12-19"}}),
    "read_at_without_an_offset": _file(accounts={"cash-test": _entry(), "acc1": _entry(read_at="2026-12-19T18:05:00")}),
    "a_directory": lambda directory: (directory / "balances.json").mkdir(),
}


@pytest.mark.parametrize("breaking", _BROKEN.values(), ids=_BROKEN.keys())
def test_a_broken_balances_file_is_refused_and_nothing_is_saved(conn, tmp_path, capsys, breaking):
    breaking(tmp_path)
    lines = _run_output(tmp_path, conn, capsys)
    assert [line for line in lines if line.startswith("balances: REFUSED ")]
    assert _stored_amounts(conn) == ({}, {})


@pytest.mark.parametrize(("breaking", "reason"), [
    (_file(accounts=[]), "accounts and rates must be objects"),
    (_file(accounts={"acc1": []}), "acc1: not an object"),
    (_file(accounts={"acc1": _entry(own=73190.25)}), "acc1: own is not a string"),
    (_file(rates={"USD": {"rate": "45.0000", "date": "19.12.2026"}}), "USD: date is not a date"),
], ids=["accounts_a_list", "entry_a_list", "own_a_number", "rate_date_not_iso"])
def test_a_broken_balances_file_says_what_is_wrong(tmp_path, breaking, reason):
    breaking(tmp_path)
    with pytest.raises(ValueError) as refusal:
        read_balances(tmp_path / "balances.json")
    assert str(refusal.value) == reason


def test_a_skipped_balance_is_named_and_the_others_are_saved(conn, tmp_path, capsys):
    _balances_file(tmp_path, accounts={"acc1": _entry(), "acc-ghost": _entry(own="985.00")})
    assert "balances: skipped acc-ghost" in _run_output(tmp_path, conn, capsys)
    assert _stored_amounts(conn)[0] == {"acc1": Decimal("73190.25")}


# ---------------------------------------------------------------- the credit limit of a card


def _limit_entry(**changes):
    entry = {k: v for k, v in _entry().items() if k != "raw_credit_limit"}
    return {**entry, **changes}


def _read_limit(tmp_path, entry):
    _balances_file(tmp_path, accounts={"card-test": entry})
    balances, _ = read_balances(tmp_path / "balances.json")
    return balances[0].credit_limit


@pytest.mark.parametrize(("raw", "limit"), [
    (2000000, "20000.00"), (1, "0.01"), (99999999999999, "999999999999.99")])
def test_a_raw_credit_limit_is_read_in_minor_units(tmp_path, raw, limit):
    assert _read_limit(tmp_path, _limit_entry(raw_credit_limit=raw)) == Decimal(limit)


@pytest.mark.parametrize("entry", [_limit_entry(), _limit_entry(raw_credit_limit=0)], ids=["missing", "zero"])
def test_a_missing_or_zero_raw_credit_limit_is_none(tmp_path, entry):
    assert _read_limit(tmp_path, entry) is None


@pytest.mark.parametrize(("raw", "shown"), [
    (None, "None"), ("2000000", "2000000"), (2000000.5, "2000000.5"), (-2000000, "2000000"), (True, "True"),
    (False, "False"), (100000000000000, "100000000000000")],
    ids=["null", "text", "float", "negative", "true", "false", "15-digits"])
def test_a_bad_raw_credit_limit_is_refused_without_its_value(tmp_path, raw, shown):
    with pytest.raises(ValueError) as refusal:
        _read_limit(tmp_path, _limit_entry(raw_credit_limit=raw))
    reason = str(refusal.value)
    assert "card-test" in reason and "raw_credit_limit" in reason
    assert shown.lower() not in reason.lower()
