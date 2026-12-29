from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal

import pytest
from bson.decimal128 import Decimal128

from moneyflow.__main__ import main
from moneyflow.core import build as core_build
from moneyflow.core.model import BuildRefused
from moneyflow.services.change import Busy
from moneyflow.services.rebuild import rebuild
from moneyflow.storage import mongo, store
from moneyflow.storage.mongo_checks import StoreRefused
from tests.conftest import after_an_index_drop, wait_for_indexes
from tests.core._builders import TODAY, account, attribute_ruling, owner, rule, tx
from tests.seed_ledger import seed_ledger
from tests.services.test_change import dump, move_the_version, seed
from tests.settings_helpers import in_currency, put_settings
from tests.store_rows import insert_row

_BAD_RULING = {
    "id": "bad", "transaction_id": "t1", "kind": "category", "payload": {"category": "nope"}, "created_by": "operator",
    "created_at": datetime(2026, 1, 1)}


def _seed(store_conn, rulings=()):
    store.replace_imported(
        store_conn,
        owners=(owner(),),
        accounts=(account(),),
        transactions=(tx("t1", description="cafe"), tx("t2", description="other")),
        rules=(replace(rule("r1", 10, 0, "food", None, description_contains="cafe"), created_by="import"),),
        rulings=rulings,
        categories=("food",), fx_rates=(), category_colours={})


def test_rebuild_saves_ledger(store_conn):
    _seed(store_conn)
    ledger = rebuild(store_conn, today=TODAY)
    assert store.load_ledger(store_conn) == ledger
    assert sorted((e.transaction_id, e.status) for e in ledger) == [("t1", "kept"), ("t2", "unresolved")]


def test_refusal_saves_nothing(store_conn):
    _seed(store_conn)
    prior = rebuild(store_conn, today=TODAY)
    insert_row(store_conn, "rulings", {**_BAD_RULING, "transaction_id": "t1"})
    with pytest.raises(BuildRefused):
        rebuild(store_conn, today=TODAY)
    assert store.load_ledger(store_conn) == prior
    assert prior


def test_cli_exit_1_on_refusal(mongo_conn, mongo_db_url, capsys):
    _seed(mongo_conn)
    prior = rebuild(mongo_conn, today=TODAY)
    assert prior
    insert_row(mongo_conn, "rulings", {**_BAD_RULING, "id": "bad"})
    assert main(["rebuild", "--db", mongo_db_url]) == 1
    err = capsys.readouterr().err
    assert "unknown category nope" in err and "t1" in err
    assert store.load_ledger(mongo_conn) == prior


def test_cli_exit_1_on_broken_rule_value(mongo_conn, mongo_db_url, capsys):
    store.replace_imported(
        mongo_conn, owners=(owner(),), accounts=(account(),), transactions=(tx("t1"),),
        rules=(replace(rule("r1", 10, 0, "food", None, amount_lt="abc"), created_by="import"),),
        rulings=(), categories=("food",), fx_rates=(), category_colours={})
    assert main(["rebuild", "--db", mongo_db_url]) == 1
    err = capsys.readouterr().err
    assert err.startswith("refused: rule r1") and "Traceback" not in err


def test_cli_prints_counts(mongo_conn, mongo_db_url, capsys):
    _seed(mongo_conn)
    assert main(["rebuild", "--db", mongo_db_url]) == 0
    assert capsys.readouterr().out.strip() == "kept 1, unresolved 1, excluded 0"


def test_rebuild_passes_today(store_conn, monkeypatch):
    _seed(store_conn)
    seen = []
    real = store.load_inputs

    def spy(c, *, today):
        seen.append(today)
        return real(c, today=today)

    monkeypatch.setattr(store, "load_inputs", spy)
    rebuild(store_conn, today=date(2030, 5, 17))
    assert seen == [date(2030, 5, 17)]


def test_rebuild_requires_today(store_conn):
    _seed(store_conn)
    with pytest.raises(TypeError):
        rebuild(store_conn)  # type: ignore[call-arg]


def test_cli_passes_the_clock_to_rebuild(mongo_conn, mongo_db_url, monkeypatch):
    _seed(mongo_conn)
    seen = []
    monkeypatch.setattr("moneyflow.__main__.rebuild", lambda c, *, today: seen.append(today) or ())
    assert main(["rebuild", "--db", mongo_db_url]) == 0
    assert seen == [date.today()]


NOW = date(2026, 2, 10)


# --- month_summaries: written with the ledger, same transaction, values from core.reports ---

def _seed_cycle(store_conn):
    """Two attributed salaries and one expense each: cycle 2026-01 closed (has days), 2026-02 open, UAH only."""
    store.replace_imported(
        store_conn, owners=(owner(),), accounts=(account("inc", role="income"), account()),
        transactions=(tx("pay", account_id="inc", amount="1000.00", direction="income", day=1),
                      tx("t2", description="bus", day=5),
                      tx("pay2", account_id="inc", amount="2000.00", direction="income", day=1, month=2),
                      tx("t3", description="bus", day=5, month=2, amount="30.00")),
        rules=(replace(rule("r1", 10, 0, "Cafe", None, description_contains="bus"), created_by="import"),),
        rulings=(attribute_ruling("pay", "2026-01"), attribute_ruling("pay2", "2026-02")), categories=("Cafe", "Income"), fx_rates=(), category_colours={})


def _core_summaries(store_conn, today):
    from moneyflow.core.cycles import build_cycles
    from moneyflow.core.reports import month_summaries

    inputs = store.load_inputs(store_conn, today=today)
    ledger = store.load_ledger(store_conn)
    return month_summaries(ledger, build_cycles(list(ledger), inputs), inputs)


def _stored(store_conn):
    if isinstance(store_conn, mongo.MongoStore):
        docs = sorted(store_conn.db.month_summaries.find(), key=lambda d: (d["budget_month"], d["currency"]))
        money = ("income", "total_actual")
        day = ("cycle_start", "cycle_end")
        return [{k: mongo._decimal(v) if k in money else mongo._date(v) if k in day else v
                 for k, v in d.items() if k != "_id"} for d in docs]
    return store_conn.execute("select * from month_summaries order by budget_month, currency").fetchall()


def test_rebuild_writes_one_row_per_month_and_currency_equal_to_core(store_conn):
    _seed_cycle(store_conn)
    rebuild(store_conn, today=NOW)
    expected = []
    for s in _core_summaries(store_conn, NOW):
        for currency in sorted(set(s.income) | set(s.total_actual)):
            expected.append((s.budget_month, currency, s.income.get(currency, Decimal(0)),
                             s.total_actual.get(currency, Decimal(0)), s.cycle_start, s.cycle_end))
    assert expected
    got = [(r["budget_month"], r["currency"], r["income"], r["total_actual"], r["cycle_start"], r["cycle_end"])
           for r in _stored(store_conn)]
    assert got == expected
    assert [(r["budget_month"], r["currency"]) for r in _stored(store_conn)] == [("2026-01", "UAH"), ("2026-02", "UAH")]
    first = _stored(store_conn)[0]
    assert (first["income"], first["total_actual"]) == (Decimal("1000.00"), Decimal("-10.00"))

def test_rebuild_replaces_summaries(store_conn):
    _seed_cycle(store_conn)
    ledger = rebuild(store_conn, today=NOW)
    seed_ledger(store_conn, ledger, summaries=())  # the stored summaries are gone
    assert not _stored(store_conn)
    rebuild(store_conn, today=NOW)
    assert _stored(store_conn)[0]["income"] == Decimal("1000.00")


def test_refusal_leaves_both_tables_as_they_were(store_conn):
    _seed_cycle(store_conn)
    rebuild(store_conn, today=NOW)
    before_summaries, before_ledger = _stored(store_conn), store.load_ledger(store_conn)
    assert before_summaries and before_ledger
    insert_row(store_conn, "rulings", {**_BAD_RULING, "transaction_id": "t2"})
    with pytest.raises(BuildRefused):
        rebuild(store_conn, today=date(2026, 2, 20))
    assert _stored(store_conn) == before_summaries
    assert store.load_ledger(store_conn) == before_ledger


def test_a_refused_summary_leaves_the_ledger_as_it_was(store_conn):
    """The ledger and the summaries are checked together before the save: a bad summary row refuses both."""
    _seed_cycle(store_conn)
    ledger = rebuild(store_conn, today=NOW)
    stored_ledger, old = store.load_ledger(store_conn), _stored(store_conn)
    one = _core_summaries(store_conn, NOW)[0]
    duplicated = (one, one)  # same (budget_month, currency) twice: the primary key refuses the second
    new_ledger = tuple(e for e in ledger if e.transaction_id != "t2")
    with pytest.raises(StoreRefused) as refusal:
        seed_ledger(store_conn, new_ledger, summaries=duplicated)
    assert refusal.value.constraint == "month_summaries_pkey"
    assert store.load_ledger(store_conn) == stored_ledger
    assert _stored(store_conn) == old


def test_stored_summary_equals_the_on_demand_query_for_the_same_today(mongo_conn):
    from moneyflow.services import queries

    _seed_cycle(mongo_conn)
    today = date(2026, 2, 20)
    rebuild(mongo_conn, today=today)
    rows = _stored(mongo_conn)
    assert rows
    for r in rows:
        s = queries.month_summary(mongo_conn, r["budget_month"], today=today)
        assert (r["income"], r["total_actual"]) == (s.income[r["currency"]], s.total_actual.get(r["currency"], Decimal(0)))
        assert (r["cycle_start"], r["cycle_end"]) == (s.cycle_start, s.cycle_end)


def test_cli_reads_the_url_from_the_environment(mongo_conn, mongo_db_url, monkeypatch, capsys):
    _seed(mongo_conn)
    monkeypatch.setenv("MONEYFLOW_DATABASE_URL", mongo_db_url)
    assert main(["rebuild"]) == 0
    assert capsys.readouterr().out.strip() == "kept 1, unresolved 1, excluded 0"


def test_cli_without_db_and_without_the_variable_exits_with_the_message(monkeypatch, capsys):
    monkeypatch.delenv("MONEYFLOW_DATABASE_URL", raising=False)
    with pytest.raises(SystemExit):
        main(["rebuild"])
    assert "--db or MONEYFLOW_DATABASE_URL is required" in capsys.readouterr().err


def test_main_migrate_creates_the_mongo_indexes(mongo_db_url):
    with mongo.connect(mongo_db_url) as store_:
        for name in store_.db.transactions.index_information():
            if name != "_id_":
                store_.db.transactions.drop_index(name)
        assert after_an_index_drop(lambda: main(["migrate", "--db", mongo_db_url])) == 0
        assert "transactions_date_idx" in wait_for_indexes(store_.db.transactions, {"transactions_date_idx"})


def test_rebuild_is_busy_after_five_moved_versions(store_conn, monkeypatch):
    _seed(store_conn)
    real, loads = store.load_inputs, []

    def moving(conn, *, today):
        inputs = real(conn, today=today)
        loads.append(1)
        conn.db.build_state.update_one({"_id": "ledger"}, {"$inc": {"version": 1}}, upsert=True)
        return inputs

    monkeypatch.setattr(store, "load_inputs", moving)
    raised = None
    try:
        rebuild(store_conn, today=TODAY)
    except Exception as error:
        raised = error
    assert isinstance(raised, Busy), f"raised {raised!r}"
    assert len(loads) == 5
    assert store_conn.db.ledger_entries.count_documents({}) == 0


def test_cli_exit_1_when_busy(mongo_db_url, monkeypatch, capsys):
    def busy(conn, *, today):
        raise Busy

    monkeypatch.setattr("moneyflow.__main__.rebuild", busy)
    try:
        code = main(["rebuild", "--db", mongo_db_url])
    except Busy:
        code = "Busy escaped"
    assert code == 1
    assert capsys.readouterr().err.strip() == "another change is being saved, try again"


# --- check: the stored results against the source data ---

def _check(url, capsys) -> tuple[int, str, str]:
    code = main(["check", "--db", url])
    out, err = capsys.readouterr()
    return code, out, err


def _report(**lines: tuple[str, ...]) -> str:
    """The whole output when only the collections named differ: `lines` are the document lines of each."""
    out = []
    for name in store.RESULTS:
        docs = lines.get(name, ())
        counts = [sum(line.startswith(f"  {kind} ") for line in docs) for kind in ("missing", "extra")]
        out.append(f"{name}: missing {counts[0]}, extra {counts[1]}, different {len(docs) - sum(counts)}")
        out.extend(docs)
    return "\n".join(out) + "\n"


def test_cli_check_of_a_clean_database(mongo_conn, mongo_db_url, capsys):
    seed(mongo_conn)
    assert _check(mongo_db_url, capsys) == (0, _report(), "")


@pytest.mark.parametrize(("collection", "doc_id", "field", "value"), [
    ("ledger_entries", "t05|0", "amount", Decimal128("-987654.32")),
    ("month_summaries", "2026-02|UAH", "income", Decimal128("987654.32")),
    ("month_totals", "2026-02", "cells", [{"spent": Decimal128("-987654.32")}]),
    ("account_totals", "alice", "moved", Decimal128("987654.32")),
])
def test_cli_check_names_the_document_and_the_field_and_no_value(
    mongo_conn, mongo_db_url, capsys, collection, doc_id, field, value,
):
    seed(mongo_conn)
    changed = mongo_conn.db[collection].update_one({"_id": doc_id}, {"$set": {field: value}})
    assert changed.modified_count == 1
    code, out, err = _check(mongo_db_url, capsys)
    assert (code, out, err) == (1, _report(**{collection: (f"  {doc_id}: {field}",)}), "")
    assert "987654" not in out


def test_cli_check_lists_a_missing_and_an_extra_document(mongo_conn, mongo_db_url, capsys):
    seed(mongo_conn)
    doc = mongo_conn.db.ledger_entries.find_one({"_id": "t05|0"})
    mongo_conn.db.ledger_entries.delete_one({"_id": "t05|0"})
    mongo_conn.db.ledger_entries.insert_one(doc | {"_id": "ghost|0"})
    before, version = dump(mongo_conn), store.load_version(mongo_conn)
    assert _check(mongo_db_url, capsys) == (
        1, _report(ledger_entries=("  missing t05|0", "  extra ghost|0")), "")
    assert (dump(mongo_conn), store.load_version(mongo_conn)) == (before, version)


def test_cli_check_of_a_refused_build_prints_what_rebuild_prints(mongo_conn, mongo_db_url, capsys):
    _seed(mongo_conn)
    insert_row(mongo_conn, "rulings", {**_BAD_RULING, "id": "bad"})
    assert main(["rebuild", "--db", mongo_db_url]) == 1
    refusal = capsys.readouterr().err
    assert _check(mongo_db_url, capsys) == (1, "", refusal)


def test_cli_check_of_a_version_that_always_moves_is_busy(mongo_conn, mongo_db_url, monkeypatch, capsys):
    seed(mongo_conn)
    real = core_build.build

    def moving(inputs):
        move_the_version(mongo_conn)
        return real(inputs)

    monkeypatch.setattr(core_build, "build", moving)
    try:
        result = _check(mongo_db_url, capsys)
    except Busy:
        result = "Busy escaped"
    assert result == (1, "", "another change is being saved, try again\n")


# ---------------------------------------------------------------- settings (MF-50/T3)

def test_rebuild_leaves_the_settings_document_as_it_was(store_conn):
    seed(store_conn)
    put_settings(store_conn, in_currency("UAH", step="0.01"))
    before = store_conn.db.build_state.find_one({"_id": "settings"})
    assert before is not None
    rebuild(store_conn, today=TODAY)
    assert store_conn.db.build_state.find_one({"_id": "settings"}) == before
