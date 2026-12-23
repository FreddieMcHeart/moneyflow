"""The README and AGENTS.md must keep saying the things the local environment depends on."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
README = (ROOT / "README.md").read_text()
AGENTS = (ROOT / "AGENTS.md").read_text()


def test_readme_documents_the_local_environment() -> None:
    for needle in ("## Local environment", "./local.sh up", "./local.sh stop", "./local.sh status",
                   "./local.sh refresh", "MF_OLD_REPO", ".local/", "127.0.0.1", "podman only",
                   "DOCKER_HOST", "ssh -L", "/run/podman/podman.sock"):
        assert needle in README, needle


def test_docs_do_not_mention_metabase_or_the_local_postgres() -> None:
    for name, text in (("README.md", README), ("AGENTS.md", AGENTS)):
        for word in ("metabase", "5434", "moneyflow_dev`, `metabase", "mf_reader", "MF_PG_PORT"):
            assert word.lower() not in text.lower(), (name, word)
    assert "## Which Postgres" not in README
    assert "tools/metabase" not in AGENTS and "deploy/metabase" not in AGENTS


def test_agents_keeps_the_test_mongo_on_27019() -> None:
    assert "## Local MongoDB" in AGENTS
    for needle in ("mf-mongo", "27019", "moneyflow_test", "tools/local", "deploy/"):
        assert needle in AGENTS, needle
    assert "Tests never use `moneyflow_dev`" in AGENTS
    assert "## Local Postgres" not in AGENTS
    assert "## Which Postgres" not in AGENTS


def test_readme_has_claude_code_mcp_line() -> None:
    assert "claude mcp add moneyflow" in README
    assert "uv run --directory" in README


def test_mcp_line_points_at_the_local_mongodb() -> None:
    line = next(line for line in README.splitlines() if "claude mcp add moneyflow" in line)
    assert "mongodb://127.0.0.1:27018/moneyflow_dev" in line
    assert "postgresql://" not in line


def test_readme_says_mf_old_repo_is_required_in_env() -> None:
    line = next(line for line in README.splitlines() if "`MF_OLD_REPO`" in line and ".env" in line)
    assert "local.sh refuses" in line


def test_readme_has_the_run_the_app_locally_section() -> None:
    assert "## Run the app locally" in README
    section = README.split("## Run the app locally", 1)[1].split("\n## ", 1)[0]
    assert "./local.sh up" in section
    assert "http://127.0.0.1:8765" in section


def test_the_docs_say_how_serve_is_started_and_have_no_write_token() -> None:
    for needle in ("-m moneyflow serve", "MONEYFLOW_AUTH=local", "MONEYFLOW_AUTH=iap", "MONEYFLOW_IAP_AUDIENCE",
                   "MONEYFLOW_PEOPLE"):
        assert needle in README, needle
    for name, text in (("README.md", README), (".env.example", (ROOT / ".env.example").read_text())):
        assert "MF_WRITE_TOKEN" not in text, name
