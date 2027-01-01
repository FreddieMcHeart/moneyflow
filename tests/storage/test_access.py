"""The document `access`: how a role change is stored (MF-57/T1). Made-up addresses only."""

import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from pymongo.collection import Collection
from pymongo.errors import DuplicateKeyError

from moneyflow.core.access import AccessRefused, NotAnOwner
from moneyflow.services.store_copy import load_copy, save_copy
from moneyflow.storage import store
from tests.copy_helpers import NOW, PASSPHRASE, put_mark, whole_store, wipe

A, B, C = "a@example.com", "b@example.com", "c@example.com"
OFF = "off@example.com"
LISTED = [A, B, C]
PERSON = "anna@example.com"
ROLE = "access.role"


def plant(conn, *people: tuple[str, str]) -> None:
    conn.db.build_state.insert_one({"_id": "access", "people": [{"email": e, "role": r} for e, r in people]})


def raw(conn) -> dict | None:
    return conn.db.build_state.find_one({"_id": "access"})


def document(*people: tuple[str, str]) -> dict:
    return {"_id": "access", "people": [{"email": e, "role": r} for e, r in people]}


def records(conn) -> list[tuple]:
    found = conn.db.changes.find().sort("_id", 1)
    return [(r["who"], r["action"], r["target"], r["old"], r["new"]) for r in found]


def set_as(store_url, email: str, role: str, listed=LISTED):
    with store.connect(store_url, who=PERSON) as conn:
        return store.set_access(conn, email, role, listed=listed, actor=None)


def test_with_no_document_nobody_has_a_role_until_one_is_set(store_conn, store_url):
    assert store.load_access(store_conn) == {}
    set_as(store_url, A, "owner", None)
    assert store.load_access(store_conn) == {A: "owner"}


def test_the_stored_roles_come_back_and_an_unknown_word_as_closed(store_conn):
    plant(store_conn, (A, "owner"), (B, "editor"), (C, "admin"))
    assert store.load_access(store_conn) == {A: "owner", B: "editor", C: "closed"}


def test_the_first_change_writes_the_document_and_one_record(store_conn, store_url):
    assert set_as(store_url, A, "owner", None) is None
    assert raw(store_conn) == document((A, "owner"))
    assert records(store_conn) == [(PERSON, ROLE, A, None, "owner")]


def test_a_change_answers_the_old_role_and_keeps_the_order_of_the_people(store_conn, store_url):
    plant(store_conn, (C, "owner"), (A, "editor"), (B, "owner"))
    assert set_as(store_url, A, "closed") == "editor"
    assert raw(store_conn) == document((C, "owner"), (A, "closed"), (B, "owner"))
    assert records(store_conn) == [(PERSON, ROLE, A, "editor", "closed")]


def test_a_first_owner_who_is_not_stored_is_written_with_a_record_of_their_own_first(store_conn, store_url):
    assert set_as(store_url, B, "editor") is None
    assert raw(store_conn) == document((A, "owner"), (B, "editor"))
    assert records(store_conn) == [(PERSON, ROLE, A, None, "owner"), (PERSON, ROLE, B, None, "editor")]


def test_the_record_of_the_added_first_owner_comes_before_one_of_a_stored_person(store_conn, store_url):
    plant(store_conn, (B, "editor"))
    assert set_as(store_url, B, "closed") == "editor"
    assert records(store_conn) == [(PERSON, ROLE, A, None, "owner"), (PERSON, ROLE, B, "editor", "closed")]


def test_a_first_owner_alone_cannot_lower_themselves(store_conn, store_url):
    with pytest.raises(AccessRefused, match="^at least one owner must stay$"):
        set_as(store_url, A, "editor")
    assert raw(store_conn) is None
    assert records(store_conn) == []


def test_the_last_owner_on_the_list_cannot_go_while_an_owner_off_the_list_is_stored(store_conn, store_url):
    plant(store_conn, (B, "owner"), (OFF, "owner"))
    before = whole_store(store_conn)
    with pytest.raises(AccessRefused, match="^at least one owner must stay$"):
        set_as(store_url, B, "editor")
    assert whole_store(store_conn) == before


@pytest.mark.parametrize("people", [((A, "owner"),), ((A, "owner"), (B, "editor"), (C, "closed"))],
                         ids=["one", "several"])
def test_the_same_role_again_writes_nothing(store_conn, store_url, people):
    plant(store_conn, *people)
    before = whole_store(store_conn)
    assert set_as(store_url, A, "owner") == "owner"
    assert whole_store(store_conn) == before


@pytest.mark.parametrize("role", ["waiting", "admin", "Owner", ""])
def test_a_role_outside_the_three_is_a_value_error(store_conn, store_url, role):
    plant(store_conn, (A, "owner"))
    before = whole_store(store_conn)
    with pytest.raises(ValueError):
        set_as(store_url, B, role)
    assert whole_store(store_conn) == before


def test_a_copy_refuses_a_role_change_and_stays_as_it_was(store_conn, store_url):
    plant(store_conn, (A, "owner"))
    put_mark(store_conn)
    before = whole_store(store_conn)
    with pytest.raises(store.NotLive):
        set_as(store_url, B, "editor")
    assert whole_store(store_conn) == before


def test_a_role_change_leaves_the_version_of_the_ledger(store_conn, store_url):
    store_conn.db.build_state.insert_one({"_id": "ledger", "version": 7})
    set_as(store_url, B, "editor")
    assert raw(store_conn) == document((A, "owner"), (B, "editor"))
    assert store.load_version(store_conn) == 7


def test_save_copy_and_load_copy_carry_the_document(store_conn, store_url, tmp_path):
    set_as(store_url, B, "editor")
    save_copy(store_conn, tmp_path / "copy", PASSPHRASE, now=NOW)
    wipe(store_conn)
    load_copy(store_conn, tmp_path / "copy", PASSPHRASE, live=True, now=NOW)
    assert raw(store_conn) == document((A, "owner"), (B, "editor"))
    assert store.load_access(store_conn) == {A: "owner", B: "editor"}


def at_once(store_url, *changes: tuple[str, str]) -> list:
    """Each change on its own connection, all let go together; what each one answered or raised."""
    barrier = threading.Barrier(len(changes))

    def change(email: str, role: str):
        with store.connect(store_url, who=PERSON) as conn:
            barrier.wait(timeout=10)
            try:
                return store.set_access(conn, email, role, listed=LISTED, actor=None)
            except AccessRefused as refusal:
                return refusal

    with ThreadPoolExecutor(max_workers=len(changes)) as pool:
        return [one.result() for one in [pool.submit(change, *each) for each in changes]]


def forget(conn) -> None:
    conn.db.build_state.delete_many({})
    conn.db.changes.delete_many({})


def test_two_owners_who_lower_each_other_at_once_leave_one_owner(store_conn, store_url):
    for attempt in range(20):
        forget(store_conn)
        plant(store_conn, (A, "owner"), (B, "owner"))
        found = at_once(store_url, (B, "editor"), (A, "editor"))
        refusals = [str(one) for one in found if isinstance(one, AccessRefused)]
        assert refusals == ["at least one owner must stay"], f"attempt {attempt}: {found}"
        assert sorted(store.load_access(store_conn).values()) == ["editor", "owner"]
        assert len(records(store_conn)) == 1


def test_two_first_changes_at_once_are_both_kept(store_conn, store_url):
    for attempt in range(20):
        forget(store_conn)
        found = at_once(store_url, (B, "editor"), (C, "closed"))
        assert found == [None, None], f"attempt {attempt}: {found}"
        assert store.load_access(store_conn) == {A: "owner", B: "editor", C: "closed"}, f"attempt {attempt}"
        assert sorted(r[2] for r in records(store_conn)) == [A, B, C]


def test_an_address_is_stored_in_lower_case_whoever_passes_it(store_conn, store_url):
    set_as(store_url, "A@Example.com ", "owner", None)
    assert raw(store_conn) == document((A, "owner"))


def test_a_first_owner_who_writes_owner_for_themselves_is_stored_once(store_conn, store_url):
    assert set_as(store_url, A, "owner") is None
    assert raw(store_conn) == document((A, "owner"))
    assert records(store_conn) == [(PERSON, ROLE, A, None, "owner")]


def test_an_unknown_stored_word_is_closed_in_the_record_of_the_next_change(store_conn, store_url):
    plant(store_conn, (A, "owner"), (B, "admin"))
    assert set_as(store_url, B, "editor") == "closed"
    assert records(store_conn) == [(PERSON, ROLE, B, "closed", "editor")]


def test_a_duplicate_key_on_the_first_insert_is_a_new_try(store_conn, store_url, monkeypatch):
    real, tries = Collection.replace_one, []

    def lost_the_race(self, *args, **kwargs):
        tries.append(1)
        if len(tries) == 1:
            raise DuplicateKeyError("another first change")
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Collection, "replace_one", lost_the_race)
    assert set_as(store_url, B, "editor") is None
    assert raw(store_conn) == document((A, "owner"), (B, "editor"))
    assert len(records(store_conn)) == 2


@pytest.mark.parametrize("role", ["closed", "editor"])
def test_an_actor_who_is_not_an_owner_changes_nothing(store_conn, store_url, role):
    plant(store_conn, (A, role), (B, "owner"))
    with pytest.raises(NotAnOwner), store.connect(store_url, who=A) as conn:
        store.set_access(conn, A, "owner", listed=LISTED, actor=A)
    assert raw(store_conn) == document((A, role), (B, "owner"))
    assert records(store_conn) == []


def test_an_owner_changes_their_own_role_while_another_stays(store_conn, store_url):
    plant(store_conn, (A, "owner"), (B, "owner"))
    with store.connect(store_url, who=A) as conn:
        assert store.set_access(conn, A, "editor", listed=LISTED, actor=A) == "owner"
    assert raw(store_conn) == document((A, "editor"), (B, "owner"))
