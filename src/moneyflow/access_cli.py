"""The `access list` and `access set` commands; the work is in storage/access.py."""

import argparse

from moneyflow.core.access import ROLES, address
from moneyflow.storage import store


def add_parsers(commands, default_db: str | None) -> None:
    access = commands.add_parser("access", help="print or set the roles of people")
    actions = access.add_subparsers(dest="action", required=True)
    actions.add_parser("list", help="print the stored roles").add_argument("--db", default=default_db)
    setting = actions.add_parser("set", help="give a person a role")
    setting.add_argument("email", metavar="EMAIL")
    setting.add_argument("role", choices=ROLES)
    setting.add_argument("--db", default=default_db)


def run(conn: store.Connection, args: argparse.Namespace) -> int:
    """0 done; a refusal is raised."""
    if args.action == "list":
        roles = store.load_access(conn)
        for email in sorted(roles):
            print(f"{email}: {roles[email]}")
        if not roles:
            print("no roles are stored")
        return 0
    email = address(args.email)
    # no actor: whoever runs the command holds the database itself, and may be naming the first owner
    old = store.set_access(conn, email, args.role, listed=None, actor=None)
    if old == args.role:
        print(f"{email}: {old}, nothing to change")
    else:
        print(f"{email}: {old or 'none'} -> {args.role}")
    return 0
