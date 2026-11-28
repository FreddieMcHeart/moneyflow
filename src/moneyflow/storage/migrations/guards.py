"""Downgrade guard shared by the old migrations: refuse while a table they drop holds operator rows."""

from alembic import op


def refuse_while_rows(revision: str, tables: tuple[str, ...], then: list[str] = ()) -> None:
    """Raise if any of `tables` holds rows; otherwise run the statements of `then`."""
    bind = op.get_bind()
    parts = []
    for table in tables:
        count = bind.exec_driver_sql(f"select count(*) from {table}").scalar()
        if count:
            parts.append(f"{count} row(s) in {table}")
    if parts:
        raise RuntimeError(
            f"downgrade {revision}: {', '.join(parts)}; remove them first (they are operator inputs, not derived data)"
        )
    for statement in then:
        op.execute(statement)
