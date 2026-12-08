"""Raw rows in and out of the store, for tests that must plant or read what the store API cannot."""

from moneyflow.storage import mongo


def insert_row(conn, table: str, row: dict) -> None:
    """One row written around the store API, with no refusals: how an operator row gets planted."""
    conn.db[table].insert_one(mongo._to_document(table, row))


def read_rows(conn, table: str) -> list[dict]:
    """Every row of a table as a dict of columns, ordered by primary key."""
    key = mongo._primary_key(table)
    rows = [mongo._from_document(table, doc) for doc in conn.db[table].find()]
    return sorted(rows, key=lambda r: r[key])
