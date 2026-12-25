"""The app's own log lines: one JSON line on stdout, never a message or a value."""

import json
from pathlib import Path
from traceback import walk_tb
from types import FrameType


def line(severity: str, **fields: object) -> None:
    """Write one JSON line with `severity` and `fields` to stdout and flush it."""
    print(json.dumps({"severity": severity, **fields}), flush=True)


def _step(frame: FrameType, number: int) -> str:
    """`file:line`, the file from its package's directory, so that no path of the machine is written."""
    spec = frame.f_globals.get("__spec__")
    package = spec.name.partition(".")[0] if spec else None
    *folders, name = Path(frame.f_code.co_filename).parts
    if package in folders:
        # the last one: the checkout itself can have the package's name
        start = max(i for i, folder in enumerate(folders) if folder == package)
        name = "/".join([*folders[start:], name])
    return f"{name}:{number}"


def error_fields(exc: BaseException) -> dict:
    """The class of the error and the file and line of each step, without its message."""
    return {"error": type(exc).__name__, "at": [_step(*step) for step in walk_tb(exc.__traceback__)]}
