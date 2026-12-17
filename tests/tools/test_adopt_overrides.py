"""tools.adopt_overrides: flips imported overrides to operator rulings, and only those."""

from datetime import datetime

from moneyflow.storage import store
from tests.store_rows import insert_row, read_rows
from tools.adopt_overrides.__main__ import run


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
