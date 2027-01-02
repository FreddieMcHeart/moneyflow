"""The codes of the refusals under /api (MF-58 spec, section 4)."""

_NO_PARAMS = (
    "bad_request", "not_found", "no_such_category", "no_such_subcategory", "no_such_transaction", "no_such_transfer",
    "no_such_cash_edit", "no_such_person", "no_such_month", "no_people_here", "no_open_month", "month_closed",
    "only_open_month", "category_not_listed", "subcategory_not_listed", "no_plan_line", "reason_length",
    "no_app_ruling", "not_categorizable", "is_counted", "salary_no_month", "month_not_offered", "not_a_salary",
    "salary_split", "salary_only_month", "entry_refused", "store_unavailable", "internal", "wrong_host", "other_site",
    "sign_in", "sign_in_unchecked", "no_access", "owners_only", "bad_address", "last_owner", "name_rule", "name_taken",
    "name_fixed", "name_debt_person", "cannot_leave_out", "cash_no_difference", "cash_spending_needs_less",
    "cash_income_needs_more", "cash_needs_category", "date_after_today", "busy", "is_copy", "not_held", "load_going",
    "sides_differ", "no_second_side", "second_side_late", "debt_over", "not_in_a_month", "other", "no_cash_account",
    "old_results",
)

# code to the names of its params
CODES: dict[str, tuple[str, ...]] = {
    **dict.fromkeys(_NO_PARAMS, ()),
    "name_investment": ("name",),
    "name_in_use": ("ledger_rows", "plan_lines", "rules", "rulings", "subcategories", "cash_edits"),
    "already_not_counted": ("reason",),
    "is_income_of_month": ("month",),
    "has_entry": ("kind",),
    "cash_moved": ("now",),
    "cash_bad_category": ("name",),
    "cash_unknown_category": ("name",),
    "cash_unknown_subcategory": ("name",),
    "unknown_account": ("account",),
    "no_rate": ("day",),
    "month_order": ("month", "start", "before", "first"),
    "movement_exists": ("account", "other", "amount", "currency", "date"),
    "not_enough_held": ("account", "held", "amount", "currency"),
    "books_refused": ("transaction",),
}


def body(code: str, detail: object, **params: object) -> dict:
    """The body of a refusal; `params` are exactly the ones the code has."""
    names = CODES.get(code)
    if names is None:
        raise ValueError(f"unknown code {code}")
    if set(params) != set(names):
        raise ValueError(f"{code} takes the params {names}")
    return {"detail": detail, "code": code} | ({"params": params} if params else {})
