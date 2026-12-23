"""Fake runner only: no container is started, and only the test database is touched. Synthetic values only."""

from datetime import datetime

import pytest

from tools import local
from tools.local import Refused, detect_compose, ensure_env, read_env

EXAMPLE = (local.ROOT / ".env.example").read_text()


class Runner:
    def __init__(self, fail_at=None, compose_ok=True):
        self.calls, self.fail_at, self.compose_ok = [], fail_at, compose_ok

    def __call__(self, cmd, env=None):
        self.calls.append((list(cmd), env))
        if cmd[-2:] == ["compose", "version"]:
            return 0 if self.compose_ok else 1
        if self.fail_at is not None and len([c for c in self.calls if c[0][-2:] != ["compose", "version"]]) == self.fail_at:
            return 7
        return 0


def _root(tmp_path, old_repo=True):
    (tmp_path / ".env.example").write_text(EXAMPLE)
    root = tmp_path
    if old_repo:
        old = tmp_path / "old"
        old.mkdir()
        ensure_env(root)
        text = (root / ".env").read_text().replace("/path/to/old/repo", str(old))
        (root / ".env").write_text(text)
    return root


def _which(*present):
    return lambda name: f"/bin/{name}" if name in present else None


def _kinds(runner):
    out = []
    for cmd, _ in runner.calls:
        if cmd[-2:] == ["compose", "version"]:
            continue
        joined = " ".join(cmd)
        out.append("serve" if "uvicorn" in joined else "build" if cmd[-2:] == ["run", "build"] else "compose" if "compose" in cmd else "migrate" if "moneyflow migrate" in joined else "import" if "tools.import_old" in joined else "rebuild")
    return out


def _built_root(tmp_path):
    root = _root(tmp_path)
    (root / "web" / "node_modules").mkdir(parents=True)  # so `up` does not add an npm ci call
    return root


def test_up_runs_steps_in_order(tmp_path):
    r, lines = Runner(), []
    assert local.up(_built_root(tmp_path), r, which=_which("docker"), out=lines.append) == 0
    assert _kinds(r) == ["compose", "migrate", "import", "rebuild", "build", "serve"]
    assert "docker" == r.calls[0][0][0]
    assert not any(line.startswith(("postgres:", "metabase:")) for line in lines)


@pytest.mark.parametrize("fail_at,expected", [
    (1, ["compose"]),
    (2, ["compose", "migrate"]),
    (3, ["compose", "migrate", "import"]),
    (4, ["compose", "migrate", "import", "rebuild"]),
    (5, ["compose", "migrate", "import", "rebuild", "build"]),
    (6, ["compose", "migrate", "import", "rebuild", "build", "serve"]),
])
def test_up_stops_at_first_non_zero(tmp_path, fail_at, expected):
    r = Runner(fail_at=fail_at)
    assert local.up(_built_root(tmp_path), r, which=_which("docker"), out=lambda s: None) == 7
    assert _kinds(r) == expected


def test_up_without_old_repo_refuses_before_any_container_call(tmp_path):
    r, lines = Runner(), []
    root = _root(tmp_path, old_repo=False)
    assert local.up(root, r, which=_which("docker"), out=lines.append) == 2
    assert _kinds(r) == []
    assert any("MF_OLD_REPO" in line for line in lines)


def test_existing_env_is_not_rewritten(tmp_path):
    (tmp_path / ".env.example").write_text(EXAMPLE)
    (tmp_path / ".env").write_text("MF_MONGO_PORT=1\n")
    assert ensure_env(tmp_path) is False
    assert (tmp_path / ".env").read_text() == "MF_MONGO_PORT=1\n"


def test_fresh_env_is_a_private_copy_of_the_example(tmp_path):
    (tmp_path / ".env.example").write_text(EXAMPLE)
    assert ensure_env(tmp_path) is True
    assert (tmp_path / ".env").read_text() == EXAMPLE
    assert (tmp_path / ".env").stat().st_mode & 0o777 == 0o600


def test_there_is_no_postgres_or_metabase_machinery():
    for name in ("GENERATED", "local_url", "new_password", "check_passwords", "_query", "_health"):
        assert not hasattr(local, name), name
    keys = set(read_env(local.ROOT / ".env.example"))
    assert not {k for k in keys if k.startswith(("MB_", "MF_MB_", "MF_PG_", "POSTGRES_", "MF_READER_"))}


def test_detect_prefers_docker_then_podman():
    assert detect_compose(Runner(), _which("docker", "podman")) == ["docker", "compose"]
    assert detect_compose(Runner(), _which("podman")) == ["podman", "compose"]


def test_detect_skips_binary_without_compose_plugin():
    class R(Runner):
        def __call__(self, cmd, env=None):
            self.calls.append((list(cmd), env))
            return 0 if cmd[0] == "podman" else 1

    assert detect_compose(R(), _which("docker", "podman")) == ["podman", "compose"]


def test_detect_honours_override_and_refuses_when_none():
    assert detect_compose(Runner(), _which(), "podman compose") == ["podman", "compose"]
    with pytest.raises(Refused, match="neither"):
        detect_compose(Runner(), _which())


def test_up_with_no_runtime_refuses_before_any_call(tmp_path):
    r, lines = Runner(), []
    assert local.up(_root(tmp_path), r, which=_which(), out=lines.append) == 2
    assert r.calls == [] and "neither" in lines[0]


def test_podman_is_used_for_compose(tmp_path):
    r = Runner()
    local.up(_root(tmp_path), r, which=_which("podman"), out=lambda s: None)
    compose = [c for c, _ in r.calls if "-f" in c]
    assert compose[0][:2] == ["podman", "compose"]


def test_refresh_and_stop(tmp_path):
    r = Runner()
    assert local.refresh(_root(tmp_path), r, out=lambda s: None) == 0
    assert _kinds(r) == ["import", "rebuild"]
    r2 = Runner()
    local.stop(tmp_path, r2, which=_which("docker"))
    assert r2.calls[-1][0][-1] == "stop"


def _worktree(tmp_path):
    """A main checkout with one registered worktree; returns (main, worktree) with .env.example in the worktree."""
    main, wt = tmp_path / "main", tmp_path / "wt"
    (main / ".git" / "worktrees" / "wt").mkdir(parents=True)
    (main / ".git" / "worktrees" / "wt" / "commondir").write_text("../..\n")  # git writes this in every worktree
    wt.mkdir()
    (wt / ".git").write_text(f"gitdir: {main}/.git/worktrees/wt\n")
    return main, _root(wt)


def _compose_calls(runner):
    return [(cmd, env) for cmd, env in runner.calls if "compose" in cmd and cmd[-2:] != ["compose", "version"]]


def test_mongo_data_dir_of_a_main_checkout_is_its_own_local_dir(tmp_path):
    (tmp_path / ".git").mkdir()
    assert local.mongo_data_dir(tmp_path) == tmp_path / ".local" / "mongo"
    bare = tmp_path / "nogit"
    bare.mkdir()
    assert local.mongo_data_dir(bare) == bare / ".local" / "mongo"


def test_mongo_data_dir_of_a_worktree_with_a_relative_gitdir_is_absolute_and_the_main_checkouts(tmp_path, monkeypatch):
    # git >= 2.48 with worktree.useRelativePaths writes a relative gitdir; it is relative to the worktree, not the cwd
    main, wt = _worktree(tmp_path)
    (wt / ".git").write_text("gitdir: ../main/.git/worktrees/wt\n")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    got = local.mongo_data_dir(wt)
    assert got.is_absolute()
    assert got == main.resolve() / ".local" / "mongo"


def test_mongo_data_dir_of_a_git_file_that_is_not_a_worktree_is_its_own_local_dir(tmp_path):
    # a submodule's .git file points into .git/modules/<name>, which has no commondir
    sub = tmp_path / "sub"
    (tmp_path / ".git" / "modules" / "sub").mkdir(parents=True)
    sub.mkdir()
    (sub / ".git").write_text("gitdir: ../.git/modules/sub\n")
    assert local.mongo_data_dir(sub) == sub.resolve() / ".local" / "mongo"


def test_mongo_data_dir_of_a_worktree_is_the_main_checkouts_local_dir(tmp_path):
    main, wt = _worktree(tmp_path)
    assert local.mongo_data_dir(wt) == main / ".local" / "mongo"


def test_up_hands_the_shared_data_dir_to_compose_and_creates_it_first(tmp_path):
    main, wt = _worktree(tmp_path)
    shared = main / ".local" / "mongo"
    seen = []

    class Checking(Runner):
        def __call__(self, cmd, env=None):
            if "up" in cmd and "compose" in cmd:
                seen.append(shared.is_dir())
            return super().__call__(cmd, env)

    r = Checking()
    assert local.up(wt, r, which=_which("docker"), out=lambda s: None) == 0
    assert seen == [True]
    ups = [env for cmd, env in _compose_calls(r) if "up" in cmd]
    assert len(ups) == 1 and (ups[0] or {}).get("MF_MONGO_DATA") == str(shared)
    assert not (wt / ".local").exists()


def test_stop_and_status_hand_the_data_dir_to_every_compose_call(tmp_path, monkeypatch):
    main, wt = _worktree(tmp_path)
    shared = str(main / ".local" / "mongo")
    r = Runner()
    local.stop(wt, r, which=_which("docker"))
    _no_network(monkeypatch)
    local.status(wt, r, which=_which("docker"), mongo_query=lambda url: {}, out=lambda s: None)
    calls = _compose_calls(r)
    assert any(cmd[-1] == "stop" for cmd, _ in calls) and len(calls) >= 2
    assert [(env or {}).get("MF_MONGO_DATA") for _, env in calls] == [shared] * len(calls)


def test_bind_dirs_is_gone():
    assert not hasattr(local, "BIND_DIRS")


def test_up_passes_no_url_in_any_argv(tmp_path):
    r = Runner()
    assert local.up(_root(tmp_path), r, which=_which("docker"), out=lambda s: None) == 0
    for cmd, _ in r.calls:
        joined = " ".join(cmd)
        assert "postgresql://" not in joined and "mongodb://" not in joined


def test_up_hands_the_url_to_import_and_rebuild_through_the_environment(tmp_path):
    root = _built_root(tmp_path)
    r = Runner()
    assert local.up(root, r, which=_which("docker"), out=lambda s: None) == 0
    env = read_env(root / ".env")
    pairs = list(zip(_kinds(r), [e for (cmd, e) in r.calls if cmd[-2:] != ["compose", "version"]], strict=True))
    mongo = {"MONEYFLOW_DATABASE_URL": local.mongo_url(env)}
    assert [p for p in pairs if p[0] in ("import", "rebuild")] == [("import", mongo), ("rebuild", mongo)]
    assert [e for k, e in pairs if k == "migrate"] == [mongo]


def test_mongo_url_default_port_and_override():
    assert local.mongo_url({}) == "mongodb://127.0.0.1:27018/moneyflow_dev?directConnection=true"
    assert ":27099/" in local.mongo_url({"MF_MONGO_PORT": "27099"})
    assert local.mongo_url({"MF_MONGO_URL": "mongodb://x:1/d"}) == "mongodb://x:1/d"


def _no_network(monkeypatch, saved_at=None):
    """Keep the status tests off any real database or port, whatever the code under test still calls."""
    def boom(*args):
        raise AssertionError("status must not reach Postgres or Metabase")

    monkeypatch.setattr(local, "_query", boom, raising=False)
    monkeypatch.setattr(local, "_health", boom, raising=False)
    monkeypatch.setattr(local, "_mongo_saved_at", lambda url: saved_at, raising=False)


def test_status_prints_one_line_per_mongo_collection(tmp_path, monkeypatch):
    _no_network(monkeypatch)
    lines = []
    assert local.status(_root(tmp_path), Runner(), which=_which("docker"), mongo_query=lambda url: {"transactions": 2, "accounts": 1},
                        out=lines.append) == 0
    assert "  transactions: 2" in lines and "  accounts: 1" in lines


def test_status_prints_saved_at_and_no_postgres_or_metabase_line(tmp_path, monkeypatch):
    _no_network(monkeypatch, saved_at="2026-01-02 10:00:00")
    lines = []
    assert local.status(_root(tmp_path), Runner(), which=_which("docker"), mongo_query=lambda url: {"accounts": 1},
                        out=lines.append) == 0
    assert "saved_at: 2026-01-02 10:00:00" in lines
    text = "\n".join(lines).lower()
    assert "metabase" not in text and "database:" not in text


def test_status_says_never_before_the_first_save(tmp_path, monkeypatch):
    _no_network(monkeypatch)
    lines = []
    assert local.status(_root(tmp_path), Runner(), which=_which("docker"), mongo_query=lambda url: {"accounts": 1},
                        out=lines.append) == 0
    assert "saved_at: never" in lines


@pytest.mark.parametrize(("state", "expected"), [
    (None, None), ({"version": 1}, None), ({"version": 2, "saved_at": datetime(2026, 1, 2, 10)}, datetime(2026, 1, 2, 10)),
])
def test_saved_at_is_read_from_the_build_state(mongo_conn, mongo_db_url, state, expected):
    mongo_conn.db.build_state.delete_many({})
    if state:
        mongo_conn.db.build_state.insert_one({"_id": "ledger", **state})
    assert local._mongo_saved_at(mongo_db_url) == expected


def test_status_survives_a_down_mongo(tmp_path, monkeypatch):
    _no_network(monkeypatch)

    def boom(url):
        raise RuntimeError("down")

    lines = []
    assert local.status(_root(tmp_path), Runner(), which=_which("docker"), mongo_query=boom, out=lines.append) == 0
    assert "mongodb: unreachable (RuntimeError)" in lines


def test_mongo_counts_adds_a_selection_timeout(monkeypatch):
    seen = []

    class Conn:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    monkeypatch.setattr(local.store, "connect", lambda url: seen.append(url) or Conn())
    monkeypatch.setattr(local.store, "counts", lambda conn: {})
    local._mongo_counts("mongodb://h/d?directConnection=true")
    local._mongo_counts("mongodb://h/d")
    assert seen[0].endswith("&serverSelectionTimeoutMS=3000")
    assert seen[1].endswith("?serverSelectionTimeoutMS=3000")


def test_up_environment_mongo_url_reaches_migrate(tmp_path):
    r = Runner()
    environ = {"MF_MONGO_URL": "mongodb://h:9/d"}
    assert local.up(_root(tmp_path), r, which=_which("docker"), environ=environ, out=lambda s: None) == 0
    migrate = [env for cmd, env in r.calls if "moneyflow migrate" in " ".join(cmd)]
    assert [e["MONEYFLOW_DATABASE_URL"] for e in migrate] == ["mongodb://h:9/d"]


def test_up_prints_mongo_url_without_its_password(tmp_path):
    root = _root(tmp_path)
    with open(root / ".env", "a") as handle:
        handle.write("MF_MONGO_URL=mongodb://u:pw@h:9/d\n")
    lines = []
    assert local.up(root, Runner(), which=_which("docker"), out=lines.append) == 0
    assert not any("pw" in line for line in lines)
    assert "mongodb: mongodb://u:***@h:9/d" in lines


WEB_CI = ["npm", "--prefix", "web", "ci"]


def test_web_builds_the_ui_then_serves_it_with_the_api_on_the_port_vite_proxies_to(tmp_path):
    root, r = _root(tmp_path), Runner()
    assert local.main(["web"], root=root, runner=r) == 0
    assert [c for c, _ in r.calls[:2]] == [WEB_CI, ["npm", "--prefix", "web", "run", "build"]]
    serve, env = r.calls[2]
    assert serve[1:] == ["-m", "uvicorn", "--factory", "moneyflow.api.web:create_app",
                         "--host", "127.0.0.1", "--port", local.WEB_PORT]
    assert env == {"MONEYFLOW_DATABASE_URL": local.mongo_url(read_env(root / ".env")), "MONEYFLOW_WRITE_TOKEN": ""}
    assert len(r.calls) == 3
    assert f"127.0.0.1:{local.WEB_PORT}" in (local.ROOT / "web" / "vite.config.ts").read_text()


def test_web_mock_runs_the_vite_dev_server_on_fake_data_without_env(tmp_path):
    r = Runner()
    assert local.main(["web", "--mock"], root=_root(tmp_path, old_repo=False), runner=r) == 0
    assert r.calls == [(WEB_CI, None), (["npm", "--prefix", "web", "run", "dev"], {"VITE_MOCK": "1"})]


def test_web_skips_npm_ci_when_node_modules_exists(tmp_path):
    root, r = _root(tmp_path, old_repo=False), Runner()
    (root / "web" / "node_modules").mkdir(parents=True)
    assert local.main(["web", "--mock"], root=root, runner=r) == 0
    assert [c for c, _ in r.calls] == [["npm", "--prefix", "web", "run", "dev"]]


def test_web_without_env_refuses_before_any_call(tmp_path):
    r, lines = Runner(), []
    assert local.web(_root(tmp_path, old_repo=False), r, out=lines.append) == 2
    assert r.calls == []
    assert lines and lines[0].startswith("refused:")


def test_web_stops_at_first_non_zero(tmp_path):
    r = Runner(fail_at=1)
    assert local.main(["web"], root=_root(tmp_path), runner=r) == 7
    assert [c for c, _ in r.calls] == [WEB_CI]


def test_web_serves_on_the_mongo_url(tmp_path):
    root, r = _root(tmp_path), Runner()
    assert local.web(root, r, out=lambda s: None) == 0
    env = read_env(root / ".env")
    serve_env = [e for cmd, e in r.calls if "uvicorn" in " ".join(cmd)]
    assert serve_env == [{"MONEYFLOW_DATABASE_URL": local.mongo_url(env), "MONEYFLOW_WRITE_TOKEN": ""}]


def test_up_ends_with_the_ui_build_and_the_serve_on_the_mongo_url(tmp_path):
    root, r = _built_root(tmp_path), Runner()
    assert local.up(root, r, which=_which("docker"), out=lambda s: None) == 0
    assert _kinds(r)[-2:] == ["build", "serve"]
    assert r.calls[-2][0] == ["npm", "--prefix", "web", "run", "build"]
    serve_cmd, serve_env = r.calls[-1]
    assert "moneyflow.api.web:create_app" in serve_cmd
    assert serve_env == {"MONEYFLOW_DATABASE_URL": local.mongo_url(read_env(root / ".env")), "MONEYFLOW_WRITE_TOKEN": ""}


# ---------------------------------------------------------------- red tests for the T5 review findings


def test_up_serves_on_the_environment_mongo_url_not_the_env_file_one(tmp_path):
    root, r = _built_root(tmp_path), Runner()
    override = "mongodb://override.invalid:9/x"
    assert local.up(root, r, which=_which("docker"), environ={"MF_MONGO_URL": override}, out=lambda s: None) == 0
    serve = [e for cmd, e in r.calls if "uvicorn" in " ".join(cmd)]
    assert [e["MONEYFLOW_DATABASE_URL"] for e in serve] == [override]


def test_web_serves_on_the_environment_mongo_url_when_given(tmp_path):
    root, r = _built_root(tmp_path), Runner()
    override = "mongodb://override.invalid:9/x"
    assert local.web(root, r, environ={"MF_MONGO_URL": override}, out=lambda s: None) == 0
    serve = [e for cmd, e in r.calls if "uvicorn" in " ".join(cmd)]
    assert [e["MONEYFLOW_DATABASE_URL"] for e in serve] == [override]



# ---------------------------------------------------------------- the write token (MF-17/T1, spec 6.4)


def _with_token(root, token):
    with (root / ".env").open("a") as handle:
        handle.write(f"MF_WRITE_TOKEN={token}\n")


def test_web_passes_the_write_token_from_the_env_file_to_the_serve_step(tmp_path):
    root, r = _root(tmp_path), Runner()
    _with_token(root, "tok-for-tests")
    assert local.web(root, r, out=lambda s: None) == 0
    serve_env = [e for cmd, e in r.calls if "uvicorn" in " ".join(cmd)]
    assert serve_env == [{"MONEYFLOW_DATABASE_URL": local.mongo_url(read_env(root / ".env")),
                          "MONEYFLOW_WRITE_TOKEN": "tok-for-tests"}]


def test_up_passes_the_write_token_from_the_env_file_to_the_serve_step(tmp_path):
    root, r = _built_root(tmp_path), Runner()
    _with_token(root, "tok-for-tests")
    assert local.up(root, r, which=_which("docker"), out=lambda s: None) == 0
    serve_env = [e for cmd, e in r.calls if "uvicorn" in " ".join(cmd)]
    assert [e["MONEYFLOW_WRITE_TOKEN"] for e in serve_env] == ["tok-for-tests"]


def test_the_serve_env_is_two_keys_with_an_empty_token_when_the_key_is_absent(tmp_path):
    root, r = _root(tmp_path), Runner()
    text = "".join(line for line in (root / ".env").read_text().splitlines(keepends=True)
                   if not line.startswith("MF_WRITE_TOKEN"))
    (root / ".env").write_text(text)
    assert local.web(root, r, out=lambda s: None) == 0
    serve_env = [e for cmd, e in r.calls if "uvicorn" in " ".join(cmd)]
    assert [sorted(e) for e in serve_env] == [["MONEYFLOW_DATABASE_URL", "MONEYFLOW_WRITE_TOKEN"]]
    assert serve_env[0]["MONEYFLOW_WRITE_TOKEN"] == ""
