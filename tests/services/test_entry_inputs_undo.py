"""Two refusals of the entries: an undo that would leave a rule without what it names, and an empty name.

The seed and helpers are those of test_entry_inputs.
"""

import pytest

from moneyflow.services import entries
from tests.services.test_entry_inputs import (
    CASES, a_rule, an_account, conn, do_set, everything, set_, undo,  # noqa: F401  (conn is a fixture)
)


@pytest.mark.parametrize("active", [True, False], ids=["active", "inactive"])
@pytest.mark.parametrize(("kind", "raw", "rule_kind", "match", "result"), [
    ("person", CASES["person"][1], "person_return", {"description_equals": "no such row"},
     {"person": "Bob", "category": "food"}),
    ("account", an_account("new1"), "categorize", {"account": "new1"}, {"category": "food"}),
], ids=["person", "account"])
def test_undo_does_not_leave_a_rule_without_what_it_names(conn, kind, raw, rule_kind, match, result, active):  # noqa: F811
    set_(conn, kind, raw)
    set_(conn, "rule", a_rule("r-names-it", rule_kind, match, result, priority=5, active=active))
    before = everything(conn)
    with pytest.raises(entries.EntryRefused, match=r"\br-names-it\b"):
        undo(conn, 1)
    assert everything(conn) == before


MANUAL = {
    "key": "m1", "date": "2026-02-10", "account": "acc1", "amount": "1.00", "direction": "expense",
    "category": "food", "description": "paid cash", "note": "n",
}


@pytest.mark.parametrize(("kind", "raw", "field"), [
    ("manual", MANUAL, "key"),
    ("manual", MANUAL, "description"),
    ("rule", CASES["categorize"][1], "id"),
    ("person", CASES["person"][1], "name"),
    ("account", an_account("new1"), "id"),
    ("account", an_account("new1"), "name"),
    ("owner", CASES["owner"][1], "id"),
], ids=["manual-key", "manual-description", "rule-id", "person-name", "account-id", "account-name", "owner-id"])
def test_an_empty_key_description_id_or_name_is_refused(conn, kind, raw, field):  # noqa: F811
    before = everything(conn)
    with pytest.raises(entries.EntryRefused, match=rf"\b{field}\b"):
        do_set(conn, kind, {**raw, field: ""})
    assert everything(conn) == before


@pytest.mark.parametrize(("kind", "raw"), [("manual", MANUAL), ("account", an_account("new1"))])
def test_the_seed_of_the_empty_field_cases_is_accepted(conn, kind, raw):  # noqa: F811
    do_set(conn, kind, raw)
    assert entries.log(conn)
