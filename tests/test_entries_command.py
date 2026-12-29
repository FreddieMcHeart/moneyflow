"""`python -m moneyflow entries` (MF-48/T4, spec section 4), through the real main() and a few real processes.

Synthetic data only; the seed is that of test_entry_inputs. No test opens a connection to the outside: urllib is blocked.
"""

import io
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

import pytest

from moneyflow import __main__ as cli
from moneyflow.core import build as core_build
from moneyflow.services import entries
from moneyflow.services.change import preview
from moneyflow.storage import mongo
from moneyflow.storage.mongo_checks import StoreRefused
from tests.services.test_change import TODAY, assert_results_are_a_fresh_build, dump, move_the_version
from tests.services.test_entries import seed as seed_white_card
from tests.services.test_entry_inputs import CASES, COLLECTIONS, an_account, cash_account, seed

ROOT = Path(__file__).resolve().parents[1]
MARK = "zzurlmarkzz"
SECRET = "987654"


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def opened(*args, **kwargs):
        raise AssertionError("a test opened a connection")

    def unreachable(*args, **kwargs):
        raise urllib.error.URLError("blocked by the test")

    monkeypatch.setattr(urllib.request.OpenerDirector, "open", opened)
    monkeypatch.setattr(urllib.request, "urlopen", unreachable)


@pytest.fixture(autouse=True)
def the_day(monkeypatch):
    class Clock(cli.date):
        @classmethod
        def today(cls):
            return TODAY

    monkeypatch.setattr(cli, "date", Clock)


@pytest.fixture
def conn(store_conn):
    store_conn.db.entry_changes.delete_many({})
    seed(store_conn)
    yield store_conn
    store_conn.db.entry_changes.delete_many({})


@pytest.fixture
def url(conn, mongo_db_url):
    """The URL of the test database, with a mark that no output may show."""
    return f"{mongo_db_url}{'&' if '?' in mongo_db_url else '?'}appName={MARK}"


class NoInput(io.TextIOBase):
    """Stdin of a command that must not ask anything."""

    def read(self, *args):
        raise AssertionError("the command read stdin")

    readline = read


@pytest.fixture
def run(url, monkeypatch, capsys):
    def command(*argv, stdin: bytes | None = None, db=True):
        stream = NoInput() if stdin is None else io.TextIOWrapper(io.BytesIO(stdin), encoding="utf-8")
        monkeypatch.setattr(sys, "stdin", stream)
        capsys.readouterr()
        try:
            code = cli.main(["entries", *argv, *(["--db", url] if db else [])])
        except SystemExit as stop:
            code = stop.code
        out, err = capsys.readouterr()
        assert MARK not in out + err and "mongodb://" not in out + err
        assert "\x1b" not in out + err
        return code, out, err

    return command


@pytest.fixture
def write_file(tmp_path):
    def written(raw, name="entry.json"):
        path = tmp_path / name
        data = raw if isinstance(raw, bytes) else json.dumps(raw, ensure_ascii=False).encode()
        path.write_bytes(data)
        return str(path)

    return written


def everything(conn):
    return dump(conn, *COLLECTIONS)


def sources(conn):
    return dump(conn, *mongo.INPUT_COLLECTIONS)


def json_lines(text):
    return [json.loads(line) for line in text.splitlines()]


def says_word(text, word):
    return re.search(rf"(?<![\w-]){re.escape(str(word))}(?![\w-])", text) is not None


def done(result):
    code, out, err = result
    assert (code, err) == (0, ""), (code, out, err)
    return out


def refused(conn, result, *words, before):
    code, out, err = result
    assert (code, out) == (1, ""), (code, out, err)
    assert len(err.splitlines()) == 1 and "Traceback" not in err, err
    for word in words:
        assert word in err, err
    assert SECRET not in err and "SECRETTEXT" not in err
    assert everything(conn) == before


# ---------------------------------------------------------------- one entry of each kind

ENTRIES = {
    "rule": CASES["categorize"][1],
    "person": CASES["person"][1],
    "account": an_account("new1", name="Новий"),
    "owner": CASES["owner"][1],
    "split": {"transaction": "e1", "parts": [{"amount": "40.00", "category": "food", "subcategory": "cafe"},
                                             {"amount": "25.50", "category": "misc"}]},
    "debt": {"transaction": "e2", "person": "alice", "kind": "lent", "note": "till spring"},
    "reimbursement": {"transaction": "back", "category": "food"},
    "white-card": {"transaction": "leg1", "category": "food", "subcategory": "cafe"},
    "month": {"transaction": "pay2", "budget_month": "2026-03"},
    "counted-on": {"transaction": "e1", "date": "2026-01-20"},
    "exclude": {"transaction": "e2", "reason": "internal-transfer", "note": "own money"},
    "manual": {"key": "m1", "date": "2026-02-10", "account": "acc1", "amount": "12.30", "direction": "expense",
               "category": "food", "subcategory": "cafe", "description": "Кава ☕", "note": "n1"},
    "investment": {"id": "bonds", "name": "Bonds", "opening": "12.50"},
}
KEY_FIELD = {"rule": "id", "person": "name", "account": "id", "owner": "id", "manual": "key", "investment": "id"}
# bad input of each kind and the field the refusal names
BAD = {
    "rule": ("priority", "high"),
    "person": ("opening_balance", "987654.321"),
    "account": ("currency", "uah"),
    "owner": ("budget", 1),
    "split": ("parts", []),
    "debt": ("person", "nobody"),
    "reimbursement": ("category", "nothing"),
    "white-card": ("subcategory", "bar"),
    "month": ("budget_month", "2026-13"),
    "counted-on": ("date", "2026-02-30"),
    "exclude": ("reason", "operator"),
    "manual": ("amount", "987654.321"),
    "investment": ("opening", "987654.321"),
}


assert set(ENTRIES) == set(BAD) == set(entries.KINDS), "every kind needs a case"


def key_of(kind, raw):
    return raw[KEY_FIELD.get(kind, "transaction")]


@pytest.fixture
def prepare(conn):
    """A white card needs the leg of a cross-owner transfer: its case runs on the white-card seed of test_entries."""
    def prepared(kind):
        if kind == "white-card":
            for name in mongo.COLLECTIONS:
                conn.db[name].delete_many({})
            seed_white_card(conn)

    return prepared


@pytest.mark.parametrize("kind", ENTRIES)
def test_what_list_prints_goes_back_into_set(conn, run, write_file, prepare, kind):
    prepare(kind)
    raw, key = ENTRIES[kind], key_of(kind, ENTRIES[kind])
    done(run("set", kind, write_file(raw)))

    def listed():
        return [e for e in json_lines(done(run("list", kind))) if key_of(kind, e) == key]

    found = listed()
    assert len(found) == 1
    again = {name: value for name, value in found[0].items() if name != "created_by"}
    done(run("set", kind, write_file(again, "again.json")))
    assert listed() == found
    assert_results_are_a_fresh_build(conn)


@pytest.mark.parametrize("kind", ENTRIES)
def test_set_then_undo_gives_back_the_source_collections(conn, run, write_file, prepare, kind):
    prepare(kind)
    before = sources(conn)
    done(run("set", kind, write_file(ENTRIES[kind])))
    assert sources(conn) != before
    done(run("undo", "1"))
    assert sources(conn) == before
    assert_results_are_a_fresh_build(conn)


@pytest.mark.parametrize("kind", ENTRIES)
def test_a_bad_input_names_its_field_and_writes_nothing(conn, run, write_file, prepare, kind):
    prepare(kind)
    field, value = BAD[kind]
    path = write_file({**ENTRIES[kind], field: value})
    before = everything(conn)
    refused(conn, run("set", kind, path), field, before=before)


@pytest.mark.parametrize(("changes", "drop", "field"), [
    ({"colour": "red"}, None, "colour"), ({}, "category", "category"),
], ids=["unknown-field", "missing-field"])
def test_an_unknown_and_a_missing_field(conn, run, write_file, changes, drop, field):
    raw = {k: v for k, v in (ENTRIES["manual"] | changes).items() if k != drop}
    before = everything(conn)
    refused(conn, run("set", "manual", write_file(raw)), field, before=before)


# ---------------------------------------------------------------- list and log


def test_list_is_utf8_json_in_a_stable_order_without_touching_anything(conn, run, write_file):
    done(run("set", "manual", write_file(ENTRIES["manual"])))
    done(run("set", "manual", write_file(ENTRIES["manual"] | {"key": "a0"}, "a.json")))
    before = everything(conn)
    first = done(run("list", "manual"))
    assert "Кава ☕" in first
    assert json_lines(first) == entries.listing(conn, "manual")
    assert [e["key"] for e in json_lines(first)] == ["a0", "m1"]
    assert done(run("list", "manual")) == first
    assert everything(conn) == before


def test_list_of_nothing_prints_nothing(conn, run, write_file):
    assert done(run("list", "debt")) == ""
    done(run("set", "debt", write_file(ENTRIES["debt"])))
    assert [e["transaction"] for e in json_lines(done(run("list", "debt")))] == ["e2"]


def test_log_is_newest_first_and_says_what_each_change_did(conn, run, write_file):
    person = ENTRIES["person"]
    done(run("set", "person", write_file(person)))
    done(run("set", "person", write_file(person | {"note": "later"})))
    done(run("remove", "person", "Bob"))
    before = everything(conn)
    found = json_lines(done(run("log")))
    assert [(c["number"], c["kind"], c["key"], c["change"]) for c in found] == [
        (3, "person", "Bob", "removed"), (2, "person", "Bob", "changed"), (1, "person", "Bob", "added")]
    assert [datetime.fromisoformat(c["time"]).replace(tzinfo=None) for c in found] == [
        c.created_at.replace(tzinfo=None) for c in entries.log(conn)]
    assert everything(conn) == before


# ---------------------------------------------------------------- the short result and the dry run


def assert_short_result(out, number, kind, key, ledger):
    assert 0 < len(out.splitlines()) <= 3, out
    for word in (number, kind, key, ledger.entries, *ledger.months):
        assert says_word(out, word), (word, out)
    assert not re.search(r"(?i)nothing.*written|not written", out), out


def test_set_remove_and_undo_say_number_kind_key_and_what_the_rebuild_changed(conn, run, write_file):
    for n in range(6):  # the log numbers below are then no count of ledger entries
        done(run("set", "person", write_file({"name": "Zed", "opening_balance": f"{n}.00"})))
    split = ENTRIES["split"]
    steps = (
        (7, lambda: entries.to_set(conn, "split", split), ("set", "split", write_file(split, "split.json"))),
        (8, lambda: entries.to_remove(conn, "split", "e1"), ("remove", "split", "e1")),
        (9, lambda: entries.to_undo(conn, 8), ("undo", "8")),
    )
    for number, propose, argv in steps:
        ledger = preview(conn, propose(), today=TODAY)
        assert ledger.entries > 0 and ledger.months
        assert_short_result(done(run(*argv)), number, "split", "e1", ledger)


@pytest.mark.parametrize("action", ["set", "remove", "undo"])
def test_a_dry_run_prints_the_preview_and_writes_nothing(conn, run, write_file, action):
    split = ENTRIES["split"]
    if action != "set":
        done(run("set", "split", write_file(split)))
        assert conn.db.rulings.find_one({"_id": "split:e1:1"}) is not None, "not stored"
    argv, propose = {
        "set": (("set", "split", write_file(split, "s.json")), lambda: entries.to_set(conn, "split", split)),
        "remove": (("remove", "split", "e1"), lambda: entries.to_remove(conn, "split", "e1")),
        "undo": (("undo", "1"), lambda: entries.to_undo(conn, 1)),
    }[action]
    ledger = preview(conn, propose(), today=TODAY)
    before = everything(conn)

    out = done(run(*argv, "--dry-run"))

    assert re.search(r"(?i)nothing.*written|not written", out), out
    for word in ("split", "e1", ledger.entries, *ledger.months):
        assert says_word(out, word), (word, out)
    assert everything(conn) == before


@pytest.mark.parametrize("action", ["set", "remove", "undo"])
def test_the_help_says_a_dry_run_can_pass_where_the_real_run_is_refused(run, action):
    code, out, _ = run(action, "--help", db=False)
    text = " ".join(out.split()).lower()
    assert code == 0
    for word in ("--dry-run", "store", "check", "refused"):
        assert word in text, text


def test_set_reads_stdin_for_a_dash(conn, run):
    done(run("set", "person", "-", stdin=json.dumps(ENTRIES["person"]).encode()))
    assert conn.db.accounts.find_one({"_id": "Bob"}) is not None


def test_the_database_url_may_come_from_the_environment(run, url, monkeypatch):
    monkeypatch.delenv("MONEYFLOW_DATABASE_URL", raising=False)
    code, out, err = run("log", db=False)
    assert (code, out) == (2, "")
    assert "--db or MONEYFLOW_DATABASE_URL is required" in err
    monkeypatch.setenv("MONEYFLOW_DATABASE_URL", url)
    assert [c["id"] for c in json_lines(done(run("list", "owner", db=False)))] == ["o", "p"]


# ---------------------------------------------------------------- refusals


@pytest.mark.parametrize(("argv", "word"), [
    (("remove", "person", "nobody"), "nobody"),
    (("remove", "account", "extra"), "transactions"),
    (("undo", "99"), "99"),
], ids=["remove-unknown", "remove-used-account", "undo-unknown"])
def test_an_entry_refusal(conn, run, argv, word):
    before = everything(conn)
    refused(conn, run(*argv), word, before=before)


def test_a_build_refusal(conn, run, write_file):
    done(run("set", "account", write_file(cash_account())))
    second = write_file(cash_account() | {"id": "wallet2"}, "second.json")
    before = everything(conn)
    refused(conn, run("set", "account", second), "more than one cash account", before=before)


def test_a_store_refusal(conn, run, write_file, monkeypatch):
    def refuse(*args, **kwargs):
        raise StoreRefused("refused_by_test")

    monkeypatch.setattr(mongo, "check_inputs", refuse)
    path = write_file(ENTRIES["person"])
    before = everything(conn)
    refused(conn, run("set", "person", path), "refused_by_test", before=before)


@pytest.mark.parametrize("dry", [(), ("--dry-run",)], ids=["real", "dry"])
def test_no_rate_from_nbu(conn, run, write_file, dry):
    done(run("set", "account", write_file(an_account("usd", currency="USD"))))
    path = write_file(ENTRIES["manual"] | {"account": "usd", "description": "SECRETTEXT"}, "usd.json")
    before = everything(conn)
    refused(conn, run("set", "manual", path, *dry), "2026-02-10", before=before)


@pytest.mark.parametrize("dry", [(), ("--dry-run",)], ids=["real", "dry"])
def test_busy(conn, run, write_file, monkeypatch, dry):
    real = core_build.build

    def someone_else_saves_first(inputs):
        move_the_version(conn)
        return real(inputs)

    path = write_file(ENTRIES["person"])
    monkeypatch.setattr(core_build, "build", someone_else_saves_first)
    before = {name: docs for name, docs in everything(conn).items() if name != "build_state"}
    code, out, err = run("set", "person", path, *dry)
    assert (code, out, err) == (1, "", "another change is being saved, try again\n")
    assert {name: docs for name, docs in everything(conn).items() if name != "build_state"} == before


@pytest.mark.parametrize("content", [
    b'{"name": "SECRETTEXT", "opening_balance": "987654.00",}',
    b"987654 SECRETTEXT",
    b"",
    b'{"name": "\xff\xfeSECRETTEXT", "opening_balance": "987654.00"}',
], ids=["broken-json", "not-json", "empty", "not-utf-8"])
@pytest.mark.parametrize("source", ["file", "stdin"])
def test_input_that_cannot_be_read_is_not_echoed(conn, run, write_file, content, source):
    path = write_file(content) if source == "file" else "-"
    before = everything(conn)
    refused(conn, run("set", "person", path, stdin=content if source == "stdin" else None), before=before)


@pytest.mark.parametrize("what", ["missing", "a-directory", "no-permission"])
def test_a_file_that_cannot_be_opened(conn, run, write_file, tmp_path, what):
    if what == "no-permission" and os.geteuid() == 0:
        pytest.skip("root reads any file")
    path = {"missing": tmp_path / "nothing.json", "a-directory": tmp_path}.get(what)
    if path is None:
        path = Path(write_file(ENTRIES["person"]))
        path.chmod(0)
    before = everything(conn)
    refused(conn, run("set", "person", str(path)), before=before)


@pytest.mark.parametrize("argv", [
    (),
    ("rename", "person"),
    ("list",),
    ("list", "nothing"),
    ("set", "nothing", "-"),
    ("set", "person"),
    ("set",),
    ("remove", "person"),
    ("remove", "nothing", "x"),
    ("undo",),
    ("undo", "one"),
    ("undo", "1.5"),
    ("list", "person", "--dry-run"),
    ("log", "--dry-run"),
    ("log", "extra"),
], ids=lambda argv: " ".join(argv) or "no-action")
def test_a_wrong_command_line_is_a_usage_error(conn, run, argv):
    before = everything(conn)
    code, out, err = run(*argv)
    assert (code, out) == (2, ""), (code, out, err)
    assert "usage:" in err and "Traceback" not in err
    assert everything(conn) == before


# ---------------------------------------------------------------- real processes


def process(url, *argv, stdin: bytes = b""):
    found = subprocess.run(
        [sys.executable, "-m", "moneyflow", "entries", *argv, "--db", url], input=stdin, capture_output=True,
        cwd=ROOT, timeout=60)
    out, err = found.stdout.decode(), found.stderr.decode()
    assert MARK not in out + err and "Traceback" not in err, err
    return found.returncode, out, err


def test_a_process_sets_from_stdin_and_lists(conn, url):
    code, out, err = process(url, "set", "manual", "-", stdin=json.dumps(ENTRIES["manual"]).encode())
    assert (code, err) == (0, ""), (code, out, err)
    assert says_word(out, "m1"), out
    code, out, err = process(url, "list", "manual")
    assert (code, err) == (0, "")
    assert [(e["key"], e["description"]) for e in json_lines(out)] == [("m1", "Кава ☕")]


@pytest.mark.parametrize("content", [b'{"amount": 987654,', b"\xff\xfe987654"], ids=["broken-json", "not-utf-8"])
def test_a_process_refuses_bad_stdin_with_one_line(conn, url, content):
    before = everything(conn)
    refused(conn, process(url, "set", "person", "-", stdin=content), before=before)
