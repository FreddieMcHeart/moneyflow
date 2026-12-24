"""`python -m moneyflow bank-import` and `pull-list` (MF-48/T5), through the real main().

Synthetic data only; the seed and the fake rate pages are those of tests/services/test_bank_import.py.
"""

import json
import re
from decimal import Decimal

import pytest

from moneyflow import __main__ as cli
from moneyflow.adapters import rates
from moneyflow.services import entries
from tests.services.test_bank_import import (
    Pages,
    everything,
    pull,
    row,
    salary,
    seed,
    transfer_row,
)
from tests.services.test_change import TODAY, dump
from tests.services.test_entries import mark_moved


@pytest.fixture
def pages(monkeypatch):
    fake = Pages()
    monkeypatch.setattr(rates, "fetch_url", fake)
    return fake


@pytest.fixture(autouse=True)
def the_day(monkeypatch):
    class Clock(cli.date):
        @classmethod
        def today(cls):
            return TODAY

    monkeypatch.setattr(cli, "date", Clock)


@pytest.fixture
def conn(store_conn):
    store_conn.db.entry_changes.delete_many({})
    seed(store_conn)
    mark_moved(store_conn)
    yield store_conn
    store_conn.db.entry_changes.delete_many({})


@pytest.fixture
def command(conn, mongo_db_url, pages, capsys):
    def run(*argv):
        capsys.readouterr()
        try:
            code = cli.main([*argv, "--db", mongo_db_url])
        except SystemExit as stop:
            code = stop.code
        out, err = capsys.readouterr()
        assert "mongodb://" not in out + err
        return code, out, err

    return run


@pytest.fixture
def files(tmp_path):
    return lambda **accounts: pull(tmp_path / "files", **accounts)


def load(command, directory, *options):
    return command("bank-import", "--files", str(directory), *options)


def stored(conn, id):
    return conn.db.transactions.find_one({"_id": id})


def assert_one_line_refusal(conn, before, code, out, err):
    assert code == 1
    assert len(err.strip().splitlines()) == 1
    assert everything(conn) == before


def balances_file(directory, text=None):
    (directory / "balances.json").write_text(text or json.dumps({
        "schema": 1, "rates": {},
        "accounts": {"acc1": {"own": "7.00", "currency": "UAH", "read_at": "2026-02-20T10:00:00+02:00"}},
    }))


# ---------------------------------------------------------------- what a run says


def test_success_says_the_counts_and_the_changed_ids(command, files):
    directory = files(acc1=[row("n1"), row("n2", amount="16.00"), row("s1", day="2026-01-05", amount="12.00", description="cafe latte")])
    code, out, _ = load(command, directory)
    assert code == 0
    assert re.search(r"added\D*2\b|\b2\D*added", out)
    assert re.search(r"changed\D*1\b|\b1\D*changed", out)
    assert "s1" in out
    for word in ("kept", "unresolved", "excluded"):
        assert re.search(rf"{word} \d+", out)


def test_success_says_the_rates_it_read(command, files):
    code, out, _ = load(command, files(usd=[row("u1")]))
    assert code == 0
    assert "2026-01-10" in out


def test_no_amount_and_no_description_is_printed(command, files):
    code, out, err = load(command, files(acc1=[
        row("n1", amount="9876.54", description="zzdesc"),
        row("s1", day="2026-01-05", amount="8765.43", description="zzother")]))
    assert code == 0
    assert "s1" in out
    assert not re.search(r"zzdesc|zzother|9876|8765", out + err)


def test_no_monobank_rate_is_a_warning(command, conn, files, pages):
    pages.sell = None
    code, _, err = load(command, files(acc1=[row("n1")]))
    assert code == 0
    assert re.search(r"(?i)monobank|sell", err)
    assert stored(conn, "n1") is not None


def test_no_nbu_rate_is_exit_1_with_nothing_written(command, conn, files, pages):
    pages.official = None
    before = everything(conn)
    code, out, err = load(command, files(usd=[row("u1")]))
    assert_one_line_refusal(conn, before, code, out, err)
    assert "2026-01-10" in err


# ---------------------------------------------------------------- options


def test_month_and_counted_on_can_be_repeated_and_an_id_can_start_with_a_dash(command, conn, files):
    directory = files(inc=[salary("-abc", "2026-01-29"), salary("payB", "2026-03-01", "5200.00")])
    code, _, err = load(command, directory, "--month=-abc=2026-02", "--month=payB=2026-03",
                        "--counted-on=-abc=2026-02-01")
    assert (code, err) == (0, "")
    assert sorted((c.kind, c.key) for c in entries.log(conn)) == [
        ("counted-on", "-abc"), ("month", "-abc"), ("month", "payB")]


def test_an_option_is_split_at_the_last_equals_sign(command, conn, files):
    code, _, _ = load(command, files(acc1=[row("a=b")]), "--exclude=a=b=internal-transfer")
    assert code == 0
    assert conn.db.rulings.find_one({"_id": "exclude:internal-transfer:a=b"}) is not None


@pytest.mark.parametrize(("value", "subcategory"), [("food/cafe", "cafe"), ("food", None)])
def test_white_card_takes_a_category_with_or_without_a_subcategory(command, conn, files, value, subcategory):
    code, _, _ = load(command, files(acc1=[transfer_row()]), f"--white-card=t1={value}")
    assert code == 0
    ruling = conn.db.rulings.find_one({"_id": "category:t1"})
    assert ruling is not None
    assert (ruling["payload"]["category"], ruling["payload"]["subcategory"]) == ("food", subcategory)


@pytest.mark.parametrize("options", [
    ["--exclude=n1"],
    ["--exclude==internal-transfer"],
    ["--exclude=n1=internal-transfer", "--exclude=n1=credit-drawdown"],
    ["--month=n1"],
    ["--white-card==food"],
], ids=["no-value", "empty-id", "id-twice", "month-no-value", "white-card-empty-id"])
def test_a_malformed_option_is_one_line_and_nothing_written(command, conn, files, options):
    before = everything(conn)
    code, out, err = load(command, files(acc1=[row("n1")]), *options)
    assert_one_line_refusal(conn, before, code, out, err)


# ---------------------------------------------------------------- refusals


def test_salaries_with_no_month_are_named(command, files):
    code, out, _ = load(command, files(inc=[salary("payA", "2026-02-02")]))
    assert code == 0
    assert "salaries waiting for a month: payA" in out.splitlines()


def test_an_import_with_no_waiting_salary_says_none(command, files):
    code, out, _ = load(command, files(acc1=[row("n1")]))
    assert code == 0
    assert "salaries waiting for a month: none" in out.splitlines()


def test_an_unpaired_transfer_is_named_with_the_option(command, conn, files):
    before = everything(conn)
    code, out, err = load(command, files(acc1=[transfer_row()]))
    assert code == 1
    assert everything(conn) == before
    assert "t1" in err and "--white-card=" in out + err


def test_a_refusal_of_the_build_names_the_id_and_the_ways_out(command, conn, files):
    before = everything(conn)
    code, out, err = load(command, files(acc1=[row("n7")]), "--white-card=n7=food")
    assert code == 1
    assert everything(conn) == before
    assert "white-card" in err and "n7" in err
    assert "--exclude" in out + err and re.search(r"\bentries\b", out + err)


# ---------------------------------------------------------------- balances


def test_balances_are_saved_after_the_rows(command, conn, files):
    directory = files(acc1=[row("n1")])
    balances_file(directory)
    code, _, _ = load(command, directory)
    assert code == 0
    saved = conn.db.balances.find_one({"_id": "acc1"})
    assert saved is not None
    assert saved["amount"].to_decimal() == Decimal("7.00")


def test_no_balances_file_is_said(command, files):
    code, out, _ = load(command, files(acc1=[row("n1")]))
    assert code == 0
    assert "no file" in out


def test_a_broken_balances_file_is_a_warning(command, conn, files):
    directory = files(acc1=[row("n1")])
    balances_file(directory, "{not json")
    code, _, err = load(command, directory)
    assert code == 0
    assert "balances" in err
    assert stored(conn, "n1") is not None


def test_a_refused_import_writes_no_balances(command, conn, files):
    directory = files(inc=[salary("payE", "2026-01-29")])
    balances_file(directory)
    before = dump(conn, "balances")
    code, _, _ = load(command, directory, "--month=payE=2026-02")  # early, with no --counted-on
    assert code == 1
    assert dump(conn, "balances") == before


# ---------------------------------------------------------------- pull-list


def test_pull_list_prints_one_json_document(command):
    code, out, err = command("pull-list")
    assert (code, err) == (0, "")
    assert out.strip(), "nothing was printed"
    document = json.loads(out)
    assert set(document) == {"owners", "budget_owner", "accounts"}
    assert [a["id"] for a in document["accounts"]] == ["acc1", "cash", "inc", "other", "usd"]


def test_pull_list_before_the_move_is_refused_and_prints_no_list(command, conn):
    """Until the move no account has its token name, so the script would pull nothing and say nothing."""
    conn.db.build_state.update_one({"_id": "inputs"}, {"$unset": {"files_moved_at": ""}})
    code, out, err = command("pull-list")
    assert (code, out) == (1, "")
    assert "move_files" in err


def test_a_wrong_exclude_reason_is_answered_with_the_ones_there_are(command, conn, files):
    before = everything(conn)
    code, out, err = load(command, files(acc1=[row("n7")]), "--exclude=n7=duplicate")
    assert_one_line_refusal(conn, before, code, out, err)
    for text in ("n7", "cross-owner-unpaired", "internal-transfer", "credit-drawdown"):
        assert text in err
