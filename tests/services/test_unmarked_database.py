"""A database filled by no import: entries, bank-import and pull-list work on it. Synthetic data only."""

import pytest

from moneyflow import __main__ as cli
from moneyflow.adapters import rates
from moneyflow.services import entries
from moneyflow.services.change import change, preview
from moneyflow.services.entry_checks import EntryRefused
from tests.services import test_bank_import, test_entries
from tests.services.test_change import TODAY


@pytest.fixture
def clean(store_conn):
    store_conn.db.entry_changes.delete_many({})
    assert store_conn.db.build_state.find_one({"_id": "inputs", "files_moved_at": {"$exists": True}}) is None
    yield store_conn
    store_conn.db.entry_changes.delete_many({})


def _refusal(action):
    """None when `action` is accepted, else the reason it was refused with."""
    try:
        action()
    except EntryRefused as refusal:
        return str(refusal)
    return None


def test_an_entry_can_be_previewed_set_removed_and_undone(clean):
    test_entries.seed(clean)

    def proposed():
        return entries.to_set(clean, test_entries.KIND, test_entries.card())

    assert _refusal(lambda: preview(clean, proposed(), today=TODAY)) is None
    assert _refusal(lambda: change(clean, proposed(), today=TODAY)) is None
    assert clean.db.rulings.find_one({"_id": "white_card:leg1"}) is not None
    assert _refusal(lambda: test_entries.remove(clean)) is None
    assert clean.db.rulings.find_one({"_id": "white_card:leg1"}) is None
    last = max(d["_id"] for d in clean.db.entry_changes.find())
    assert _refusal(lambda: test_entries.undo(clean, last)) is None
    assert clean.db.rulings.find_one({"_id": "white_card:leg1"}) is not None


@pytest.fixture
def command(clean, mongo_db_url, monkeypatch, capsys):
    class Clock(cli.date):
        @classmethod
        def today(cls):
            return TODAY

    monkeypatch.setattr(cli, "date", Clock)
    monkeypatch.setattr(rates, "fetch_url", test_bank_import.Pages())
    test_bank_import.seed(clean)

    def run(*argv):
        capsys.readouterr()
        try:
            code = cli.main([*argv, "--db", mongo_db_url])
        except SystemExit as stop:
            code = stop.code
        return code, capsys.readouterr().err

    return run


def test_bank_import_works(command, clean, tmp_path):
    directory = test_bank_import.pull(tmp_path / "files", acc1=[test_bank_import.row("n1")])
    assert command("bank-import", "--files", str(directory)) == (0, "")
    assert clean.db.transactions.find_one({"_id": "n1"}) is not None


def test_pull_list_works(command):
    assert command("pull-list") == (0, "")
