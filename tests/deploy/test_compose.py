"""deploy/compose.yml: the one MongoDB service, a pinned tag, data under .local/, no literal secrets."""

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
COMPOSE = ROOT / "deploy" / "compose.yml"
ENV_EXAMPLE = ROOT / ".env.example"


def _compose() -> dict:
    return yaml.safe_load(COMPOSE.read_text())


def test_only_mongo_exists_and_project_name_has_a_default():
    compose = _compose()
    assert set(compose["services"]) == {"mongo"}
    assert compose["name"] == "${MF_COMPOSE_PROJECT:-moneyflow-local}"
    assert "volumes" not in compose, "no named volumes"


def test_images_are_pinned():
    for service in _compose()["services"].values():
        _, _, tag = service["image"].partition(":")
        assert tag and tag != "latest", service["image"]


def test_no_literal_password_in_compose():
    for line in COMPOSE.read_text().splitlines():
        if re.search(r"PASS", line):
            assert "${" in line, line


def test_compose_has_no_postgres_or_metabase_left():
    text = (COMPOSE.read_text() + ENV_EXAMPLE.read_text()).lower()
    for word in ("postgres", "metabase", "5434", "mf_pg_port", "mf_mb_port", "mf_reader", "mb_admin", "mb_db"):
        assert word not in text, word


def test_env_example_lists_every_variable():
    text = ENV_EXAMPLE.read_text()
    for name in ("MF_MONGO_PORT",):
        assert re.search(rf"^{name}=", text, re.M), name


def test_env_example_names_the_optional_variables():
    text = ENV_EXAMPLE.read_text()
    for name in ("MF_COMPOSE_PROJECT", "MF_WEB_PORT"):
        assert re.search(rf"^#?\s*{name}=", text, re.M), name


def test_published_ports_are_bound_to_loopback_only():
    for name, service in _compose()["services"].items():
        for port in service.get("ports", []):
            assert port.startswith("127.0.0.1:"), (name, port)


def _mongo() -> dict:
    return _compose()["services"].get("mongo", {})


def test_mongo_tag_matches_ci():
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text()
    match = re.search(r"docker run .* (mongo:\d+\.\d+\.\d+)", ci)
    assert match, "ci.yml has no pinned mongo image"
    assert _mongo().get("image") == match.group(1)


def test_mongo_runs_a_replica_set():
    assert _mongo().get("command") == ["--replSet", "rs0", "--bind_ip_all"]


def test_mongo_data_dir_comes_from_the_launcher_and_fails_loudly_without_it():
    volumes = _mongo().get("volumes", [])
    assert len(volumes) == 1
    assert volumes[0].startswith("${MF_MONGO_DATA:?") and volumes[0].endswith(":/data/db")
    assert not any("../.local" in v for v in volumes)


def test_mongo_port_is_loopback_27018_by_default():
    assert _mongo().get("ports") == ["127.0.0.1:${MF_MONGO_PORT:-27018}:27017"]


def test_mongo_healthcheck_initiates_the_replica_set():
    test = _mongo().get("healthcheck", {}).get("test", "")
    command = test if isinstance(test, str) else " ".join(test)
    for part in ("rs.status().ok", "rs.initiate", "_id:'rs0'", "host:'localhost:27017'", "isWritablePrimary"):
        assert part in command, part


def test_mongo_has_no_auth():
    assert "MONGO_INITDB" not in COMPOSE.read_text()
    assert "--auth" not in " ".join(_mongo().get("command", []))
