"""Compare the stored results with a fresh build from the source data, writing nothing."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date

from moneyflow.services.change import builds, unchanged
from moneyflow.storage import store

_ABSENT = object()  # a field one side doesn't have differs from any value, None included


@dataclass(frozen=True)
class Difference:
    """How one result collection differs from the build: ids and field names only, never a value."""

    missing: tuple[str, ...]  # built, not stored
    extra: tuple[str, ...]  # stored, not built
    changed: Mapping[str, tuple[str, ...]]  # id to the names of the fields that differ


def _fields(stored: dict, derived: dict) -> tuple[str, ...]:
    names = stored.keys() | derived.keys()
    return tuple(sorted(n for n in names if stored.get(n, _ABSENT) != derived.get(n, _ABSENT)))


def compare(stored: list[dict], derived: list[dict]) -> Difference:
    """The documents of one collection against the built ones, matched by id, in id order."""
    old, new = {d["_id"]: d for d in stored}, {d["_id"]: d for d in derived}
    changed = {i: _fields(old[i], new[i]) for i in sorted(old.keys() & new.keys()) if old[i] != new[i]}
    return Difference(tuple(sorted(new.keys() - old.keys())), tuple(sorted(old.keys() - new.keys())), changed)


def check(conn: store.Connection, *, today: date) -> dict[str, Difference]:
    """One difference for every collection of the results.

    The collections are read one by one, so a save meanwhile would look like a difference: then it all reads again.
    """
    for built in builds(conn, unchanged, today=today):
        if store.load_version(conn) == built.version:
            return {name: compare(built.stored[name], built.derived[name]) for name in store.RESULTS}
    raise AssertionError("unreachable: builds ends with Busy")
