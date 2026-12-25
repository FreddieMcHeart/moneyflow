"""The table of writes: on a marked store every write route and every command that writes is refused, and the store
is the same before and after. The routes and their requests are the table of test_who."""

import importlib
import json

import pytest

from moneyflow import __main__ as cli
from moneyflow.adapters import rates
from moneyflow.services.demo import load_demo
from tests.api.test_who import WRITES, _client, _seed
from tests.copy_helpers import MARKS, REFUSAL, put_mark, whole_store
from tests.services.test_bank_import import Pages, pull, row, seed as seed_bank
from tests.services.test_change import TODAY
from tests.services.test_entries import mark_moved
from tests.services.test_entry_inputs import a_rule
from tests.tools.test_accounts_kind import _person
from tests.tools.test_import_old import _db_repo
from tests.tools.test_move_files import _repo

# ---------------------------------------------------------------- routes


def test_the_table_has_every_write_route(mongo_db_url):
    routes = {
        (method, route.path) for route in _client(mongo_db_url).app.routes
        for method in getattr(route, "methods", None) or () if method not in ("GET", "HEAD", "OPTIONS")
    }
    assert routes == set(WRITES)


@pytest.fixture
def client(mongo_db_url, mongo_conn):
    _seed(mongo_conn)
    return _client(mongo_db_url)


@pytest.mark.parametrize("mark", MARKS)
@pytest.mark.parametrize("route", WRITES, ids=lambda route: " ".join(route))
def test_a_write_route_on_a_marked_store_is_409(client, mongo_conn, route, mark):
    prepare, send, _, _ = WRITES[route]
    made = prepare(client)
    put_mark(mongo_conn, mark)
    before = whole_store(mongo_conn)
    response = send(client, made)
    assert (response.status_code, response.json() if response.content else None) == (409, {"detail": REFUSAL})
    assert whole_store(mongo_conn) == before


@pytest.mark.parametrize("route", WRITES, ids=lambda route: " ".join(route))
def test_the_same_request_succeeds_on_a_store_without_a_mark(client, mongo_conn, route):
    prepare, send, _, _ = WRITES[route]
    made = prepare(client)
    before = whole_store(mongo_conn)
    response = send(client, made)
    assert response.status_code in (200, 201, 204), response.text
    assert whole_store(mongo_conn) != before


# ---------------------------------------------------------------- commands and tools


@pytest.fixture(autouse=True)
def the_day(monkeypatch):
    class Clock(cli.date):
        @classmethod
        def today(cls):
            return TODAY

    monkeypatch.setattr(cli, "date", Clock)
    monkeypatch.setattr(rates, "fetch_url", Pages())


def _seeded(conn):
    seed_bank(conn)
    mark_moved(conn)


def _rebuild(conn, tmp_path, url):
    _seeded(conn)
    conn.db.ledger_entries.delete_one({"transaction_id": "s1"})  # something for the rebuild to write
    return ["rebuild"]


def _demo(conn, tmp_path, url):
    return ["migrate", "--demo"]


def _rule_file(tmp_path):
    path = tmp_path / "rule.json"
    path.write_text(json.dumps(a_rule("r-new", "categorize", {"description_contains": "ruled"}, {"category": "misc"},
                                      priority=5)))
    return str(path)


def _entries_set(conn, tmp_path, url):
    _seeded(conn)
    return ["entries", "set", "rule", _rule_file(tmp_path)]


def _entries_remove(conn, tmp_path, url):
    _seeded(conn)
    assert cli.main(["entries", "set", "rule", _rule_file(tmp_path), "--db", url]) == 0
    return ["entries", "remove", "rule", "r-new"]


def _entries_undo(conn, tmp_path, url):
    _seeded(conn)
    assert cli.main(["entries", "set", "rule", _rule_file(tmp_path), "--db", url]) == 0
    return ["entries", "undo", str(conn.db.entry_changes.find_one()["seq"])]


def _bank_import(conn, tmp_path, url):
    _seeded(conn)
    return ["bank-import", "--files", str(pull(tmp_path / "files", acc1=[row("new1")]))]


def _accounts_kind(conn, tmp_path, url):
    _seeded(conn)
    _person(conn, "alice", "Alice", "37.50")
    return []


def _adopt_overrides(conn, tmp_path, url):
    _seeded(conn)
    return []


def _investment_account(conn, tmp_path, url):
    _seeded(conn)
    return ["--id", "fund", "--name", "Fund", "--opening", "10.00"]


def _recolour(conn, tmp_path, url):
    _seeded(conn)
    path = tmp_path / "colours.json"
    path.write_text(json.dumps({d["_id"]: "#123456" for d in conn.db.categories.find()}))
    return ["apply", str(path)]


def _import_old(conn, tmp_path, url):
    return ["--old-repo", str(_db_repo(tmp_path))]


def _move_files(conn, tmp_path, url):
    return ["--old-repo", str(_repo(tmp_path))]


# name: (the module of main(), what must be there first and the arguments)
COMMANDS = {
    "rebuild": ("cli", _rebuild),
    "migrate --demo": ("cli", _demo),
    "entries set": ("cli", _entries_set),
    "entries remove": ("cli", _entries_remove),
    "entries undo": ("cli", _entries_undo),
    "bank-import": ("cli", _bank_import),
    "tools.accounts_kind": ("accounts_kind", _accounts_kind),
    "tools.adopt_overrides": ("adopt_overrides", _adopt_overrides),
    "tools.import_old": ("import_old", _import_old),
    "tools.investment_account": ("investment_account", _investment_account),
    "tools.move_files": ("move_files", _move_files),
    "tools.recolour apply": ("recolour", _recolour),
}


def _run(module: str, argv: list[str], url: str) -> int:
    main = cli.main if module == "cli" else importlib.import_module(f"tools.{module}.__main__").main
    try:
        return main([*argv, "--db", url]) or 0
    except SystemExit as stop:
        return stop.code or 0


@pytest.mark.parametrize("mark", MARKS)
@pytest.mark.parametrize("command", COMMANDS)
def test_a_command_that_writes_on_a_marked_store_exits_1(store_conn, store_url, tmp_path, capsys, command, mark):
    module, prepare = COMMANDS[command]
    argv = prepare(store_conn, tmp_path, store_url)
    put_mark(store_conn, mark)
    before = whole_store(store_conn)
    capsys.readouterr()
    assert _run(module, argv, store_url) == 1
    lines = capsys.readouterr().err.strip().splitlines()
    assert len(lines) == 1 and REFUSAL in lines[0], lines
    assert whole_store(store_conn) == before


@pytest.mark.parametrize("command", COMMANDS)
def test_the_same_command_succeeds_on_a_store_without_a_mark(store_conn, store_url, tmp_path, command):
    module, prepare = COMMANDS[command]
    argv = prepare(store_conn, tmp_path, store_url)
    before = whole_store(store_conn)
    assert _run(module, argv, store_url) == 0
    assert whole_store(store_conn) != before


def test_every_command_of_the_program_is_classified():
    commands = next(a for a in cli._parser()._actions if a.dest == "command").choices
    reads = {"check", "mcp", "serve", "pull-list", "to-review", "save-copy"}
    on_a_marked_store = {"load-copy", "not-live"}  # they work there; "migrate" without --demo does too
    writes = {name.split()[0] for name, (module, _) in COMMANDS.items() if module == "cli"}
    assert set(commands) <= reads | on_a_marked_store | writes


def test_every_tool_is_classified():
    from pathlib import Path

    tools = Path(__file__).resolve().parents[2] / "tools"
    found = {p.parent.name for p in tools.glob("*/__main__.py")}
    no_write = {"local", "month_totals", "parity", "penpot_tokens"}  # "local" writes through the commands above
    assert found <= no_write | {module for module, _ in COMMANDS.values()}
