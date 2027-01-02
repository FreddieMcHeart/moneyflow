"""The chosen language of a person: how it is stored (MF-58/T2, spec section 5). Made-up addresses only."""

import pytest
from pymongo.collection import Collection
from pymongo.errors import DuplicateKeyError

from moneyflow.storage import language, store
from tests.copy_helpers import put_mark, whole_store

A, B = "a@example.com", "b@example.com"


def _save(url, email: str, chosen: str) -> None:
    with store.connect(url, who=email) as conn:
        language.set_language(conn, email, chosen)


def _document(conn, email: str) -> dict | None:
    return conn.db.build_state.find_one({"_id": f"language:{email}"})


def _plant(conn, email: str, value: object) -> None:
    conn.db.build_state.insert_one({"_id": f"language:{email}", "language": value})


def _records(conn) -> list[tuple]:
    return [(r["who"], r["action"], r["target"]) for r in conn.db.changes.find().sort("_id", 1)]


def test_a_saved_language_is_read_back_and_a_second_save_replaces_it(store_conn, store_url):
    _save(store_url, A, "ru")
    assert language.language_of(store_conn, A) == "ru"
    assert _document(store_conn, A) == {"_id": f"language:{A}", "language": "ru"}
    _save(store_url, A, "en")
    assert language.language_of(store_conn, A) == "en"
    assert _document(store_conn, A) == {"_id": f"language:{A}", "language": "en"}


def test_a_save_leaves_one_record_with_the_address_as_its_target(store_conn, store_url):
    _save(store_url, A, "ru")
    assert _records(store_conn) == [(A, "me.language", A)]


def test_none_when_nothing_is_there(store_conn):
    assert language.language_of(store_conn, A) is None


@pytest.mark.parametrize(
    "value", ["RU", "rus", "r", "", "ru\n", "r1", "яя", 1, None, ["ru"]],
    ids=["upper", "three", "one", "empty", "newline", "digit", "cyrillic", "number", "null", "list"])
def test_a_stored_value_that_is_not_two_lower_case_letters_reads_as_none(store_conn, value):
    _plant(store_conn, A, value)
    _plant(store_conn, B, "ru")
    assert (language.language_of(store_conn, A), language.language_of(store_conn, B)) == (None, "ru")


def test_two_people_keep_their_own_choice(store_conn, store_url):
    _save(store_url, A, "ru")
    _save(store_url, B, "uk")
    assert (language.language_of(store_conn, A), language.language_of(store_conn, B)) == ("ru", "uk")


def test_a_role_change_keeps_the_language(store_conn, store_url):
    _save(store_url, B, "ru")
    with store.connect(store_url, who=A) as conn:
        store.set_access(conn, B, "editor", listed=[A, B], actor=None)
        store.set_access(conn, B, "closed", listed=[A, B], actor=None)
    assert language.language_of(store_conn, B) == "ru"


def test_a_copy_refuses_a_save_and_stays_as_it_was(store_conn, store_url):
    put_mark(store_conn)
    before = whole_store(store_conn)
    with pytest.raises(store.NotLive):
        _save(store_url, A, "ru")
    assert whole_store(store_conn) == before


class Boom(Exception):
    pass


@pytest.mark.parametrize("record_is_written", [False, True], ids=["record-fails", "fails-after-the-record"])
def test_the_language_and_its_record_are_one_transaction(store_conn, store_url, monkeypatch, record_is_written):
    _plant(store_conn, A, "en")
    before = whole_store(store_conn)
    real = Collection.insert_one

    # at the collection, so it holds however the module imports `_record`
    def insert_one(self, document, *args, **kwargs):
        if self.name != "changes":
            return real(self, document, *args, **kwargs)
        if record_is_written:
            real(self, document, *args, **kwargs)
        raise Boom

    monkeypatch.setattr(Collection, "insert_one", insert_one)
    with pytest.raises(Boom):
        _save(store_url, A, "ru")
    assert whole_store(store_conn) == before


def test_a_duplicate_key_on_the_first_save_is_a_new_try(store_conn, store_url, monkeypatch):
    real, tries = Collection.replace_one, []

    def lost_the_race(self, *args, **kwargs):
        tries.append(1)
        if len(tries) == 1:
            raise DuplicateKeyError("another first save")
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Collection, "replace_one", lost_the_race)
    _save(store_url, A, "ru")
    assert language.language_of(store_conn, A) == "ru"
    assert _records(store_conn) == [(A, "me.language", A)]
