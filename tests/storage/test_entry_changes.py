"""The check of an `entry_changes` document. Synthetic data only."""

from datetime import datetime

import pytest

from moneyflow.storage.mongo_checks import StoreRefused, check_entry_change

_GOOD = {
    "_id": 1, "seq": 1, "kind": "white-card", "key": "t1", "before": [], "after": [], "source": "command",
    "created_at": datetime(2026, 1, 1),
}
_REQUIRED = ("seq", "kind", "key", "before", "after", "source", "created_at")


@pytest.mark.parametrize("how", ["absent", "null"])
@pytest.mark.parametrize("field", _REQUIRED)
def test_a_missing_required_field_is_refused(field, how):
    doc = {k: v for k, v in _GOOD.items() if k != field}
    if how == "null":
        doc[field] = None
    with pytest.raises(StoreRefused, match=f"entry_changes_{field}_not_null"):
        check_entry_change(doc)


def test_another_source_is_refused():
    with pytest.raises(StoreRefused, match="entry_changes_source_check"):
        check_entry_change(_GOOD | {"source": "app"})
