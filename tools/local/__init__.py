"""Local environment steps. Every step takes a runner (`runner(cmd, env=None) -> exit code`), so tests
replace subprocess, the database and the clock. Passwords are never printed."""

import re
import secrets
import shutil
import sys
import urllib.request
from collections.abc import Callable, Sequence
from pathlib import Path
from urllib.parse import quote, urlsplit, urlunsplit

from moneyflow.storage import store

ROOT = Path(__file__).resolve().parents[2]
COMPOSE_FILE = "deploy/compose.yml"
PLACEHOLDER_OLD_REPO = "/path/to/old/repo"
BIND_DIRS = (".local/pg", ".local/mongo")  # every ../.local/... bind mount in deploy/compose.yml; must exist before compose up
PLACEHOLDER_PASSWORD = "change-me"
GENERATED = ("POSTGRES_PASSWORD", "MF_READER_PASSWORD", "MB_DB_PASSWORD", "MB_ADMIN_PASSWORD")

Runner = Callable[..., int]
Which = Callable[[str], str | None]


class Refused(Exception):
    """A precondition failed; the message is the one clear line shown to the operator."""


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


def new_password() -> str:
    """Random, and always holding a digit, a lowercase and an uppercase letter (Metabase rejects weaker ones)."""
    while True:
        value = secrets.token_urlsafe(24)
        if any(c.isdigit() for c in value) and value.lower() != value and value.upper() != value:
            return value


def check_passwords(env: dict[str, str]) -> None:
    for key in GENERATED:
        if env.get(key, "") in ("", PLACEHOLDER_PASSWORD):
            raise Refused(f"{key} in .env is empty or still the placeholder; set a real password and run again")


def ensure_env(root: Path) -> bool:
    """Create .env from .env.example with random passwords. Never overwrites. True if created."""
    target = root / ".env"
    if target.exists():
        return False
    text = (root / ".env.example").read_text()
    for key in GENERATED:
        text = re.sub(rf"^{key}=.*$", lambda _m, k=key: f"{k}={new_password()}", text, flags=re.M)
    with open(target, "x") as handle:
        handle.write(text)
    target.chmod(0o600)
    return True


def local_url(env: dict[str, str], *, mask: bool = False) -> str:
    password = "***" if mask else quote(env["POSTGRES_PASSWORD"], safe="")
    return f"postgresql://postgres:{password}@localhost:{env.get('MF_PG_PORT', '5434')}/moneyflow_dev"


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


def _py(*args: str) -> list[str]:
    return [sys.executable, "-m", *args]


def import_and_rebuild(env: dict[str, str], runner: Runner) -> int:
    """Import and rebuild Postgres, then MongoDB; the first non-zero exit stops everything after it."""
    for url in (local_url(env), mongo_url(env)):
        url_env = {"MONEYFLOW_DATABASE_URL": url}
        code = runner(_py("tools.import_old", "--old-repo", env["MF_OLD_REPO"]), env=url_env) or runner(_py("moneyflow", "rebuild"), env=url_env)
        if code:
            return code
    return 0


def check_old_repo(env: dict[str, str]) -> str:
    old = env.get("MF_OLD_REPO", "")
    if not old or old == PLACEHOLDER_OLD_REPO:
        raise Refused("MF_OLD_REPO is not set in .env; point it at the old repo (read only) and run again")
    if not Path(old).is_dir():
        raise Refused("MF_OLD_REPO in .env is not a directory")
    return old


def up(root: Path, runner: Runner, *, which: Which = shutil.which, environ: dict[str, str] | None = None, out=print) -> int:
    environ = environ or {}
    try:
        compose = detect_compose(runner, which, environ.get("MF_COMPOSE"))
        if ensure_env(root):
            out("created .env with random passwords (not shown)")
        env = _lay_environ(read_env(root / ".env"), environ)
        check_passwords(env)
        check_old_repo(env)
    except Refused as refusal:
        out(f"refused: {refusal}")
        return 2
    for rel in BIND_DIRS:
        (root / rel).mkdir(parents=True, exist_ok=True)
    steps: list[tuple[str, Callable[[], int]]] = [
        ("containers", lambda: runner(_compose_cmd(compose, root, "up", "-d", "--wait"))),
        ("migrations", lambda: runner(_py("alembic", "upgrade", "head"), env={"MONEYFLOW_DATABASE_URL": local_url(env)})),
        ("mongo migrate", lambda: runner(_py("moneyflow", "migrate"), env={"MONEYFLOW_DATABASE_URL": mongo_url(env)})),
        ("import and rebuild", lambda: import_and_rebuild(env, runner)),
        ("metabase", lambda: runner(_py("tools.metabase"))),
    ]
    for name, step in steps:
        out(f"== {name}")
        code = step()
        if code:
            out(f"failed at step '{name}', exit {code}")
            return code
    out(f"postgres: {local_url(env, mask=True)}")
    out(f"mongodb: {mongo_url(env, mask=True)}")
    out(f"metabase: http://localhost:{env.get('MF_MB_PORT', '3000')}")
    return web(root, runner, environ=environ, out=out)


def refresh(root: Path, runner: Runner, *, environ: dict[str, str] | None = None, out=print) -> int:
    try:
        env = _lay_environ(read_env(root / ".env"), environ)
        check_old_repo(env)
    except (Refused, FileNotFoundError) as refusal:
        out(f"refused: {refusal}")
        return 2
    return import_and_rebuild(env, runner)


def stop(root: Path, runner: Runner, *, which: Which = shutil.which, environ: dict[str, str] | None = None, out=print) -> int:
    try:
        compose = detect_compose(runner, which, (environ or {}).get("MF_COMPOSE"))
    except Refused as refusal:
        out(f"refused: {refusal}")
        return 2
    return runner(_compose_cmd(compose, root, "stop"))


def _health(port: str) -> str:
    try:
        with urllib.request.urlopen(f"http://localhost:{port}/api/health", timeout=3) as response:
            return response.read(200).decode()
    except OSError as error:
        return f"unreachable ({type(error).__name__})"


def _query(url: str) -> dict:
    import psycopg

    with psycopg.connect(url) as conn:
        tables = [r[0] for r in conn.execute("select tablename from pg_tables where schemaname='public' order by 1")]
        counts = {t: conn.execute(f'select count(*) from "{t}"').fetchone()[0] for t in tables}
        revision = conn.execute("select version_num from alembic_version").fetchone() if "alembic_version" in tables else None
        built = conn.execute("select max(built_for) from month_summaries").fetchone() if "month_summaries" in tables else None
    return {"counts": counts, "revision": revision[0] if revision else None, "built_for": built[0] if built else None}


def _mongo_counts(url: str) -> dict[str, int]:
    url += ("&" if "?" in url else "?") + "serverSelectionTimeoutMS=3000"
    with store.connect(url) as conn:
        return store.counts(conn)


def status(root: Path, runner: Runner, *, which: Which = shutil.which, environ: dict[str, str] | None = None,
           query: Callable[[str], dict] = _query, health: Callable[[str], str] = _health,
           mongo_query: Callable[[str], dict[str, int]] = _mongo_counts, out=print) -> int:
    try:
        compose = detect_compose(runner, which, (environ or {}).get("MF_COMPOSE"))
        env = _lay_environ(read_env(root / ".env"), environ)
    except (Refused, FileNotFoundError) as refusal:
        out(f"refused: {refusal}")
        return 2
    runner(_compose_cmd(compose, root, "ps"))
    try:
        info = query(local_url(env))
        out(f"alembic revision: {info['revision']}")
        out(f"built_for: {info['built_for']}")
        for table, count in info["counts"].items():
            out(f"  {table}: {count}")
    except Exception as error:  # status reports, it does not crash on a down database
        out(f"database: unreachable ({type(error).__name__})")
    try:
        counts = mongo_query(mongo_url(env))
        out("mongodb collections:")
        for name, count in counts.items():
            out(f"  {name}: {count}")
    except Exception as error:  # status reports, it does not crash on a down database
        out(f"mongodb: unreachable ({type(error).__name__})")
    out(f"metabase /api/health: {health(env.get('MF_MB_PORT', '3000'))}")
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
            check_passwords(env)
        except (Refused, FileNotFoundError) as refusal:
            out(f"refused: {refusal}")
            return 2
    steps: list[Callable[[], int]] = [] if (root / "web" / "node_modules").is_dir() else [lambda: runner(_npm("ci"))]
    if mock:
        steps.append(lambda: runner(_npm("run", "dev"), env={"VITE_MOCK": "1"}))
    else:
        serve = _py("uvicorn", "--factory", "moneyflow.api.web:create_app", "--host", "127.0.0.1", "--port", WEB_PORT)
        steps += [lambda: runner(_npm("run", "build")),
                  lambda: runner(serve, env={"MONEYFLOW_DATABASE_URL": mongo_url(env)})]
    for step in steps:
        if code := step():
            return code
    return 0


def main(argv: Sequence[str] | None = None, *, root: Path = ROOT, runner: Runner | None = None) -> int:
    import argparse
    import os
    import subprocess

    parser = argparse.ArgumentParser(prog="local.sh", description="Local Postgres, MongoDB and Metabase environment")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("up", help="start containers, migrate, import and rebuild both stores, provision Metabase, build the UI and serve the app on MongoDB")
    sub.add_parser("refresh", help="import and rebuild Postgres and MongoDB only")
    sub.add_parser("stop", help="stop the containers")
    sub.add_parser("status", help="containers, revision, row counts, MongoDB collection counts, built_for, Metabase health")
    sub.add_parser("web", help="build and serve the app on the local MongoDB; --mock runs it on fake data, no database").add_argument(
        "--mock", action="store_true", help="fake data from web/src/mocks, no database, no .env needed")
    args = parser.parse_args(argv)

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
        return up(root, runner, environ=environ)
    if args.command == "refresh":
        return refresh(root, runner, environ=environ)
    if args.command == "stop":
        return stop(root, runner, environ=environ)
    if args.command == "web":
        return web(root, runner, mock=args.mock)
    return status(root, runner, environ=environ)
