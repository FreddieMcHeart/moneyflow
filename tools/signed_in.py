"""What the tools do when the cloud database can't be signed in to."""

import sys
from collections.abc import Callable
from functools import wraps

from moneyflow.storage import store


def one_line_sign_in[T](main: Callable[[list[str] | None], T]) -> Callable[[list[str] | None], T]:
    """`main` of a tool, where a failed sign-in is one line on stderr and exit 2."""

    @wraps(main)
    def run(argv: list[str] | None = None) -> T:
        try:
            return main(argv)
        except store.SignInFailed as refusal:
            print(refusal, file=sys.stderr)
            raise SystemExit(2) from None

    return run
