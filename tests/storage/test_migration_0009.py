"""Migration 0009: categories.colour exists at head, and the downgrade drops it."""

from alembic import command
from alembic.config import Config

from moneyflow.storage import db

_PREVIOUS = "0008_validate_constraints"


def _has_colour(conn):
    row = conn.execute(
        "select count(*) as n from information_schema.columns"
        " where table_name = 'categories' and column_name = 'colour'"
    ).fetchone()
    return row["n"] == 1


def test_downgrade_drops_the_colour_column_and_upgrade_restores_it(db_url, conn):
    assert _has_colour(conn)
    config = Config(str(db._ALEMBIC_INI))
    config.set_main_option("sqlalchemy.url", db_url)
    try:
        command.downgrade(config, _PREVIOUS)
        assert not _has_colour(conn)
    finally:
        db.migrate(db_url)
    assert _has_colour(conn)
