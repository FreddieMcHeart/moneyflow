"""The rebuild a tool runs after it wrote a build input, so the stored results do not stay behind."""

import sys
from datetime import date

from moneyflow.core.model import BuildRefused
from moneyflow.services.change import Busy
from moneyflow.services.rebuild import rebuild
from moneyflow.storage import store
from moneyflow.storage.mongo_checks import StoreRefused


def rebuild_or_exit(conn: store.Connection, tool: str) -> None:
    """Exit 1 with the reason when the build is refused or cannot be saved; what the tool wrote stays."""
    try:
        rebuild(conn, today=date.today())
    except (BuildRefused, StoreRefused, Busy) as refusal:
        print(f"{tool}: written, but the ledger was not rebuilt: {refusal}", file=sys.stderr)
        raise SystemExit(1) from None
