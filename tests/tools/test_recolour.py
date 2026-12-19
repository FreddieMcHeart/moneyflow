"""tools.recolour: apply an approved name -> colour file to the stored categories, check the store against it."""

import json
import re
from pathlib import Path

import pytest

from moneyflow.storage import store
from tools.recolour.__main__ import main

MF35 = Path(__file__).resolve().parents[2] / "tools" / "recolour" / "mf35.json"
PATTERN = re.compile(r"^#[0-9a-f]{6}$")
APPROVED = {"Bills":"#6aa9ed","Taxes":"#8ca0bb","Vehicle":"#8be3df","Drift":"#c4db9e","Health":"#e5848c","Food":"#f7e082","Gadgets":"#33b5da","Clothes":"#f7bce4","Entertainment":"#d4c8fe","Cafe":"#e28c61","Harmful Habits":"#bba442","Charity":"#d686bd","Investments":"#60bb83","Credit":"#aa95e8","Hygiene":"#febec1","Home":"#a4cdfb","Pets":"#f7c3aa","Other":"#c9c6cc","Income":"#a4e2b9","Transport":"#1abcb8","Debts":"#90def9","Cash":"#a4e2b9"}  # fmt: skip


def _seed(conn, colours: dict[str, str | None]) -> None:
    conn.db.categories.delete_many({})
    for name in colours:
        store.add_category(conn, name)
    for name, colour in colours.items():
        if colour is not None:
            store.set_category_colour(conn, name, colour)


def _file(tmp_path, content) -> Path:
    path = tmp_path / "colours.json"
    path.write_text(content if isinstance(content, str) else json.dumps(content))
    return path


def _docs(conn) -> list[dict]:
    return list(conn.db.categories.find({}).sort("_id"))


def _refused(store_conn, store_url, tmp_path, content, capsys, expect_in_err=()):
    before = _docs(store_conn)
    with pytest.raises(SystemExit) as exc:
        main(["apply", str(_file(tmp_path, content)), "--db", store_url])
    assert exc.value.code == 2
    err = capsys.readouterr().err
    for fragment in expect_in_err:
        assert fragment in err
    assert _docs(store_conn) == before


def test_apply_writes_only_the_differing_categories(store_conn, store_url, tmp_path, capsys):
    _seed(store_conn, {"Alpha": "#111111", "Beta": "#222222"})
    path = _file(tmp_path, {"Alpha": "#111111", "Beta": "#333333"})
    assert main(["apply", str(path), "--db", store_url]) == 0
    assert "changed 1 of 2" in capsys.readouterr().out
    assert store.load_category_colours(store_conn) == {"Alpha": "#111111", "Beta": "#333333"}


def test_apply_second_run_changes_nothing(store_conn, store_url, tmp_path, capsys):
    _seed(store_conn, {"Alpha": "#111111", "Beta": "#222222"})
    path = _file(tmp_path, {"Alpha": "#aaaaaa", "Beta": "#bbbbbb"})
    main(["apply", str(path), "--db", store_url])
    capsys.readouterr()
    after_first = _docs(store_conn)
    assert after_first and after_first[0]["colour"] == "#aaaaaa"
    main(["apply", str(path), "--db", store_url])
    assert "changed 0 of 2" in capsys.readouterr().out
    assert _docs(store_conn) == after_first


def test_apply_refuses_a_non_object_file(store_conn, store_url, tmp_path, capsys):
    _seed(store_conn, {"Alpha": "#111111"})
    _refused(store_conn, store_url, tmp_path, ["Alpha", "#222222"], capsys)


def test_apply_refuses_a_non_string_value(store_conn, store_url, tmp_path, capsys):
    _seed(store_conn, {"Alpha": "#111111", "Beta": "#222222"})
    _refused(store_conn, store_url, tmp_path, {"Alpha": "#333333", "Beta": 5}, capsys, ("Beta",))


def test_apply_refuses_an_upper_case_hex(store_conn, store_url, tmp_path, capsys):
    _seed(store_conn, {"Alpha": "#111111", "Beta": "#222222"})
    _refused(store_conn, store_url, tmp_path, {"Alpha": "#333333", "Beta": "#ABCDEF"}, capsys, ("Beta",))


def test_apply_refuses_a_short_hex(store_conn, store_url, tmp_path, capsys):
    _seed(store_conn, {"Alpha": "#111111", "Beta": "#222222"})
    _refused(store_conn, store_url, tmp_path, {"Alpha": "#333333", "Beta": "#abc"}, capsys, ("Beta",))


def test_apply_refuses_a_name_missing_in_the_store(store_conn, store_url, tmp_path, capsys):
    _seed(store_conn, {"Alpha": "#111111"})
    _refused(store_conn, store_url, tmp_path, {"Alpha": "#333333", "Gamma": "#444444"}, capsys, ("Gamma",))


def test_apply_refuses_a_stored_name_missing_in_the_file(store_conn, store_url, tmp_path, capsys):
    _seed(store_conn, {"Alpha": "#111111", "Beta": "#222222"})
    _refused(store_conn, store_url, tmp_path, {"Alpha": "#333333"}, capsys, ("Beta",))


def test_apply_without_a_database_exits_2(tmp_path, monkeypatch):
    monkeypatch.delenv("MONEYFLOW_DATABASE_URL", raising=False)
    with pytest.raises(SystemExit) as exc:
        main(["apply", str(_file(tmp_path, {"Alpha": "#111111"}))])
    assert exc.value.code == 2


def test_check_with_no_differences_exits_0(store_conn, store_url, tmp_path, capsys):
    _seed(store_conn, {"Alpha": "#111111", "Beta": "#222222"})
    assert main(["check", str(_file(tmp_path, {"Alpha": "#111111", "Beta": "#222222"})), "--db", store_url]) == 0
    assert "0 differences" in capsys.readouterr().out


def test_check_reports_a_differing_colour(store_conn, store_url, tmp_path, capsys):
    _seed(store_conn, {"Alpha": "#111111", "Beta": "#222222"})
    rc = main(["check", str(_file(tmp_path, {"Alpha": "#111111", "Beta": "#333333"})), "--db", store_url])
    out = capsys.readouterr().out
    assert rc == 1
    assert "Beta: store #222222, file #333333" in out
    assert "1 differences" in out


def test_check_reports_a_colour_of_none(store_conn, store_url, tmp_path, capsys):
    _seed(store_conn, {"Alpha": None})
    rc = main(["check", str(_file(tmp_path, {"Alpha": "#111111"})), "--db", store_url])
    out = capsys.readouterr().out
    assert rc == 1
    assert "Alpha: store none, file #111111" in out
    assert "1 differences" in out


def test_check_reports_a_name_missing_in_the_store(store_conn, store_url, tmp_path, capsys):
    _seed(store_conn, {"Alpha": "#111111"})
    rc = main(["check", str(_file(tmp_path, {"Alpha": "#111111", "Gamma": "#444444"})), "--db", store_url])
    out = capsys.readouterr().out
    assert rc == 1
    assert "Gamma: missing in store" in out
    assert "1 differences" in out


def test_check_reports_a_name_missing_in_the_file(store_conn, store_url, tmp_path, capsys):
    _seed(store_conn, {"Alpha": "#111111", "Beta": "#222222"})
    rc = main(["check", str(_file(tmp_path, {"Alpha": "#111111"})), "--db", store_url])
    out = capsys.readouterr().out
    assert rc == 1
    assert "Beta: missing in file" in out
    assert "1 differences" in out


def test_mf35_file_holds_the_22_approved_colours():
    data = json.loads(MF35.read_text())
    assert data == APPROVED
    assert len(data) == 22
    assert all(PATTERN.match(v) for v in data.values())


def test_apply_refuses_a_file_that_is_not_json(store_conn, store_url, tmp_path, capsys):
    _seed(store_conn, {"Alpha": "#111111"})
    _refused(store_conn, store_url, tmp_path, "{bad", capsys)


def test_check_refuses_a_missing_file(store_conn, store_url, tmp_path):
    with pytest.raises(SystemExit) as exc:
        main(["check", str(tmp_path / "missing.json"), "--db", store_url])
    assert exc.value.code == 2


def test_apply_calls_set_category_colour_only_for_the_differing_category(
    store_conn, store_url, tmp_path, monkeypatch
):
    _seed(store_conn, {"Alpha": "#111111", "Beta": "#222222"})
    called = []
    real = store.set_category_colour

    def spy(conn, name, colour):
        called.append(name)
        return real(conn, name, colour)

    monkeypatch.setattr(store, "set_category_colour", spy)
    path = _file(tmp_path, {"Alpha": "#111111", "Beta": "#333333"})
    assert main(["apply", str(path), "--db", store_url]) == 0
    assert called == ["Beta"]


def test_check_last_line_is_exactly_the_difference_count(store_conn, store_url, tmp_path, capsys):
    _seed(store_conn, {"Alpha": "#111111", "Beta": "#222222"})
    main(["check", str(_file(tmp_path, {"Alpha": "#111111", "Beta": "#333333"})), "--db", store_url])
    assert capsys.readouterr().out.splitlines()[-1] == "1 differences"


def test_check_does_not_refuse_an_invalid_colour_value(store_conn, store_url, tmp_path, capsys):
    _seed(store_conn, {"Alpha": "#111111"})
    rc = main(["check", str(_file(tmp_path, {"Alpha": "#ZZZ"})), "--db", store_url])
    out = capsys.readouterr().out
    assert rc == 1
    assert "Alpha: store #111111, file #ZZZ" in out
