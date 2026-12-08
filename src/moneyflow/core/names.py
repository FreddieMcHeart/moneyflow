"""Category and subcategory names the operator changed in the app, and how an import applies them (MF-18).

STUB: the shapes and names of spec section 6.1 with no behaviour yet.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal, NamedTuple

from moneyflow.core import credit
from moneyflow.core.kinds import debt
from moneyflow.core.model import PlanLine, Rule, Ruling

FIXED_CATEGORIES = frozenset({credit.CATEGORY, debt.CATEGORY})


@dataclass(frozen=True)
class NameChange:
    seq: int
    category: str
    subcategory: str | None
    new_category: str | None
    new_subcategory: str | None


class BadName(Exception):
    pass


class NoSuchName(Exception):
    def __init__(self, kind: Literal["category", "subcategory"]) -> None:
        super().__init__(f"no such {kind}")
        self.kind = kind


class NameTaken(Exception):
    pass


class NamedInCode(Exception):
    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


class InUse(Exception):
    def __init__(self, counts: dict[str, int]) -> None:
        super().__init__("in use")
        self.counts = counts

    @property
    def detail(self) -> str:
        return ""


class Translated(NamedTuple):
    categories: frozenset[str]
    category_colours: dict[str, str]
    rules: tuple[Rule, ...]
    rulings: tuple[Ruling, ...]
    plan_lines: list[PlanLine] | None
    applied: tuple[tuple[NameChange, int], ...]


def clean_name(raw: object) -> str:
    return str(raw)


def apply_changes(
    changes: Sequence[NameChange],
    *,
    categories: frozenset[str],
    category_colours: Mapping[str, str],
    rules: tuple[Rule, ...],
    rulings: tuple[Ruling, ...],
    plan_lines: list[PlanLine] | None,
) -> Translated:
    return Translated(categories, dict(category_colours), rules, rulings, plan_lines, ())
