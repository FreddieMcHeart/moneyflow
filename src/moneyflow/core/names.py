"""Category and subcategory names the operator changed in the app, and how an import applies them (MF-18).

A new name is checked by `clean_name`; a rename or a remove the operator made is stored as a `NameChange`, and an
import replays those over what it reads (`apply_changes`). Pure: no storage here.
"""

import re
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Literal, NamedTuple

from moneyflow.core import credit
from moneyflow.core.cash_edits import INCOME
from moneyflow.core.kinds import debt
from moneyflow.core.model import CodedRefusal, PlanLine, Rule, Ruling
from moneyflow.core.stages import exclude_late

FIXED_CATEGORIES = frozenset({credit.CATEGORY, debt.CATEGORY, exclude_late.CATEGORY, INCOME})


@dataclass(frozen=True)
class NameChange:
    seq: int
    category: str
    subcategory: str | None
    new_category: str | None
    new_subcategory: str | None


# each error of the name edits carries the code and params of its refusal (MF-58)
class BadName(Exception):
    code = "name_rule"
    params: Mapping[str, object] = {}


NAME_RULE = "name must be 1-60 characters, without / or |"
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")
_USE_ORDER = ("ledger rows", "plan lines", "rules", "rulings", "subcategories", "cash edits")


class NoSuchName(Exception):
    def __init__(self, kind: Literal["category", "subcategory"]) -> None:
        super().__init__(f"no such {kind}")
        self.kind = kind
        self.code = f"no_such_{kind}"


class NameTaken(Exception):
    code = "name_taken"
    params: Mapping[str, object] = {}

    def __init__(self, detail: str = "already exists") -> None:
        super().__init__(detail)
        self.detail = detail


class NamedInCode(CodedRefusal):
    pass


class InUse(Exception):
    code = "name_in_use"

    def __init__(self, counts: dict[str, int]) -> None:
        super().__init__("in use")
        self.counts = counts

    @property
    def detail(self) -> str:
        parts = [f"{self.counts[k]} {k}" for k in _USE_ORDER if self.counts.get(k)]
        return "used by: " + ", ".join(parts)

    @property
    def params(self) -> dict[str, int]:
        return {k.replace(" ", "_"): self.counts.get(k, 0) for k in _USE_ORDER}


class Translated(NamedTuple):
    categories: frozenset[str]
    category_colours: dict[str, str]
    rules: tuple[Rule, ...]
    rulings: tuple[Ruling, ...]
    plan_lines: list[PlanLine] | None
    applied: tuple[tuple[NameChange, int], ...]


def clean_name(raw: object) -> str:
    """R1: trimmed, 1-60 characters, no `/`, no `|`, no control character; raises `BadName`."""
    if not isinstance(raw, str):
        raise BadName(NAME_RULE)
    name = raw.strip()
    if not 1 <= len(name) <= 60 or "/" in name or "|" in name or _CONTROL.search(name):
        raise BadName(NAME_RULE)
    return name


def _line_id(line: PlanLine) -> str:
    return f"{line.budget_month}|{line.category}|{line.subcategory}|{line.currency}"


def _is(mapping: Mapping, change: NameChange) -> bool:
    if mapping.get("category") != change.category:
        return False
    return change.subcategory is None or mapping.get("subcategory") == change.subcategory


def apply_changes(
    changes: Sequence[NameChange],
    *,
    categories: frozenset[str],
    category_colours: Mapping[str, str],
    rules: tuple[Rule, ...],
    rulings: tuple[Ruling, ...],
    plan_lines: list[PlanLine] | None,
) -> Translated:
    """Replay the changes in `seq` order over incoming values; the input is never mutated (R9 is checked here)."""
    names = set(categories)
    colours = dict(category_colours)
    rule_list = list(rules)
    ruling_list = list(rulings)
    lines = None if plan_lines is None else list(plan_lines)
    applied: list[tuple[NameChange, int]] = []
    for change in sorted(changes, key=lambda c: c.seq):
        count = _move_category(names, colours, change) if change.subcategory is None else 0
        if change.new_category is not None:
            count += _move_rows(rule_list, ruling_list, lines, change)
        if count:
            applied.append((change, count))
    if lines is not None:
        _refuse_collisions(lines)
    return Translated(frozenset(names), colours, tuple(rule_list), tuple(ruling_list), lines, tuple(applied))


def _move_category(names: set[str], colours: dict[str, str], change: NameChange) -> int:
    """A category-level change: the name and its colour key; returns how many of the two it touched."""
    count = 0
    if change.category in names:
        names.discard(change.category)
        if change.new_category is not None:
            names.add(change.new_category)
        count += 1
    if change.category in colours:
        colour = colours.pop(change.category)
        if change.new_category is not None:
            colours.setdefault(change.new_category, colour)
        count += 1
    return count


def _move_rows(rule_list: list[Rule], ruling_list: list[Ruling], lines: list[PlanLine] | None, change: NameChange) -> int:
    """A rename: rewrite every rule, ruling and plan line on the old name in place; returns how many moved."""
    count = 0
    for i, r in enumerate(rule_list):
        if _is(r.result, change):
            rule_list[i] = replace(r, result=_renamed(r.result, change))
            count += 1
    for i, g in enumerate(ruling_list):
        if _is(g.payload, change):
            ruling_list[i] = replace(g, payload=_renamed(g.payload, change))
            count += 1
    if lines is not None:
        count += _move_plan_lines(lines, change)
    return count


def _move_plan_lines(lines: list[PlanLine], change: NameChange) -> int:
    count = 0
    for i, p in enumerate(lines):
        if _is({"category": p.category, "subcategory": p.subcategory}, change):
            subcategory = change.new_subcategory if change.subcategory is not None else p.subcategory
            moved = replace(p, category=change.new_category, subcategory=subcategory)
            lines[i] = replace(moved, id=_line_id(moved))
            count += 1
    return count


def _refuse_collisions(lines: list[PlanLine]) -> None:
    for line_id, n in Counter(p.id for p in lines).items():
        if n > 1:
            raise ValueError(f"plan lines collide after name changes: {line_id}")


def _renamed(mapping: Mapping, change: NameChange) -> dict:
    sub = {"subcategory": change.new_subcategory} if change.subcategory is not None else {}
    return {**mapping, "category": change.new_category, **sub}
