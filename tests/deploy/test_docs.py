"""The docs a stranger follows: the pages exist, link to each other and keep saying what people depend on."""

import argparse
import re
from pathlib import Path

import pytest

from moneyflow import __main__ as cli
from moneyflow.services import entries, setup

ROOT = Path(__file__).resolve().parents[2]

PAGES = (
    "README.md", "docs/try.md", "docs/your-computer.md", "docs/setup.md", "docs/csv.md",
    "docs/living-with-it.md", "docs/architecture.md", "CONTRIBUTING.md", "AGENTS.md", ".env.example",
)
TEMPLATES = sorted(
    str(p.relative_to(ROOT)) for p in (ROOT / ".github").rglob("*")
    if p.is_file() and ("ISSUE_TEMPLATE" in p.parts or p.name == "pull_request_template.md")
)
LINKING = ("README.md", "CONTRIBUTING.md", "AGENTS.md", *sorted(
    {f"docs/{p.name}" for p in (ROOT / "docs").glob("*.md")} | {p for p in PAGES if p.startswith("docs/")}))
LINK = re.compile(r"\[(?:[^\[\]]|\[[^\]]*\])*\]\(\s*<?([^)\s>]+)>?[^)]*\)")
FENCE = re.compile(r"^```.*?^```", re.MULTILINE | re.DOTALL)


def _read(page: str) -> str:
    path = ROOT / page
    assert path.is_file(), f"the page {page} does not exist"
    return path.read_text(encoding="utf-8")


def _links(page: str) -> list[str]:
    return LINK.findall(FENCE.sub("", _read(page)))


def _local(page: str) -> list[tuple[str, Path, str]]:
    """(link, file it points at, part after #) of every relative link."""
    found = []
    for link in _links(page):
        if re.match(r"[a-z][a-z0-9+.-]*:", link):
            continue
        path, _, part = link.partition("#")
        found.append((link, ((ROOT / page).parent / path).resolve() if path else ROOT / page, part))
    return found


def _anchors(path: Path) -> set[str]:
    """The names GitHub gives the headings."""
    found: set[str] = set()
    for title in re.findall(r"^#{1,6}\s+(.*?)\s*$", FENCE.sub("", path.read_text(encoding="utf-8")), re.MULTILINE):
        title = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", title)
        slug = base = re.sub(r"[^\w\- ]", "", title.lower()).replace(" ", "-")
        number = 0
        while slug in found:
            number += 1
            slug = f"{base}-{number}"
        found.add(slug)
    return found


# ---------------------------------------------------------------- pages and links


@pytest.mark.parametrize("page", PAGES)
def test_the_page_exists(page: str) -> None:
    assert (ROOT / page).is_file(), f"the page {page} does not exist"


def test_there_are_issue_templates() -> None:
    assert [name for name in TEMPLATES if "ISSUE_TEMPLATE" in name]


@pytest.mark.parametrize("page", [p for p in PAGES if p.endswith(".md") and p != "README.md"])
def test_the_readme_links_to_the_page(page: str) -> None:
    assert (ROOT / page).resolve() in {target for _, target, _ in _local("README.md")}, f"README.md does not link to {page}"


@pytest.mark.parametrize("page", (*LINKING, "deploy/gcp/README.md"))
def test_every_relative_link_points_at_a_file_and_a_heading(page: str) -> None:
    broken = [
        link for link, target, part in _local(page)
        if not target.exists() or part and (target.suffix != ".md" or part not in _anchors(target))
    ]
    assert not broken, f"{page} has links that point nowhere: {broken}"


# ---------------------------------------------------------------- the README


def test_readme_is_short() -> None:
    count = len(_read("README.md").splitlines())
    assert count < 120, f"README.md has {count} lines, it must have fewer than 120"


@pytest.mark.parametrize("page", ["docs/try.md", "docs/your-computer.md", "deploy/gcp/README.md"])
def test_readme_names_the_way(page: str) -> None:
    assert (ROOT / page).resolve() in {target for _, target, _ in _local("README.md")}, f"README.md does not link to {page}"


def test_readme_says_the_cloud_page_is_a_reference() -> None:
    text = " ".join(_read("README.md").lower().split())
    assert "not a walkthrough" in text, "README.md does not say that deploy/gcp is a reference, not a walkthrough"


def test_readme_shows_a_picture() -> None:
    assert "docs/this-cycle.png" in _read("README.md"), "README.md has no picture docs/this-cycle.png"
    assert (ROOT / "docs/this-cycle.png").is_file(), "docs/this-cycle.png does not exist"


LIMITS = {
    "one-currency": ("one base currency", "uah", "usd"),
    "one-budget": ("one budget",),
    "bank": ("monobank", "csv"),
    "utc-day": ("utc",),
    "sign-in": ("google", "sign-in"),
    "language": ("english",),
}


@pytest.mark.parametrize("limit", LIMITS)
def test_readme_names_the_limit(limit: str) -> None:
    text = _read("README.md")
    assert "\n## Limits\n" in text, "README.md has no '## Limits' section"
    section = " ".join(text.split("\n## Limits\n", 1)[1].split("\n## ", 1)[0].lower().split())
    missing = [word for word in LIMITS[limit] if word not in section]
    assert not missing, f"the Limits section of README.md does not say: {missing}"


# ---------------------------------------------------------------- what moved out of the README


def test_your_computer_documents_the_local_environment() -> None:
    text = _read("docs/your-computer.md")
    for needle in ("## Local environment", "./local.sh up", "./local.sh stop", "./local.sh status",
                   "./local.sh refresh", ".local/", "127.0.0.1", "podman only",
                   "DOCKER_HOST", "ssh -L", "/run/podman/podman.sock"):
        assert needle in text, needle


@pytest.mark.parametrize("page", sorted({*LINKING} - {"CONTRIBUTING.md"}))
def test_docs_do_not_mention_metabase_or_the_local_postgres(page: str) -> None:
    text = _read(page)
    for word in ("metabase", "5434", "moneyflow_dev`, `metabase", "mf_reader", "MF_PG_PORT"):
        assert word.lower() not in text.lower(), (page, word)
    assert "## Which Postgres" not in text
    assert "tools/metabase" not in text and "deploy/metabase" not in text


def test_agents_keeps_the_test_mongo_on_27019() -> None:
    agents = _read("AGENTS.md")
    assert "## Local MongoDB" in agents
    for needle in ("mf-mongo", "27019", "moneyflow_test", "tools/local", "deploy/"):
        assert needle in agents, needle
    assert "Tests never use `moneyflow_dev`" in agents
    assert "## Local Postgres" not in agents
    assert "## Which Postgres" not in agents


def test_living_with_it_has_the_claude_code_mcp_line() -> None:
    text = _read("docs/living-with-it.md")
    assert "claude mcp add moneyflow" in text
    assert "uv run --directory" in text


def test_mcp_line_points_at_the_local_mongodb() -> None:
    lines = [line for line in _read("docs/living-with-it.md").splitlines() if "claude mcp add moneyflow" in line]
    assert lines, "docs/living-with-it.md has no 'claude mcp add moneyflow' line"
    assert "mongodb://127.0.0.1:27018/moneyflow_dev" in lines[0]
    assert "postgresql://" not in lines[0]


def test_your_computer_has_the_run_the_app_locally_section() -> None:
    text = _read("docs/your-computer.md")
    assert "## Run the app locally" in text
    section = text.split("## Run the app locally", 1)[1].split("\n## ", 1)[0]
    assert "./local.sh up" in section
    assert "http://127.0.0.1:8765" in section


def test_living_with_it_says_how_serve_is_started() -> None:
    text = _read("docs/living-with-it.md")
    for needle in ("-m moneyflow serve", "MONEYFLOW_AUTH=local", "MONEYFLOW_AUTH=iap", "MONEYFLOW_IAP_AUDIENCE",
                   "MONEYFLOW_PEOPLE"):
        assert needle in text, needle


@pytest.mark.parametrize("page", sorted({*LINKING, ".env.example"}))
def test_the_docs_have_no_write_token(page: str) -> None:
    assert "MF_WRITE_TOKEN" not in _read(page), page


# ---------------------------------------------------------------- facts of the code


SETUP_KEYS = sorted({*setup._FILE, *setup._PERSON, *setup._ACCOUNT})


@pytest.mark.parametrize("key", SETUP_KEYS)
def test_setup_page_names_the_key_of_the_setup_file(key: str) -> None:
    assert re.search(rf'[`"]{key}[`"]', _read("docs/setup.md")), f"docs/setup.md does not name the field `{key}`"


def _subcommands() -> list[str]:
    actions = cli._parser()._actions
    return sorted(next(a for a in actions if isinstance(a, argparse._SubParsersAction)).choices)


@pytest.mark.parametrize("command", _subcommands())
def test_the_docs_name_the_subcommand(command: str) -> None:
    pages = [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md"))]
    text = "\n".join(p.read_text(encoding="utf-8") for p in pages)
    assert re.search(rf"(moneyflow |`){command}(?![\w-])", text), f"no page names the command `{command}`"


def _local_variables() -> list[str]:
    """What ./local.sh reads from the settings: in tools/local and in the compose file, less what it sets itself."""
    code = "".join(p.read_text(encoding="utf-8") for p in sorted((ROOT / "tools/local").glob("*.py")))
    compose = (ROOT / "deploy/compose.yml").read_text(encoding="utf-8")
    read = set(re.findall(r'\b(?:env|environ)(?:\.get\(|\[|\s+or\s+\{\}\)\.get\()"([A-Z][A-Z0-9_]*)"', code))
    read |= set(re.findall(r"^[^#\n]*\$\{([A-Z][A-Z0-9_]*)", compose, re.MULTILINE))
    return sorted(read - set(re.findall(r'\{"([A-Z][A-Z0-9_]*)": str\(', code)))


@pytest.mark.parametrize("name", _local_variables())
def test_env_example_has_the_variable_local_sh_reads(name: str) -> None:
    assert re.search(rf"^\s*(#.*?)?\b{name}=", _read(".env.example"), re.MULTILINE), f".env.example does not list {name}="


@pytest.mark.parametrize("page", ["CONTRIBUTING.md", *TEMPLATES])
def test_an_outside_person_is_not_asked_for_a_task_id(page: str) -> None:
    found = re.findall(r"\bMF-(?:n\b|\d+)", _read(page))
    assert not found, f"{page} asks for a task id: {found}"


def test_living_with_it_lists_the_kinds_of_entries() -> None:
    listed = re.search(r"The kinds are (.*?)\.", _read("docs/living-with-it.md"), re.DOTALL)
    assert listed, "docs/living-with-it.md has no sentence 'The kinds are ...'"
    assert sorted(re.findall(r"`([a-z-]+)`", listed[1])) == sorted(entries.KINDS)


# ---------------------------------------------------------------- what a clean session stumbled on

def test_the_readme_says_how_to_load_a_csv_file():
    """An empty app sends people to the README for this."""
    text = _read("README.md")
    assert "bank-import --files" in text and "](docs/csv.md)" in text, "README.md has no command that loads a CSV file"


def test_the_update_steps_say_how_to_see_that_it_worked():
    text = _read("docs/living-with-it.md").split("\n## Update\n")[1].split("\n## ")[0]
    assert "moneyflow check" in text and "**Version**" in text, "Update does not say how to check the result"


def test_delete_everything_names_what_the_containers_leave():
    compose = (ROOT / "deploy" / "compose.yml").read_text()
    image = re.search(r"image: (\S+)", compose).group(1)
    project = re.search(r"MF_COMPOSE_PROJECT:-([\w-]+)", compose).group(1)
    page = (ROOT / "docs" / "living-with-it.md").read_text()
    section = page.split("## Delete everything", 1)[1].split("\n## ", 1)[0]
    for command in (
        f"docker rm -v {project}-mongo-1",
        f"docker network rm {project}_default",
        f"docker image rm {image}",
    ):
        assert command in section, command


def test_the_docs_say_how_to_check_that_the_container_tool_runs():
    section = _read("docs/your-computer.md").split("\n## What to install\n")[1].split("\n## ")[0]
    for command in ("docker info", "podman info", "systemctl start docker", "podman machine start"):
        assert f"`{command}`" in section or f"`sudo {command}`" in section, command


def test_back_up_and_restore_shows_what_the_commands_print():
    source = _read("src/moneyflow/copy_cli.py")
    section = _read("docs/living-with-it.md").split("\n## Back up and restore\n")[1].split("\n## ")[0]
    for word in ("saved", "loaded"):
        assert f'"{word} {{sum(counts.values())}} documents"' in source
        assert re.search(rf"`{word} \d+ documents`", section), word
    assert '"no differences"' in source and "`no differences`" in section


def test_gcp_page_sends_to_the_place_that_makes_a_copy_file() -> None:
    text = _read("deploy/gcp/README.md")
    part = text.split("### From a save-copy file", 1)[1].split("\n### ", 1)[0]
    assert "docs/living-with-it.md#back-up-and-restore" in part


def test_restore_reads_the_copy_before_it_empties_the_database() -> None:
    part = _read("docs/living-with-it.md").split("## Back up and restore", 1)[1].split("\n## ", 1)[0]
    check = part.index("load-copy ~/moneyflow.copy --check")
    assert check < part.index("your-computer.md#empty-the-database")
    assert "wrong passphrase, or the file is changed or cut" in part
