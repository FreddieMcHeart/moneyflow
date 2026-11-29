"""python -m tools.screen_parity [--database-url URL] [--month M] [--compare-url URL]"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

Z = Decimal(0)
_CENTS, _TENTH = Decimal("0.01"), Decimal("0.1")
_VIEWS = ("UAH", "USD", "ALL")


@dataclass(frozen=True)
class Line:
    check: str
    month: str
    view: str
    compared: int
    differ: int
    info: bool = False


def run(conn, today: date, month: str | None = None, cards: dict[str, str] | None = None) -> list[Line]:
    return []


def main(argv: list[str] | None = None) -> int:
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
