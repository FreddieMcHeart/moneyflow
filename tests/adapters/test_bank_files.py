"""The readers of the bank pull's files, and the balances side file as bank-import saves it. Synthetic data only."""

import json
import re
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from moneyflow.adapters.bank_files import BadFile, account_of, read_balances, read_raw
from moneyflow.core.model import Transaction
from moneyflow.services.bank_import import import_balances
from moneyflow.storage import store
from tests.core._builders import account, owner

_HEADER = "date,time,amount,currency,direction,mcc,description,comment,category,id"
_HEADER_UAH = "date,time,amount_uah,direction,mcc,description,comment,category,id"

_ACCOUNTS = (account("acc1"),)

_SPAN = "acc1_2026-01-01_2026-01-31"
_NAME = f"{_SPAN}.csv"
_MINIMAL = "date,amount,direction,description"
_REPO = Path(__file__).resolve().parents[2]


def _loads(directory, accounts=_ACCOUNTS):
    """read_raw on files that must load: a refusal is a failure of the test, not an error in it."""
    try:
        return read_raw(directory, accounts)
    except Exception as error:
        pytest.fail(f"the files were refused: {type(error).__name__}: {str(error)[:80]}")


def _refusal(directory, accounts=_ACCOUNTS) -> str:
    """The text of the BadFile that read_raw must raise."""
    with pytest.raises(Exception) as refused:
        read_raw(directory, accounts)
    assert type(refused.value).__name__ == BadFile.__name__, f"{type(refused.value).__name__} is not BadFile"
    assert isinstance(refused.value, ValueError)
    return str(refused.value)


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


def test_unknown_direction_names_the_file_the_line_and_the_column(tmp_path):
    raw = _raw(tmp_path, **{_SPAN: _csv(_row("t0"), _row("bad-id-7", direction="reimbursement"))})
    said = _refusal(raw)
    assert said.startswith(f"{_NAME}, line 3: direction ")
    assert "reimbursement" not in said


def test_negative_amount_names_the_file_the_line_and_the_column(tmp_path):
    raw = _raw(tmp_path, **{_SPAN: _csv(_row("t0"), _row("neg-1", amount="-5.00"))})
    said = _refusal(raw)
    assert said == f"{_NAME}, line 3: amount must be a number like 123.45, without a sign"


def test_row_currency_differing_from_account_names_the_file_the_line_and_the_column(tmp_path):
    """A USD row in a UAH account must never be summed as UAH."""
    raw = _raw(tmp_path, **{_SPAN: _csv(_row("t0"), _row("usd-1", currency="USD"))})
    said = _refusal(raw)
    assert said.startswith(f"{_NAME}, line 3: currency ")
    assert "USD" not in said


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


# ---------------------------------------------------------------- the file name


@pytest.mark.parametrize(("name", "ids", "account_id"), [
    ("acc1.csv", ("acc1",), "acc1"),
    ("my_acc.csv", ("my_acc",), "my_acc"),
    ("a_b_c.csv", ("a", "a_b_c"), "a_b_c"),
    ("acc1_2026-01-01_2026-01-31.csv", ("acc1",), "acc1"),
    ("my_acc_2026-01-01_2026-01-31.csv", ("my_acc",), "my_acc"),
], ids=["the-id", "an-id-with-underscore", "an-exact-id-wins", "with-a-span", "underscore-and-span"])
def test_the_account_of_a_file_name(name, ids, account_id):
    assert account_of(name, ids) == account_id


@pytest.mark.parametrize(("name", "ids", "account_id"), [
    ("acc1", ("acc1",), "acc1"),
    ("my_acc", ("my_acc",), "my_acc"),
    ("a_b_c", ("a", "a_b_c"), "a_b_c"),
], ids=["the-id", "an-id-with-underscore", "an-exact-id-wins"])
def test_a_file_named_as_an_account_loads_for_it(tmp_path, name, ids, account_id):
    raw = _raw(tmp_path, **{name: _csv(_row("t1"))})
    (t,) = _loads(raw, tuple(account(i) for i in ids))
    assert t.account_id == account_id


def test_a_file_of_no_account_is_refused_by_its_name_next_to_a_good_one(tmp_path):
    raw = _raw(tmp_path, acc1=_csv(_row("t1")), nobody=_csv(_row("t2")))
    with pytest.raises(ValueError, match=re.escape("nobody")):
        read_raw(raw, _ACCOUNTS)


# ---------------------------------------------------------------- columns

# The literals are SHA-256 of ["acc1","2026-01-05","10.50","expense","Кава shop",n], counted outside the code.
_ID_1 = "csv-133594f3673d5b5de5c84962805d290c"
_ID_2 = "csv-5c6a4160ce5110c396c93abff866d558"
_PINNED = "2026-01-05,10.50,expense,Кава shop"


def _minimal(*rows: str) -> str:
    return _csv(*rows, header=_MINIMAL)


def _bare(tid: str, day: int = 5, amount: str = "10.50", direction: str = "expense", description: str = "Кава shop"):
    return Transaction(
        id=tid, account_id="acc1", date=date(2026, 1, day), time=datetime(2026, 1, day), amount=Decimal(amount),
        currency="UAH", direction=direction, mcc=None, description=description, comment="", source="bank",
    )


def test_only_the_needed_columns_are_enough_and_the_id_is_the_pinned_one(tmp_path):
    raw = _raw(tmp_path, **{_SPAN: _minimal(_PINNED, "2026-01-06,3.00,income,")})
    first, second = _loads(raw)
    assert first == _bare(_ID_1)
    assert (second.description, second.time, second.id[:4]) == ("", datetime(2026, 1, 6), "csv-")


def test_amount_uah_with_only_the_needed_columns(tmp_path):
    raw = _raw(tmp_path, **{_SPAN: _csv(_PINNED, header="date,amount_uah,direction,description")})
    assert _loads(raw) == (_bare(_ID_1),)


def test_the_other_columns_may_be_empty_in_a_row(tmp_path):
    row = "2026-01-05,,10.50,,expense,,Кава shop,,,"
    assert _loads(_raw(tmp_path, **{_SPAN: _csv(row)})) == (_bare(_ID_1),)


def test_a_bom_at_the_start_of_the_file_is_fine(tmp_path):
    raw = _raw(tmp_path)
    (raw / _NAME).write_bytes(b"\xef\xbb\xbf" + _csv(_row("t1")).encode())
    (t,) = _loads(raw)
    assert (t.id, t.date) == ("t1", date(2026, 1, 5))


@pytest.mark.parametrize("amount", ["0", "1.5", "123456789012.99"], ids=["zero", "one-decimal", "twelve-digits"])
def test_an_amount_at_the_edge_loads(tmp_path, amount):
    raw = _raw(tmp_path, **{_SPAN: _minimal(f"2026-01-05,{amount},expense,shop")})
    (t,) = _loads(raw)
    assert t.amount == Decimal(amount)


# ---------------------------------------------------------------- the made id


def test_two_equal_rows_of_one_day_give_two_ids(tmp_path):
    raw = _raw(tmp_path, **{_SPAN: _minimal(_PINNED, "2026-01-05,1.00,expense,other", _PINNED)})
    got = _loads(raw)
    assert len(got) == 3
    assert [t.id for t in got if t.description == "Кава shop"] == [_ID_1, _ID_2]


def test_10_5_and_10_50_give_one_id(tmp_path):
    raw = _raw(tmp_path, **{_SPAN: _minimal("2026-01-05,10.5,expense,Кава shop")})
    assert _loads(raw) == (_bare(_ID_1),)


@pytest.mark.parametrize("other", [
    "2026-01-06,10.50,expense,Кава shop",
    "2026-01-05,10.51,expense,Кава shop",
    "2026-01-05,10.50,income,Кава shop",
    "2026-01-05,10.50,expense,Кава shop ",
    "2026-01-05,10.50,expense,кава shop",
], ids=["day", "amount", "direction", "trailing-space", "case"])
def test_a_row_that_differs_in_one_of_the_five_counts_from_one(tmp_path, other):
    raw = _raw(tmp_path, **{_SPAN: _minimal(_PINNED, other)})
    ids = [t.id for t in _loads(raw)]
    assert len(set(ids)) == 2 and ids[0] == _ID_1
    assert ids[1] != _ID_2


def test_the_account_is_part_of_the_made_id(tmp_path):
    raw = _raw(tmp_path, **{_SPAN: _minimal(_PINNED), "acc2_2026-01-01_2026-01-31": _minimal(_PINNED)})
    got = _loads(raw, (account("acc1"), account("acc2")))
    assert len({t.id for t in got}) == 2


def test_the_same_file_under_two_names_gives_each_row_once(tmp_path, capsys):
    body = _minimal(_PINNED, _PINNED)
    raw = _raw(tmp_path, **{_SPAN: body, "acc1_2026-01-02_2026-01-31": body})
    assert [t.id for t in _loads(raw)] == [_ID_1, _ID_2]
    assert "differing duplicates: 0" in capsys.readouterr().out


def test_files_that_overlap_by_whole_days_give_each_row_once(tmp_path):
    fifth, sixth = [_PINNED], ["2026-01-06,2.00,expense,tea", "2026-01-06,2.00,expense,tea"]
    raw = _raw(tmp_path, **{
        "acc1_2026-01-05_2026-01-06": _minimal(*fifth, *sixth),
        "acc1_2026-01-06_2026-01-07": _minimal(*sixth, "2026-01-07,4.00,expense,bread"),
    })
    got = _loads(raw)
    assert sorted((t.date.day, t.description) for t in got) == [(5, "Кава shop"), (6, "tea"), (6, "tea"), (7, "bread")]


# ---------------------------------------------------------------- refusals

_AMOUNT_REFUSAL = "amount must be a number like 123.45, without a sign"
_FULL = "id,date,time,amount,currency,direction,mcc,description,comment"
_OLD = "id,date,time,amount,direction,mcc,comment,description"  # description last, so a row can be short of it


def _bad(tmp_path, **cells) -> str:
    """The refusal of a file whose line 3 is a good row with these cells changed."""
    values = ["t2", "2026-01-05", "2026-01-05T12:00:00", "10.50", "UAH", "expense", "5411", "shop", ""]
    row = dict(zip(_FULL.split(","), values))
    good = ",".join(["t1", *values[1:]])
    row.update(cells)
    bad = ",".join(f'"{v}"' if "," in v else v for v in row.values())
    return _refusal(_raw(tmp_path, **{_SPAN: _csv(good, bad, header=_FULL)}))


@pytest.mark.parametrize("amount", [
    "-5.00", "+5.00", "", "1,50", "NaN", "1e3", "1.234", "1234567890123",
], ids=["negative", "plus-sign", "empty", "comma", "nan", "exponent", "three-decimals", "thirteen-digits"])
def test_a_bad_amount_is_refused_without_its_value(tmp_path, amount):
    said = _bad(tmp_path, amount=amount)
    assert said == f"{_NAME}, line 3: {_AMOUNT_REFUSAL}"
    assert not amount or amount not in said


@pytest.mark.parametrize(("column", "value"), [
    ("date", "2026-13-01"), ("date", "05.01.2026"), ("date", ""),
    ("time", "25:61 o'clock"),
    ("direction", "reimbursement"), ("direction", ""),
    ("mcc", "54a1"), ("mcc", "12.5"),
    ("currency", "USD"),
], ids=["no-such-day", "date-not-iso", "date-empty", "time", "direction", "direction-empty", "mcc-letters",
        "mcc-fraction", "currency"])
def test_a_bad_cell_is_refused_with_its_column_and_without_its_value(tmp_path, column, value):
    said = _bad(tmp_path, **{column: value})
    assert said.startswith(f"{_NAME}, line 3: {column} ")
    assert not value or value not in said


def test_a_short_row_has_no_description(tmp_path):
    raw = _raw(tmp_path, **{_SPAN: _csv("t1,2026-01-05,2026-01-05T12:00:00,1.00,expense,,,shop",
                                        "t2,2026-01-05,2026-01-05T12:00:00,77.31,expense,,", header=_OLD)})
    said = _refusal(raw)
    assert said.startswith(f"{_NAME}, line 3: description")
    assert "77.31" not in said


def test_the_line_is_the_line_of_the_file_after_a_cell_of_two_lines(tmp_path):
    raw = _raw(tmp_path, **{_SPAN: _csv('t1,2026-01-05,2026-01-05T12:00:00,1.00,expense,,"two\nlines",shop',
                                        "t2,2026-01-05,2026-01-05T12:00:00,-9.00,expense,,,shop", header=_OLD)})
    assert _refusal(raw) == f"{_NAME}, line 4: {_AMOUNT_REFUSAL}"


@pytest.mark.parametrize(("column", "header"), [
    ("date", "day,amount,direction,description"),
    ("amount", "date,sum,direction,description"),
    ("direction", "date,amount,kind,description"),
    ("description", "date,amount,direction,text"),
])
def test_a_missing_needed_column_is_refused(tmp_path, column, header):
    raw = _raw(tmp_path, **{_SPAN: _csv("t1,2026-01-05,10.50,expense,shop", header=f"id,{header}")})
    assert _refusal(raw) == f"{_NAME}: no column {column}, columns are separated by commas"


@pytest.mark.parametrize("start", [b"", b"\xef\xbb\xbf"], ids=["plain", "with-a-bom"])
def test_a_file_with_semicolons_is_refused(tmp_path, start):
    raw = _raw(tmp_path)
    (raw / _NAME).write_bytes(start + b"date;amount;direction;description\n2026-01-05;77.31;expense;shop\n")
    said = _refusal(raw)
    assert said.startswith(f"{_NAME}: no column ")
    assert said.endswith(", columns are separated by commas")
    assert "77.31" not in said


def test_the_refusals_word_for_word(tmp_path):
    no_column = _raw(tmp_path / "a", acc1=_csv("2026-01-05,expense,shop", header="date,direction,description"))
    assert _refusal(no_column) == "acc1.csv: no column amount, columns are separated by commas"
    bad_amount = _raw(tmp_path / "b", acc1=_minimal(_PINNED, "2026-01-05,-1.00,expense,shop"))
    assert _refusal(bad_amount) == "acc1.csv, line 3: amount must be a number like 123.45, without a sign"
    not_utf8 = _raw(tmp_path / "c")
    (not_utf8 / "acc1.csv").write_bytes(f"{_MINIMAL}\n2026-01-05,1.00,expense,Кава\n".encode("cp1251"))
    assert _refusal(not_utf8) == "acc1.csv can't be read as a UTF-8 CSV file"


@pytest.mark.parametrize("body", [
    f"{_MINIMAL}\n2026-01-05,1.00,expense,Кава\n".encode("cp1251"),
    f"{_MINIMAL}\n2026-01-05,1.00,expense,{'x' * 200_000}\n".encode(),
], ids=["not-utf-8", "a-cell-over-the-csv-limit"])
def test_a_file_that_is_not_a_utf8_csv_is_refused(tmp_path, body):
    raw = _raw(tmp_path)
    (raw / _NAME).write_bytes(body)
    assert _refusal(raw) == f"{_NAME} can't be read as a UTF-8 CSV file"


@pytest.mark.parametrize(("header", "row"), [
    (_MINIMAL, "2026-01-05,77.31,expense,Books, pens"),
    ("date,direction,description,amount", "2026-01-05,expense,shop,1,50"),
    (f"{_MINIMAL},id", "2026-01-05,77.31,expense,Books, pens,t2"),
], ids=["description-last", "amount-last", "id-last"])
def test_a_row_with_more_cells_than_columns_is_refused(tmp_path, header, row):
    good = ",".join({"date": "2026-01-05", "amount": "1.00", "direction": "expense", "description": "shop", "id": "t1"}[c]
                    for c in header.split(","))
    said = _refusal(_raw(tmp_path, **{_SPAN: _csv(good, row, header=header)}))
    assert said == f"{_NAME}, line 3: more cells than columns, a text with a comma goes in double quotes"


def test_empty_cells_after_the_last_column_are_fine(tmp_path):
    assert _loads(_raw(tmp_path, **{_SPAN: _minimal(f"{_PINNED},,")})) == (_bare(_ID_1),)


def test_a_row_cut_off_after_the_description_is_refused(tmp_path):
    """It would load under a made id, and the whole row of the next file a second time."""
    cut = "2026-01-06,2026-01-06T12:00:00+02:00,77.31,UAH,expense,5411,sho"
    said = _refusal(_raw(tmp_path, **{_SPAN: _csv(_row("t1"), cut)}))
    assert said == f"{_NAME}, line 3: fewer cells than columns"


@pytest.mark.parametrize("header", [f"{_MINIMAL},amount", f"{_MINIMAL},amount_uah"], ids=["same-name", "both-names"])
def test_a_column_that_is_there_twice_is_refused(tmp_path, header):
    said = _refusal(_raw(tmp_path, **{_SPAN: _csv("2026-01-05,1.00,expense,shop,2.00", header=header)}))
    assert said == f"{_NAME}: two columns amount"


def test_the_line_of_a_row_of_two_lines_is_its_first(tmp_path):
    raw = _raw(tmp_path, **{_SPAN: _minimal(_PINNED, '2026-01-05,-9.00,expense,"two\nlines"')})
    assert _refusal(raw) == f"{_NAME}, line 3: {_AMOUNT_REFUSAL}"


# ---------------------------------------------------------------- the docs


def test_the_example_file_of_the_docs_loads(tmp_path):
    body = (_REPO / "docs" / "example.csv").read_text(encoding="utf-8-sig")
    header = body.splitlines()[0].split(",")
    assert "id" not in header and "time" not in header
    got = _loads(_raw(tmp_path, **{_SPAN: body}))
    assert 10 <= len(got) <= 15
    assert len({t.id for t in got}) == len(got)
    assert all(t.id.startswith("csv-") and t.time == datetime.combine(t.date, datetime.min.time()) for t in got)


def test_the_balances_example_of_the_docs_is_read(tmp_path):
    docs = (_REPO / "docs" / "csv.md").read_text(encoding="utf-8")
    blocks = [b for b in re.findall(r"^```json\n(.*?)^```", docs, re.M | re.S) if '"schema"' in b]
    assert len(blocks) == 1
    (tmp_path / "balances.json").write_text(blocks[0], encoding="utf-8")
    balances, _ = read_balances(tmp_path / "balances.json")
    assert balances


# ---------------------------------------------------------------- today's files


def test_a_file_of_todays_shape_gives_the_same_rows(tmp_path):
    raw = _raw(tmp_path, **{_SPAN: _csv(
        "2026-01-05,2026-01-05T12:00:00+02:00,10.50,UAH,expense,5411,shop,note,food,t1",
        "2026-01-06,2026-01-06T01:30:00+02:00,2000.00,UAH,income,,from a friend,,,t2",
        "2026-01-07,2026-01-07T23:59:59+00:00,0.05,,expense,0,\"one, two\",,,t3",
    )})

    def expected(tid, day, time, amount, direction, mcc, description, comment=""):
        return Transaction(
            id=tid, account_id="acc1", date=date(2026, 1, day), time=time, amount=Decimal(amount), currency="UAH",
            direction=direction, mcc=mcc, description=description, comment=comment, source="bank",
        )

    got = read_raw(raw, _ACCOUNTS)
    assert got == (
        expected("t1", 5, datetime(2026, 1, 5, 10, 0), "10.50", "expense", 5411, "shop", "note"),
        expected("t2", 6, datetime(2026, 1, 5, 23, 30), "2000.00", "income", None, "from a friend"),
        expected("t3", 7, datetime(2026, 1, 7, 23, 59, 59), "0.05", "expense", 0, "one, two"),
    )
    assert [str(t.amount) for t in got] == ["10.50", "2000.00", "0.05"]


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
