"""category_flags truth table (MF-31/T1): which ledger entries can take an app category ruling. Mock data only."""

import pytest

from moneyflow.core.screens import category_flags


@pytest.mark.parametrize("whole_row, status, decided_by, owner, expected", [
    (True, "unresolved", None, None, (True, False)),
    (True, "kept", None, None, (False, False)),
    (True, "kept", "rule:r1", None, (True, False)),
    (True, "kept", "ruling:category:t1", "operator", (True, True)),
    (True, "kept", "ruling:override:t1", "import", (False, False)),
    (True, "kept", "ruling:category:t1", None, (False, False)),
    (False, "kept", "rule:r1", None, (False, False)),
    (True, "excluded", "ruling:x3", None, (False, False)),
    (True, "excluded", "ruling:x3", "operator", (False, False)),
    (True, "excluded", "rule:r1", None, (False, False)),
], ids=["unresolved", "kept-undecided", "rule", "operator-ruling", "import-ruling", "ruling-no-owner", "split-part",
        "excluded", "excluded-with-operator-category-ruling", "excluded-by-rule"])
def test_category_flags_truth_table(whole_row, status, decided_by, owner, expected):
    assert category_flags(whole_row, status, decided_by, owner) == expected
