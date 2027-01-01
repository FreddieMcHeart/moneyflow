"""Roles of the people on the list (MF-57/T1). Made-up addresses only."""

import pytest

from moneyflow.core import access
from moneyflow.core.access import (
    CLOSED,
    EDITOR,
    OWNER,
    WAITING,
    AccessRefused,
    BadAddress,
)

A, B, C = "a@example.com", "b@example.com", "c@example.com"
OFF = "off@example.com"
LISTED = [A, B, C]
KEPT = "at least one owner must stay"


def refused(text: str, stored: dict, email: str, role: str, listed: list[str] | None) -> None:
    before = dict(stored)
    with pytest.raises(AccessRefused) as refusal:
        access.changed(stored, email, role, listed)
    assert str(refusal.value) == text
    assert stored == before


@pytest.mark.parametrize(("text", "found"), [
    ("a@example.com", A), ("  a@example.com \n", A), ("A@Example.COM", A),
], ids=["as-it-is", "spaces-around", "upper-case"])
def test_an_address_is_cut_and_lower_cased(text, found):
    assert access.address(text) == found


@pytest.mark.parametrize("text", [
    "", "a.example.com", "@example.com", "a@", "a@@example.com", "a@b@example.com", "a b@example.com",
    "a@exa mple.com",
], ids=["empty", "no-at", "nothing-before", "nothing-after", "two-ats", "two-parts", "space-before-the-at", "space-after-the-at"])
def test_a_text_that_is_no_address_is_refused(text):
    with pytest.raises(BadAddress) as refusal:
        access.address(text)
    assert str(refusal.value) == "not an email address"


@pytest.mark.parametrize("word", [OWNER, EDITOR, CLOSED])
def test_a_stored_word_is_the_role(word):
    assert access.role_of(B, LISTED, {A: OWNER, B: word}) == word


def test_a_listed_person_with_nothing_stored_waits():
    assert access.role_of(B, LISTED, {A: OWNER}) == WAITING


def test_an_unknown_stored_word_is_closed():
    assert access.role_of(B, LISTED, {A: OWNER, B: "admin"}) == CLOSED


def test_an_address_in_upper_case_has_the_role_of_the_lower_case_one():
    assert access.role_of("B@Example.com", LISTED, {A: OWNER, B: EDITOR}) == EDITOR


def test_with_nothing_stored_the_first_on_the_list_is_the_owner():
    assert access.role_of(A, LISTED, {}) == OWNER
    assert access.role_of(B, LISTED, {}) == WAITING


@pytest.mark.parametrize("word", [EDITOR, CLOSED])
def test_a_first_address_stored_as_less_never_becomes_the_owner(word):
    assert access.role_of(A, LISTED, {A: word}) == word
    assert access.role_of(B, LISTED, {A: word}) == WAITING


def test_when_another_on_the_list_is_the_owner_the_first_one_waits():
    assert access.role_of(A, LISTED, {B: OWNER}) == WAITING
    assert access.role_of(B, LISTED, {B: OWNER}) == OWNER


def test_a_stored_owner_off_the_list_leaves_the_first_one_the_owner():
    assert access.role_of(A, LISTED, {OFF: OWNER}) == OWNER


def test_a_first_owner_who_is_not_stored_is_added_before_the_change():
    found = access.changed({}, B, EDITOR, LISTED)
    assert list(found.items()) == [(A, OWNER), (B, EDITOR)]


def test_the_first_owner_is_added_when_the_stored_owner_is_off_the_list():
    assert access.changed({OFF: OWNER}, B, EDITOR, LISTED) == {OFF: OWNER, A: OWNER, B: EDITOR}


def test_the_first_owner_is_not_added_when_another_on_the_list_is_the_owner():
    assert access.changed({B: OWNER}, C, EDITOR, LISTED) == {B: OWNER, C: EDITOR}


def test_a_first_owner_alone_cannot_lower_themselves():
    refused(KEPT, {}, A, EDITOR, LISTED)


@pytest.mark.parametrize("word", [EDITOR, CLOSED])
def test_a_first_address_stored_as_less_is_not_added_as_owner_by_a_change(word):
    refused(KEPT, {A: word}, B, EDITOR, LISTED)


def test_with_a_first_address_stored_as_less_another_can_be_made_owner():
    assert access.changed({A: EDITOR}, B, OWNER, LISTED) == {A: EDITOR, B: OWNER}


@pytest.mark.parametrize("word", [EDITOR, CLOSED])
def test_the_last_owner_on_the_list_cannot_go_while_an_owner_off_the_list_is_stored(word):
    refused(KEPT, {B: OWNER, OFF: OWNER}, B, word, LISTED)


def test_with_two_owners_one_can_go():
    assert access.changed({A: OWNER, B: OWNER}, A, CLOSED, LISTED) == {A: CLOSED, B: OWNER}


@pytest.mark.parametrize("word", [EDITOR, CLOSED])
def test_without_a_list_the_first_change_must_store_an_owner(word):
    refused("name an owner first", {}, A, word, None)


def test_without_a_list_an_owner_can_be_stored_first():
    assert access.changed({}, A, OWNER, None) == {A: OWNER}


def test_without_a_list_and_no_stored_owner_a_change_asks_for_one():
    refused("name an owner first", {A: EDITOR}, B, CLOSED, None)


@pytest.mark.parametrize("word", [EDITOR, CLOSED])
def test_without_a_list_the_last_owner_cannot_be_lowered(word):
    refused(KEPT, {A: OWNER, B: EDITOR}, A, word, None)


def test_without_a_list_one_of_two_owners_can_go():
    assert access.changed({A: OWNER, B: OWNER}, B, EDITOR, None) == {A: OWNER, B: EDITOR}


@pytest.mark.parametrize("listed", [None, LISTED], ids=["command", "app"])
@pytest.mark.parametrize("stored", [{A: OWNER}, {A: OWNER, B: EDITOR, C: CLOSED}], ids=["one", "several"])
def test_the_same_role_again_answers_the_same_roles(stored, listed):
    assert access.changed(stored, A, OWNER, listed) == stored


@pytest.mark.parametrize("listed", [None, LISTED], ids=["command", "app"])
def test_the_same_role_again_is_never_refused_with_no_owner_stored(listed):
    assert access.changed({A: EDITOR}, A, EDITOR, listed) == {A: EDITOR}
