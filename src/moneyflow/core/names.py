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
from moneyflow.core.kinds import debt
from moneyflow.core.model import PlanLine, Rule, Ruling
from moneyflow.core.stages import exclude_late

FIXED_CATEGORIES = frozenset({credit.CATEGORY, debt.CATEGORY, exclude_late.CATEGORY})


@dataclass(frozen=True)
class NameChange:
    seq: int
    category: str
    subcategory: str | None
    new_category: str | None
    new_subcategory: str | None


class BadName(Exception):
    pass


NAME_RULE = "name must be 1-60 characters, without / or |"
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")
_USE_ORDER = ("ledger rows", "plan lines", "rules", "rulings", "subcategories")


class NoSuchName(Exception):
    def __init__(self, kind: Literal["category", "subcategory"]) -> None:
        super().__init__(f"no such {kind}")
        self.kind = kind


class NameTaken(Exception):
    def __init__(self, detail: str = "already exists") -> None:
        super().__init__(detail)
        self.detail = detail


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
        parts = [f"{self.counts[k]} {k}" for k in _USE_ORDER if self.counts.get(k)]
        return "used by: " + ", ".join(parts)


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
        count = 0
        by_pair = change.subcategory is not None
        new_category = change.new_category if change.new_category is not None else change.category
        if not by_pair:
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
        if change.new_category is not None:
            for i, r in enumerate(rule_list):
                if _is(r.result, change):
                    rule_list[i] = replace(r, result={**r.result, "category": new_category, **_sub(change, r.result)})
                    count += 1
            for i, g in enumerate(ruling_list):
                if _is(g.payload, change):
                    ruling_list[i] = replace(g, payload={**g.payload, "category": new_category, **_sub(change, g.payload)})
                    count += 1
            if lines is not None:
                for i, p in enumerate(lines):
                    if _is({"category": p.category, "subcategory": p.subcategory}, change):
                        moved = replace(p, category=new_category, subcategory=change.new_subcategory if by_pair else p.subcategory)
                        lines[i] = replace(moved, id=_line_id(moved))
                        count += 1
        if count:
            applied.append((change, count))
    if lines is not None:
        for line_id, n in Counter(p.id for p in lines).items():
            if n > 1:
                raise ValueError(f"plan lines collide after name changes: {line_id}")
    return Translated(frozenset(names), colours, tuple(rule_list), tuple(ruling_list), lines, tuple(applied))


def _sub(change: NameChange, mapping: Mapping) -> dict:
    return {"subcategory": change.new_subcategory} if change.subcategory is not None else {}
