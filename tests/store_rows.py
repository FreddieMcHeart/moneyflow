"""Raw rows in and out of either backend, for tests that must plant or read what the store API cannot."""

from psycopg.types.json import Jsonb

from moneyflow.storage import mongo


def insert_row(conn, table: str, row: dict) -> None:
    """One row written around the store API, with no refusals: how an operator row gets planted."""
    if isinstance(conn, mongo.MongoStore):
        conn.db[table].insert_one(mongo._to_document(table, row))
        return
    columns = ", ".join(row)
    marks = ", ".join(["%s"] * len(row))
    values = [Jsonb(v) if isinstance(v, dict) else v for v in row.values()]
    conn.execute(f"insert into {table} ({columns}) values ({marks})", values)  # type: ignore[arg-type]


def read_rows(conn, table: str) -> list[dict]:
    """Every row of a table as a dict of columns, ordered by primary key."""
    key = mongo._primary_key(table)
    if isinstance(conn, mongo.MongoStore):
        rows = [mongo._from_document(table, doc) for doc in conn.db[table].find()]
        return sorted(rows, key=lambda r: r[key])
    return [dict(r) for r in conn.execute(f"select * from {table} order by {key}").fetchall()]  # type: ignore[arg-type]
