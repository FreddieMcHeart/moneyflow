"""services.store_copy: the encrypted file, what it refuses, and the loaded store. Made-up data only."""

import os
import stat
from datetime import date, datetime

import pytest
from bson import ObjectId, json_util
from bson.decimal128 import Decimal128
from bson.int64 import Int64
from fastapi.testclient import TestClient
from pymongo.collection import Collection

from moneyflow.api.gate import Local
from moneyflow.api.web import create_app
from moneyflow.core.model import NO_SETTINGS
from moneyflow.services import store_copy
from moneyflow.storage import marks, mongo, store, whole
from tests.conftest import after_an_index_drop
from tests.copy_helpers import (
    NOW, PASSPHRASE, lines_of, mark_of, put_demo, put_mark, seal, unseal, whole_store, wipe,
)
from tests.settings_helpers import by_calendar, put_settings

TODAY = date(2026, 2, 10)
PAGES = ("/api/meta", "/api/cycle", "/api/months", "/api/transactions", "/api/plan", "/api/categories")

TYPED = {
    "accounts": [{
        "_id": "a1", "trailing": Decimal128("1.00"), "short": Decimal128("1.0"), "day": datetime(2026, 1, 2),
        "moment": datetime(2026, 1, 2, 3, 4, 5, 6000), "small": 5, "big": Int64(5), "object": ObjectId("0" * 23 + "1"),
        "yes": True, "nothing": None, "nested": [[1, Int64(2)], {"deep": [Decimal128("0.00")]}], "name": "Кім, кава"}],
    "owners": [{"_id": "o1"}, {"_id": "o2", "note": None}],
    "build_state": [{"_id": "ledger", "version": 3, "shape": 2}],
}


def _fill(conn, documents) -> None:
    for name, found in documents.items():
        conn.db[name].insert_many([dict(d) for d in found])


def _save(conn, path):
    return store_copy.save_copy(conn, path, PASSPHRASE, now=NOW)


def _load(conn, path, passphrase=PASSPHRASE, *, live=False):
    return store_copy.load_copy(conn, path, passphrase, live=live, now=NOW)


def _check(conn, path, passphrase=PASSPHRASE):
    return store_copy.check_copy(conn, path, passphrase)


@pytest.fixture
def path(tmp_path):
    return tmp_path / "store.copy"


@pytest.fixture
def typed(store_conn, path):
    """A copy of the typed documents built from the spec, and the store empty again; what the store held."""
    _fill(store_conn, TYPED)
    held = whole_store(store_conn)
    seal(path, lines_of(store_conn))
    wipe(store_conn)
    return held


def _counted(counts) -> dict:
    return {name: n for name, n in counts.items() if n}


# ---------------------------------------------------------------- round trip


def test_every_value_type_comes_back_equal_by_type(store_conn, path):
    _fill(store_conn, TYPED)
    held = whole_store(store_conn)
    assert _counted(_save(store_conn, path)) == {"accounts": 1, "owners": 2, "build_state": 1}
    wipe(store_conn)
    assert _counted(_load(store_conn, path)) == {"accounts": 1, "owners": 2, "build_state": 1}
    assert whole_store(store_conn, marks=False) == held


def test_the_saved_file_is_in_the_format_of_the_spec(store_conn, path):
    _fill(store_conn, TYPED)
    put_mark(store_conn)
    _save(store_conn, path)
    assert path.is_file(), "no copy was written"
    header, lines = unseal(path)
    assert set(header) == {"n", "r", "p", "salt", "nonce"}
    assert (header["n"], header["r"], header["p"]) == (2**17, 8, 1)
    first, documents = json_util.loads(lines[0]), [json_util.loads(line) for line in lines[1:]]
    assert set(first) == {"format", "app", "at", "counts"} and first["format"] == 1
    assert _counted(first["counts"]) == {"accounts": 1, "owners": 2, "build_state": 1}
    assert sorted((d["c"], d["d"]["_id"]) for d in documents) == [
        ("accounts", "a1"), ("build_state", "ledger"), ("owners", "o1"), ("owners", "o2")]
    assert "Кім".encode() not in path.read_bytes()


def test_salt_and_nonce_are_new_for_every_file(store_conn, tmp_path):
    _fill(store_conn, TYPED)
    headers = []
    for name in ("one", "two"):
        _save(store_conn, tmp_path / name)
        assert (tmp_path / name).is_file(), "no copy was written"
        headers.append(unseal(tmp_path / name)[0])
    assert headers[0]["salt"] != headers[1]["salt"] and headers[0]["nonce"] != headers[1]["nonce"]


def test_a_file_built_from_the_spec_loads(store_conn, path, typed):
    _load(store_conn, path)
    assert whole_store(store_conn, marks=False) == typed


def _answers(url) -> dict:
    client = TestClient(create_app(url, today=lambda: TODAY, gate=Local()), base_url="http://127.0.0.1")
    found = {}
    for page in PAGES:
        response = client.get(page)
        assert response.status_code == 200, (page, response.text)
        found[page] = response.json()
    found["/api/meta"].pop("not_live", None)
    return found


def test_a_seeded_store_gives_the_same_six_page_answers_after_save_and_load(store_conn, store_url, path):
    put_demo(store_conn)
    before = _answers(store_url)
    _save(store_conn, path)
    wipe(store_conn)
    _load(store_conn, path)
    assert _answers(store_url) == before


# ---------------------------------------------------------------- refused files


def _cut(path):
    path.write_bytes(path.read_bytes()[:-10])


def _flip_body(path):
    data = bytearray(path.read_bytes())
    data[-20] ^= 1
    path.write_bytes(bytes(data))


def _change_header(path):
    """The same JSON with one more space: only the check of the header can tell."""
    path.write_bytes(path.read_bytes().replace(b'{"n"', b'{ "n"', 1))


def _other_magic(path):
    path.write_bytes(path.read_bytes().replace(b"MFCOPY1", b"MFCOPY2", 1))


DAMAGE = {"a cut file": _cut, "a changed byte of the body": _flip_body, "a changed header": _change_header,
          "another first line": _other_magic}


def _refused(conn, path, passphrase=PASSPHRASE):
    before = whole_store(conn)
    with pytest.raises(store_copy.CopyRefused) as refusal:
        _load(conn, path, passphrase)
    assert whole_store(conn) == before
    assert PASSPHRASE not in str(refusal.value) and passphrase not in str(refusal.value)


def test_a_wrong_passphrase_is_refused(store_conn, path, typed):
    _refused(store_conn, path, "another-made-up-passphrase")


@pytest.mark.parametrize("damage", DAMAGE)
def test_a_damaged_file_is_refused(store_conn, path, typed, damage):
    DAMAGE[damage](path)
    _refused(store_conn, path)


@pytest.mark.parametrize("settings", [
    {"n": 2**14}, {"r": 4}, {"p": 2}, {"n": 2**30, "kdf_n": 2**17},
], ids=["a smaller n", "another r", "another p", "a huge n"])
def test_other_scrypt_settings_are_refused(store_conn, path, settings):
    _fill(store_conn, TYPED)
    lines = lines_of(store_conn)
    wipe(store_conn)
    seal(path, lines, **settings)
    _refused(store_conn, path)


@pytest.mark.parametrize("wrong", [{"version": 2}, {"miscount": 1}], ids=["format 2", "a count that does not match"])
def test_a_file_that_opens_but_is_not_right_is_refused(store_conn, path, wrong):
    _fill(store_conn, TYPED)
    lines = lines_of(store_conn, **wrong)
    wipe(store_conn)
    seal(path, lines)
    _refused(store_conn, path)


def test_check_refuses_a_wrong_passphrase(store_conn, path, typed):
    with pytest.raises(store_copy.CopyRefused):
        _check(store_conn, path, "another-made-up-passphrase")


# ---------------------------------------------------------------- the target


def test_a_store_with_documents_is_refused(store_conn, path, typed):
    store_conn.db.categories.insert_one({"_id": "Food", "name": "Food"})
    _refused(store_conn, path)


def test_a_store_without_the_indexes_is_refused(store_conn, store_url, path, typed):
    store_conn.db.plan_lines.drop_index("plan_lines_key")
    try:
        _refused(store_conn, path)
    finally:
        after_an_index_drop(lambda: mongo.migrate(store_url))


def test_a_store_marked_loading_is_emptied_and_loaded(store_conn, path, typed):
    store_conn.db.categories.insert_one({"_id": "Food", "name": "Food"})
    put_mark(store_conn, "loading")
    _load(store_conn, path)
    assert whole_store(store_conn, marks=False) == typed
    assert mark_of(store_conn, "loading") is None


def test_a_load_that_breaks_leaves_loading_and_the_store_refuses_writes(store_conn, path, typed, monkeypatch):
    insert, calls = Collection.insert_many, []

    def breaking(self, *args, **kwargs):
        calls.append(self.name)
        if len(calls) > 1:
            raise RuntimeError("broken in the middle")
        return insert(self, *args, **kwargs)

    monkeypatch.setattr(Collection, "insert_many", breaking)
    with pytest.raises(RuntimeError, match="broken in the middle"):
        _load(store_conn, path)
    monkeypatch.undo()
    assert mark_of(store_conn, "loading") is not None
    with pytest.raises(marks.NotLive):
        store.add_category(store_conn, "Travel")
    _load(store_conn, path)
    assert whole_store(store_conn, marks=False) == typed
    assert mark_of(store_conn, "loading") is None


@pytest.mark.parametrize("live", [False, True], ids=["copy", "live"])
def test_a_store_that_differs_after_the_load_stays_closed(store_conn, path, typed, monkeypatch, live):
    fill = whole.fill

    def one_changed(conn, documents):
        fill(conn, documents)
        conn.db.accounts.insert_one({"_id": "demo-extra"})

    monkeypatch.setattr(whole, "fill", one_changed)
    with pytest.raises(store_copy.CopyRefused, match="differs from the file"):
        _load(store_conn, path, live=live)
    assert mark_of(store_conn, "loading") is not None and mark_of(store_conn) is None


def test_a_loaded_store_is_marked_not_live(store_conn, path, typed):
    _load(store_conn, path)
    assert mark_of(store_conn) == {"_id": "not_live", "live_at": None, "since": NOW}
    assert mark_of(store_conn, "loading") is None


def test_a_store_loaded_as_live_has_no_mark(store_conn, path, typed):
    _load(store_conn, path, live=True)
    assert whole_store(store_conn) == typed


def test_the_marks_of_the_source_are_not_in_the_copy(store_conn, path):
    _fill(store_conn, TYPED)
    held = whole_store(store_conn)
    put_mark(store_conn)
    _save(store_conn, path)
    wipe(store_conn)
    _load(store_conn, path, live=True)
    assert whole_store(store_conn) == held


def test_a_store_with_a_load_that_did_not_finish_is_not_saved(store_conn, path):
    _fill(store_conn, TYPED)
    put_mark(store_conn, "loading")
    with pytest.raises(store_copy.CopyRefused, match="didn't finish"):
        _save(store_conn, path)
    assert not path.exists()


def test_a_file_that_appears_during_the_save_is_not_overwritten(store_conn, path, monkeypatch):
    _fill(store_conn, TYPED)
    read_all = whole.read_all

    def another_save_wins(conn):
        path.write_bytes(b"keep me")
        return read_all(conn)

    monkeypatch.setattr(whole, "read_all", another_save_wins)
    with pytest.raises(FileExistsError):
        _save(store_conn, path)
    assert path.read_bytes() == b"keep me"
    assert os.listdir(path.parent) == [path.name]


# ---------------------------------------------------------------- saving


def test_an_unknown_collection_stops_the_save_by_name(store_conn, path):
    store_conn.db.strange_things.insert_one({"_id": 1})
    try:
        with pytest.raises((whole.UnknownCollection, store_copy.CopyRefused), match="strange_things"):
            _save(store_conn, path)
        assert not path.exists()
    finally:
        store_conn.db.drop_collection("strange_things")


def test_the_file_has_mode_600_and_no_temporary_one_is_left(store_conn, path):
    _fill(store_conn, TYPED)
    _save(store_conn, path)
    assert [p.name for p in path.parent.iterdir()] == [path.name]
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_an_existing_file_is_refused(store_conn, path):
    path.write_bytes(b"keep me")
    with pytest.raises(store_copy.CopyRefused):
        _save(store_conn, path)
    assert path.read_bytes() == b"keep me"


def test_a_save_that_fails_leaves_no_file(store_conn, path, monkeypatch):
    _fill(store_conn, TYPED)

    def failing(*args, **kwargs):
        raise OSError("no space left")

    for name in ("replace", "rename", "link"):
        monkeypatch.setattr(os, name, failing)
    with pytest.raises((OSError, store_copy.CopyRefused)):
        _save(store_conn, path)
    assert list(path.parent.iterdir()) == []


# ---------------------------------------------------------------- check


def test_check_of_an_equal_store_counts_nothing(store_conn, path, typed):
    _load(store_conn, path)
    found = _check(store_conn, path)
    assert found.get("accounts", (0, 0, 0)) == (0, 0, 0) and not any(any(n) for n in found.values())
    store_conn.db.owners.delete_one({"_id": "o1"})
    assert _check(store_conn, path).get("owners") == (1, 0, 0)


def test_check_counts_missing_extra_and_different_and_writes_nothing(store_conn, path, typed):
    _load(store_conn, path)
    store_conn.db.owners.delete_one({"_id": "o1"})
    store_conn.db.categories.insert_one({"_id": "Food"})
    # A new document: Firestore skips an update of 1.00 to 1.0, the number is the same.
    account = store_conn.db.accounts.find_one_and_delete({"_id": "a1"})
    store_conn.db.accounts.insert_one(account | {"trailing": Decimal128("1.0")})
    store_conn.db.build_state.update_one({"_id": "ledger"}, {"$set": {"version": Int64(3)}})
    before = whole_store(store_conn)
    found = _check(store_conn, path)
    assert {name: n for name, n in found.items() if any(n)} == {
        "owners": (1, 0, 0), "categories": (0, 1, 0), "accounts": (0, 0, 1), "build_state": (0, 0, 1)}
    assert whole_store(store_conn) == before


# ---------------------------------------------------------------- settings (MF-50/T3)

def test_a_copy_keeps_the_settings(store_conn, path):
    settings = by_calendar("2026-03", "EUR")
    put_demo(store_conn)
    put_settings(store_conn, settings)
    _save(store_conn, path)
    wipe(store_conn)
    _load(store_conn, path)
    assert store.load_settings(store_conn) == settings


def test_a_copy_made_without_settings_loads_with_no_settings(store_conn, path):
    put_demo(store_conn)
    _save(store_conn, path)
    wipe(store_conn)
    _load(store_conn, path)
    assert store.load_settings(store_conn) == NO_SETTINGS
