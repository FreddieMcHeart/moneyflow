"""`python -m moneyflow to-review` (MF-53/T1, spec section 2). Made-up data only."""

import json

import pytest

from moneyflow import __main__ as cli
from tests.services.test_screens import TODAY, seed


@pytest.fixture(autouse=True)
def the_day(monkeypatch):
    class Clock(cli.date):
        @classmethod
        def today(cls):
            return TODAY

    monkeypatch.setattr(cli, "date", Clock)


def _printed(capsys, argv):
    assert cli.main(argv) == 0
    out = capsys.readouterr().out
    assert out.strip(), "nothing was printed"
    return json.loads(out)


def test_to_review_prints_the_waiting_rows_as_json(store_conn, store_url, capsys):
    seed(store_conn)
    found = _printed(capsys, ["to-review", "--db", store_url])
    assert set(found) == {"to_review_count", "rows"}
    assert found["to_review_count"] == 3
    assert [(r["transaction_id"], r["description"], r["amount"]) for r in found["rows"]] == [
        ("f7", "Mystery USD", "-3.00"), ("f4", "Mystery Feb", "-75.00"), ("g1", "Mystery Jan", "-15.00")]


def test_to_review_takes_the_database_from_the_environment(store_url, monkeypatch, capsys):
    monkeypatch.setenv("MONEYFLOW_DATABASE_URL", store_url)
    assert _printed(capsys, ["to-review"]) == {"to_review_count": 0, "rows": []}
