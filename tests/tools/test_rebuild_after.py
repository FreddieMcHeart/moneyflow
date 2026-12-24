"""tools.rebuild_after: the rebuild a tool runs after it wrote a build input."""

from datetime import datetime

import pytest

from moneyflow.services.change import Busy
from moneyflow.storage import store
from tests.core._builders import account, owner, tx
from tests.seed_ledger import seed_ledger
from tests.storage.test_mongo_ledger import entry
from tests.store_rows import insert_row
from tools.rebuild_after import rebuild_or_exit


def _stale_store(conn) -> None:
    """One transaction and a stored ledger that no build of it would give."""
    store.replace_imported(
        conn, owners=(owner(),), accounts=(account(),), transactions=(tx("t1"),), rules=(), rulings=(),
        categories=("food",), fx_rates=(), category_colours={})
    seed_ledger(conn, (entry("t1", amount="-1.23"),), summaries=())


def test_it_rebuilds_the_ledger(store_conn):
    _stale_store(store_conn)
    rebuild_or_exit(store_conn, "a-tool")
    assert [str(e.amount) for e in store.load_ledger(store_conn)] != ["-1.23"], "the ledger was not rebuilt"


def test_a_refused_build_exits_1_with_the_reason(store_conn, capsys):
    _stale_store(store_conn)
    insert_row(store_conn, "rulings", {
        "id": "category:ghost", "transaction_id": "ghost", "kind": "category",
        "payload": {"category": "food", "subcategory": None, "note": "n"}, "created_by": "operator",
        "created_at": datetime(2026, 1, 1)})
    with pytest.raises(SystemExit) as stop:
        rebuild_or_exit(store_conn, "a-tool")
    assert stop.value.code == 1
    assert "ruling on a transaction the input does not have" in capsys.readouterr().err


def test_a_busy_rebuild_exits_1(store_conn, monkeypatch, capsys):
    def busy(conn, *, today):
        raise Busy

    monkeypatch.setattr("tools.rebuild_after.rebuild", busy)
    try:
        rebuild_or_exit(store_conn, "a-tool")
        code = "no exit"
    except SystemExit as stop:
        code = stop.code
    except Busy:
        code = "Busy escaped"
    assert code == 1
    assert "written, but the ledger was not rebuilt: another change is being saved, try again" in capsys.readouterr().err
