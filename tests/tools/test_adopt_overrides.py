"""tools.adopt_overrides: flips imported overrides to operator rulings, and only those."""

from datetime import datetime

import pytest

from moneyflow.services.change import Busy
from moneyflow.storage import store
from tests.core._builders import account, owner, tx
from tests.seed_ledger import seed_ledger
from tests.storage.test_mongo_ledger import entry
from tests.store_rows import insert_row, read_rows
from tools.adopt_overrides.__main__ import main, run


def _ruling(rid: str, tid: str, created_by: str) -> dict:
    return {
        "id": rid, "transaction_id": tid, "kind": "category",
        "payload": {"category": "food", "subcategory": None, "note": "n"},
        "created_by": created_by, "created_at": datetime(2026, 1, 1),
    }


def test_adopt_flips_only_imported_overrides(store_conn, capsys):
    insert_row(store_conn, "rulings", _ruling("override:a", "a", "import"))
    insert_row(store_conn, "rulings", _ruling("manual:b", "b", "import"))
    insert_row(store_conn, "rulings", _ruling("category:c", "c", "operator"))
    before = {r["id"]: r for r in read_rows(store_conn, "rulings")}

    assert run(store_conn) == 1

    assert "adopted 1" in capsys.readouterr().out
    after = {r["id"]: r for r in read_rows(store_conn, "rulings")}
    assert after["override:a"] == before["override:a"] | {"created_by": "operator"}
    assert after["manual:b"] == before["manual:b"]
    assert after["category:c"] == before["category:c"]

    assert run(store_conn) == 0
    assert "adopted 0" in capsys.readouterr().out
    assert store.imported_override_count(store_conn) == 0


def _stale_store(conn) -> None:
    """One transaction with an imported override, and a stored ledger that no build of it would give."""
    store.replace_imported(
        conn, owners=(owner(),), accounts=(account(),), transactions=(tx("t1"),), rules=(), rulings=(),
        categories=("food",), fx_rates=(), category_colours={},
    )
    insert_row(conn, "rulings", _ruling("override:t1", "t1", "import"))
    seed_ledger(conn, (entry("t1", amount="-1.23"),), summaries=(), built_for=tx().date)


def test_adopt_rebuilds_the_ledger(store_conn, store_url):
    _stale_store(store_conn)
    main(["--db", store_url])
    assert [str(e.amount) for e in store.load_ledger(store_conn)] != ["-1.23"], "the ledger was not rebuilt"


def test_adopt_exits_1_with_the_reason_when_the_build_is_refused(store_conn, store_url, capsys):
    _stale_store(store_conn)
    insert_row(store_conn, "rulings", _ruling("category:ghost", "ghost", "operator"))
    with pytest.raises(SystemExit) as stop:
        main(["--db", store_url])
    assert stop.value.code == 1
    said = capsys.readouterr()
    assert "ruling on a transaction the input does not have" in said.out + said.err


def test_adopt_exits_1_when_the_rebuild_is_busy(store_conn, store_url, monkeypatch, capsys):
    _stale_store(store_conn)

    def busy(conn, *, today):
        raise Busy

    monkeypatch.setattr("tools.rebuild_after.rebuild", busy)
    try:
        main(["--db", store_url])
        code = "no exit"
    except SystemExit as stop:
        code = stop.code
    except Busy:
        code = "Busy escaped"
    assert code == 1
    assert "written, but the ledger was not rebuilt: another change is being saved, try again" in capsys.readouterr().err
