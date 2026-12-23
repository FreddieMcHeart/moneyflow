"""python -m tools.move_files on a synthetic old repo."""

from datetime import date

import pytest
import yaml

from moneyflow.core.model import BuildRefused
from moneyflow.storage import store
from tests.services.test_change import dump
from tests.tools.test_import_old import _SPLIT, _csv, _old_repo, _row
from tools import rebuild_after
from tools.import_old.__main__ import run
from tools.move_files.__main__ import main


def _repo(tmp_path, acc1: dict | None = None, rows=("t1",), **kwargs):
    repo = _old_repo(tmp_path, files={"acc1_2026-01-01_2026-01-31.csv": _csv(*map(_row, rows))}, **kwargs)
    path = repo / "data" / "accounts.yaml"
    content = yaml.safe_load(path.read_text())
    extra = {"acc1": acc1 or {}, "cash-test": {"type": "manual"}}
    content["accounts"] = [a | extra[a["id"]] for a in content["accounts"]]
    path.write_text(yaml.safe_dump(content))
    return repo


def _move(url, repo) -> None:
    main(["--db", url, "--old-repo", str(repo)])


def _exit_code(url, repo) -> object:
    with pytest.raises(SystemExit) as refusal:
        _move(url, repo)
    return refusal.value.code


@pytest.mark.parametrize(("acc1", "expected"), [
    ({}, ("always", "MONOBANK_TOKEN")),
    ({"pull": True}, ("always", "MONOBANK_TOKEN")),
    ({"pull": True, "token_env": "TOKEN_B"}, ("always", "TOKEN_B")),
    ({"type": "card"}, ("always", "MONOBANK_TOKEN")),
    ({"pull": "on-demand"}, ("on-demand", "MONOBANK_TOKEN")),
    ({"pull": False}, ("never", "MONOBANK_TOKEN")),
    ({"pull": False, "token_env": "TOKEN_B"}, ("never", "TOKEN_B")),
    ({"type": "manual"}, ("never", None)),
    ({"type": "manual", "pull": True, "token_env": "TOKEN_B"}, ("never", None)),
], ids=["absent", "true", "true-token", "other-type", "on-demand", "false", "false-token", "manual", "manual-wins"])
def test_accounts_yaml_gives_the_stored_fields(store_conn, store_url, tmp_path, acc1, expected):
    _move(store_url, _repo(tmp_path, acc1))
    stored = {d["_id"]: (d.get("pull"), d.get("token_env")) for d in store_conn.db.accounts.find()}
    assert stored.get("acc1") == expected
    assert stored.get("cash-test") == ("never", None)


def test_it_imports_rebuilds_and_marks(store_conn, store_url, tmp_path):
    _move(store_url, _repo(tmp_path))
    assert [e["transaction_id"] for e in store.ledger_entry_docs(store_conn)] == ["t1"]
    assert store.files_moved_at(store_conn) is not None


def test_a_refused_import_leaves_no_mark(store_conn, store_url, tmp_path):
    repo = _repo(tmp_path, manual={"debt_people": {"acc1": {"opening_balance": "1.00"}}})
    assert _exit_code(store_url, repo) == 2
    assert store_conn.db.build_state.find_one({"_id": "inputs"}) is None


def test_a_refused_rebuild_exits_1_and_leaves_no_mark(store_conn, store_url, tmp_path, monkeypatch):
    def refuse(*args, **kwargs):
        raise BuildRefused("the build refuses", None)

    monkeypatch.setattr(rebuild_after, "rebuild", refuse)
    assert _exit_code(store_url, _repo(tmp_path)) == 1
    assert store_conn.db.build_state.find_one({"_id": "inputs"}) is None


def test_a_second_run_exits_2_and_writes_nothing(store_conn, store_url, tmp_path):
    repo = _repo(tmp_path)
    _move(store_url, repo)
    before = dump(store_conn)
    assert _exit_code(store_url, repo) == 2
    assert dump(store_conn) == before


def test_an_unknown_pull_value_exits_2_and_writes_nothing(store_conn, store_url, tmp_path, capsys):
    before = dump(store_conn)
    assert _exit_code(store_url, _repo(tmp_path, {"pull": "sometimes"})) == 2
    assert "acc1" in capsys.readouterr().err
    assert dump(store_conn) == before


def test_a_field_the_store_refuses_exits_2_and_leaves_no_mark(store_conn, store_url, tmp_path, capsys):
    assert _exit_code(store_url, _repo(tmp_path, {"token_env": None})) == 2
    assert "accounts_token_env_check" in capsys.readouterr().err
    assert store_conn.db.build_state.find_one({"_id": "inputs"}) is None


def test_a_second_run_does_not_need_the_files(store_conn, store_url, tmp_path):
    _move(store_url, _repo(tmp_path))
    assert _exit_code(store_url, tmp_path / "no-such-repo") == 2


def test_counted_on_rulings_are_the_same_after_the_move(store_conn, store_url, tmp_path):
    days = {"t1": {1: date(2026, 1, 6)}, "t2": date(2026, 1, 7)}
    repo = _repo(tmp_path, rows=("t1", "t2"), manual={"splits": _SPLIT, "counted_on": days})
    run(repo, store_conn)
    before = list(store_conn.db.rulings.find({"kind": "counted_on"}).sort("_id"))
    _move(store_url, repo)
    assert list(store_conn.db.rulings.find({"kind": "counted_on"}).sort("_id")) == before
    assert [(r["_id"], r["payload"]) for r in before] == [
        ("counted_on:t1:1", {"date": "2026-01-06", "part": "1"}),
        ("counted_on:t2", {"date": "2026-01-07", "part": None}),
    ]
