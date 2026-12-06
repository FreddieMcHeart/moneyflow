"""read_category_colours (MF-15/T1): the optional `colour` of each data/categories.yaml entry. Mock names only."""

import textwrap
from pathlib import Path

import pytest

from tools.import_old.read import read_categories, read_category_colours


def _yaml(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "categories.yaml"
    path.write_text(textwrap.dedent(body))
    return path


def test_a_quoted_lower_case_hex_is_read_and_an_entry_without_the_key_is_left_out(tmp_path):
    path = _yaml(tmp_path, """\
        categories:
          - name: Food
            colour: "#e8a87c"
          - name: Rent
          - name: Transport
            colour: "#9ccc9c"
        """)
    assert read_category_colours(path) == {"Food": "#e8a87c", "Transport": "#9ccc9c"}
    assert read_categories(path) == frozenset({"Food", "Rent", "Transport"})


@pytest.mark.parametrize(
    "value",
    ["null", '"#E8A87C"', '"e8a87c"', '"#e8a87"', '"#e8a87cc"', '"red"', "123", "#e8a87c"],
    ids=["null", "upper-case", "no-hash", "five-digits", "seven-digits", "name", "number", "unquoted-comment"],
)
def test_a_bad_colour_value_names_the_category(tmp_path, value):
    path = _yaml(tmp_path, f"""\
        categories:
          - name: Food
            colour: "#e8a87c"
          - name: Rent
            colour: {value}
        """)
    with pytest.raises(ValueError, match="Rent"):
        read_category_colours(path)
