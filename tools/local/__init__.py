"""Local environment steps (MongoDB only). Every step takes a runner (`runner(cmd, env=None) -> exit code`), so tests
replace subprocess, the database and the clock. Passwords in a URL are never printed."""

import shutil
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from moneyflow.storage import store

ROOT = Path(__file__).resolve().parents[2]
COMPOSE_FILE = "deploy/compose.yml"
PLACEHOLDER_OLD_REPO = "/path/to/old/repo"

Runner = Callable[..., int]
Which = Callable[[str], str | None]


class Refused(Exception):
    """A precondition failed; the message is the one clear line shown to the operator."""


def mongo_data_dir(root: Path) -> Path:
    """One MongoDB data dir for every checkout, so a worktree never starts an empty DB: the main checkout's
    .local/mongo, always absolute (compose reads a relative path as a named volume). A worktree's .git file points
    at <main>/.git/worktrees/<name>, whose `commondir` file leads back to <main>/.git; a .git file without one (a
    submodule) is its own checkout."""
    root = root.resolve()
    dotgit = root / ".git"
    if dotgit.is_file():
        head, _, rest = dotgit.read_text().partition(":")
        if head.strip() == "gitdir":
            gitdir = (root / rest.strip()).resolve()
            commondir = gitdir / "commondir"
            if commondir.is_file():
                return (gitdir / commondir.read_text().strip()).resolve().parent / ".local" / "mongo"
    return root / ".local" / "mongo"


def detect_compose(runner: Runner, which: Which = shutil.which, override: str | None = None) -> list[str]:
    """`MF_COMPOSE` (for example "podman compose") wins; otherwise `docker compose`, then `podman compose`."""
    if override:
        return override.split()
    for binary in ("docker", "podman"):
        if which(binary) and runner([binary, "compose", "version"]) == 0:
            return [binary, "compose"]
    raise Refused("neither `docker compose` nor `podman compose` is available; install one or set MF_COMPOSE")


def read_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in path.read_text().splitlines():
        if line.strip() and not line.lstrip().startswith("#") and "=" in line:
            key, _, value = line.partition("=")
            values[key.strip()] = value.strip()
    return values


def ensure_env(root: Path) -> bool:
    """Create .env from .env.example. Never overwrites. True if created."""
    target = root / ".env"
    if target.exists():
        return False
    with open(target, "x") as handle:
        handle.write((root / ".env.example").read_text())
    target.chmod(0o600)
    return True


def mask_url(url: str) -> str:
    """The URL with its password replaced by `***`; a URL with no password is returned unchanged."""
    parts = urlsplit(url)
    if parts.password is None:
        return url
    host = parts.netloc.rpartition("@")[2]
    return urlunsplit(parts._replace(netloc=f"{parts.username or ''}:***@{host}"))


def mongo_url(env: dict[str, str], *, mask: bool = False) -> str:
    """`MF_MONGO_URL` when set and non-empty, else the compose service on `MF_MONGO_PORT`. `mask` hides a password in it."""
    url = env.get("MF_MONGO_URL") or f"mongodb://127.0.0.1:{env.get('MF_MONGO_PORT', '27018')}/moneyflow_dev?directConnection=true"
    return mask_url(url) if mask else url


def _lay_environ(env: dict[str, str], environ: dict[str, str] | None) -> dict[str, str]:
    """A non-empty `MF_MONGO_URL` in the process environment wins over the `.env` value."""
    if environ and environ.get("MF_MONGO_URL"):
        return {**env, "MF_MONGO_URL": environ["MF_MONGO_URL"]}
    return env


def _compose_cmd(compose: list[str], root: Path, *args: str) -> list[str]:
    return [*compose, "-f", str(root / COMPOSE_FILE), "--env-file", str(root / ".env"), *args]


def _compose_env(root: Path) -> dict[str, str]:
    return {"MF_MONGO_DATA": str(mongo_data_dir(root))}


def _py(*args: str) -> list[str]:
    return [sys.executable, "-m", *args]


def import_and_rebuild(env: dict[str, str], runner: Runner) -> int:
    """Import the old repo into MongoDB, then rebuild; the first non-zero exit stops the second."""
    old_repo = check_old_repo(env)
    url_env = {"MONEYFLOW_DATABASE_URL": mongo_url(env)}
    return runner(_py("tools.import_old", "--old-repo", old_repo), env=url_env) or runner(_py("moneyflow", "rebuild"), env=url_env)


def bank_import(env: dict[str, str], runner: Runner, args: Sequence[str]) -> int:
    """Load the files of the bank pull; `args` go to `moneyflow bank-import` as they are."""
    files = env.get("MF_BANK_FILES")
    if not files:
        raise Refused("MF_BANK_FILES is not set in .env; point it at the directory with the files of the bank pull")
    return runner(_py("moneyflow", "bank-import", "--files", files, *args), env={"MONEYFLOW_DATABASE_URL": mongo_url(env)})


def _files_moved(url: str) -> bool:
    """Whether the old repo's files live in this database now, so nothing is read from them any more."""
    try:
        with store.connect(_short_timeout(url)) as conn:
            return store.files_moved_at(conn) is not None
    except Exception as error:  # an import into a database that can't answer must not start
        raise Refused(f"mongodb: unreachable ({type(error).__name__})") from None


def check_old_repo(env: dict[str, str]) -> str:
    old = env.get("MF_OLD_REPO", "")
    if not old or old == PLACEHOLDER_OLD_REPO:
        raise Refused("MF_OLD_REPO is not set in .env; point it at the old repo (read only) and run again")
    if not Path(old).is_dir():
        raise Refused("MF_OLD_REPO in .env is not a directory")
    return old


def up(root: Path, runner: Runner, *, which: Which = shutil.which, environ: dict[str, str] | None = None, out=print,
       moved: Callable[[str], bool] = _files_moved) -> int:
    environ = environ or {}
    try:
        compose = detect_compose(runner, which, environ.get("MF_COMPOSE"))
        if ensure_env(root):
            out("created .env from .env.example")
        env = _lay_environ(read_env(root / ".env"), environ)
    except Refused as refusal:
        out(f"refused: {refusal}")
        return 2
    mongo_data_dir(root).mkdir(parents=True, exist_ok=True)
    steps: list[tuple[str, Callable[[], int]]] = [
        ("containers", lambda: runner(_compose_cmd(compose, root, "up", "-d", "--wait"), env=_compose_env(root))),
        ("mongo migrate", lambda: runner(_py("moneyflow", "migrate"), env={"MONEYFLOW_DATABASE_URL": mongo_url(env)})),
        ("import and rebuild", lambda: 0 if moved(mongo_url(env)) else import_and_rebuild(env, runner)),
    ]
    for name, step in steps:
        out(f"== {name}")
        try:
            code = step()
        except Refused as refusal:
            out(f"refused: {refusal}")
            return 2
        if code:
            out(f"failed at step '{name}', exit {code}")
            return code
    out(f"mongodb: {mongo_url(env, mask=True)}")
    return web(root, runner, environ=environ, out=out)


def refresh(root: Path, runner: Runner, args: Sequence[str] = (), *, environ: dict[str, str] | None = None, out=print,
            moved: Callable[[str], bool] = _files_moved) -> int:
    """`bank-import` with `args` once the files are moved; until then the import of the old repo, which takes none."""
    try:
        env = _lay_environ(read_env(root / ".env"), environ)
        if moved(mongo_url(env)):
            return bank_import(env, runner, args)
        if args:
            raise Refused(f"{args[0].partition('=')[0]}: the import of the old repo takes no options")
        return import_and_rebuild(env, runner)
    except (Refused, FileNotFoundError) as refusal:
        out(f"refused: {refusal}")
        return 2


def stop(root: Path, runner: Runner, *, which: Which = shutil.which, environ: dict[str, str] | None = None, out=print) -> int:
    try:
        compose = detect_compose(runner, which, (environ or {}).get("MF_COMPOSE"))
    except Refused as refusal:
        out(f"refused: {refusal}")
        return 2
    return runner(_compose_cmd(compose, root, "stop"), env=_compose_env(root))


def _short_timeout(url: str) -> str:
    return url + ("&" if "?" in url else "?") + "serverSelectionTimeoutMS=3000"


def _mongo_counts(url: str) -> dict[str, int]:
    with store.connect(_short_timeout(url)) as conn:
        return store.counts(conn)


def _mongo_saved_at(url: str):
    """When the stored results were last saved, or None before the first save."""
    with store.connect(_short_timeout(url)) as conn:
        doc = conn.db.build_state.find_one({"_id": "ledger"})
    return doc.get("saved_at") if doc else None


def status(root: Path, runner: Runner, *, which: Which = shutil.which, environ: dict[str, str] | None = None,
           mongo_query: Callable[[str], dict[str, int]] = _mongo_counts, out=print) -> int:
    try:
        compose = detect_compose(runner, which, (environ or {}).get("MF_COMPOSE"))
        env = _lay_environ(read_env(root / ".env"), environ)
    except (Refused, FileNotFoundError) as refusal:
        out(f"refused: {refusal}")
        return 2
    runner(_compose_cmd(compose, root, "ps"), env=_compose_env(root))
    try:
        url = mongo_url(env)
        counts = mongo_query(url)
        out(f"saved_at: {_mongo_saved_at(url) or 'never'}")
        out("mongodb collections:")
        for name, count in counts.items():
            out(f"  {name}: {count}")
    except Exception as error:  # status reports, it does not crash on a down database
        out(f"mongodb: unreachable ({type(error).__name__})")
    return 0


WEB_PORT = "8765"  # web/vite.config.ts proxies /api to this port


def _npm(*args: str) -> list[str]:
    return ["npm", "--prefix", "web", *args]


def web(root: Path, runner: Runner, *, mock: bool = False, environ: dict[str, str] | None = None, out=print) -> int:
    """`mock`: the Vite dev server on fake data, no database. Otherwise build the UI and serve it together with the
    JSON API on one port, over the local MongoDB from .env. `npm ci` runs only when web/node_modules is missing."""
    env: dict[str, str] = {}
    if not mock:
        try:
            env = _lay_environ(read_env(root / ".env"), environ)
        except (Refused, FileNotFoundError) as refusal:
            out(f"refused: {refusal}")
            return 2
    steps: list[Callable[[], int]] = [] if (root / "web" / "node_modules").is_dir() else [lambda: runner(_npm("ci"))]
    if mock:
        steps.append(lambda: runner(_npm("run", "dev"), env={"VITE_MOCK": "1"}))
    else:
        serve = _py("moneyflow", "serve", "--host", "127.0.0.1", "--port", WEB_PORT)
        steps += [lambda: runner(_npm("run", "build")),
                  lambda: runner(serve, env={"MONEYFLOW_DATABASE_URL": mongo_url(env), "MONEYFLOW_AUTH": "local"})]
    for step in steps:
        if code := step():
            return code
    return 0


def main(argv: Sequence[str] | None = None, *, root: Path = ROOT, runner: Runner | None = None,
         moved: Callable[[str], bool] = _files_moved) -> int:
    import argparse
    import os
    import subprocess

    parser = argparse.ArgumentParser(prog="local.sh", description="Local MongoDB environment")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("up", help="start the container, migrate, import the old repo until its files are moved, build the UI and serve the app")
    sub.add_parser("refresh", help="load the files of the bank pull; other options go to `moneyflow bank-import`. "
                                   "Until the old repo's files are moved: import and rebuild")
    sub.add_parser("stop", help="stop the containers")
    sub.add_parser("status", help="containers, MongoDB collection counts, saved_at")
    sub.add_parser("web", help="build and serve the app on the local MongoDB; --mock runs it on fake data, no database").add_argument(
        "--mock", action="store_true", help="fake data from web/src/mocks, no database, no .env needed")
    args, rest = parser.parse_known_args(argv)
    if rest and args.command != "refresh":
        parser.error(f"unrecognized arguments: {' '.join(rest)}")

    def run(cmd: list[str], env: dict[str, str] | None = None) -> int:
        probe = cmd[-2:] == ["compose", "version"]
        try:
            result = subprocess.run(cmd, cwd=root, env={**os.environ, **(env or {})},
                                    stdout=subprocess.DEVNULL if probe else None, stderr=subprocess.DEVNULL if probe else None)
        except KeyboardInterrupt:  # Ctrl+C on `web` stops the server, not a traceback
            return 130
        return result.returncode

    runner = runner or run
    environ = dict(os.environ)
    if args.command == "up":
        return up(root, runner, environ=environ, moved=moved)
    if args.command == "refresh":
        return refresh(root, runner, rest, environ=environ, moved=moved)
    if args.command == "stop":
        return stop(root, runner, environ=environ)
    if args.command == "web":
        return web(root, runner, mock=args.mock)
    return status(root, runner, environ=environ)
