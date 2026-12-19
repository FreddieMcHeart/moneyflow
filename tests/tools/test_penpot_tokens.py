"""Synthetic CSS and tokens only; nothing here reads the real tokens.css."""

import json
import re

import pytest

import tools.penpot_tokens as mod
from tools.penpot_tokens import apply, load_sets, main

CSS = """/* header */
:root {
  --ink: #171519;
  --quiet: var(--ink); /* note */
  --pair: #f7c3aa;  --pair-b: #f7c3aa;
  --ghost: rgba(0, 0, 0, 0.04);
  --r-card: 14px;
  --font: "Inter", sans-serif;
  color-scheme: light;
}

:root[data-theme="dark"] {
  --ink: #f7f6f7;
  --quiet: var(--ink);
  --pair: #33241e;
}
"""


def sets(light=None, dark=None):
    base_l = {"color.ink": "#171519", "color.quiet": "#171519", "color.pair": "#f7c3aa",
              "color.pair-b": "#f7c3aa", "color.ghost": "#0000000a", "radius.r-card": "14"}
    base_d = {"color.ink": "#f7f6f7", "color.quiet": "#f7f6f7", "color.pair": "#33241e"}
    return {"light": {**base_l, **(light or {})}, "dark": {**base_d, **(dark or {})}}


def test_same_values_give_zero_diff():
    assert apply(CSS, sets()) == CSS


def test_literal_change_lands_in_its_own_block_only():
    out = apply(CSS, sets(dark={"color.pair": "#000000"}))
    assert out == CSS.replace("--pair: #33241e;", "--pair: #000000;")


def test_two_decls_on_one_line():
    out = apply(CSS, sets(light={"color.pair-b": "#111111"}))
    assert "--pair: #f7c3aa;  --pair-b: #111111;" in out


def test_var_kept_when_target_moves_with_it():
    out = apply(CSS, sets(light={"color.ink": "#222222", "color.quiet": "#222222"}))
    assert "--quiet: var(--ink); /* note */" in out
    assert "--ink: #222222;" in out


def test_var_replaced_when_token_parts_from_target():
    out = apply(CSS, sets(light={"color.quiet": "#333333"}))
    assert "--quiet: #333333; /* note */" in out


def test_dark_var_resolves_against_dark_block():
    out = apply(CSS, sets(dark={"color.ink": "#eeeeee", "color.quiet": "#eeeeee"}))
    assert out.count("--quiet: var(--ink);") == 2


def test_reference_token_becomes_var():
    out = apply(CSS, sets(light={"color.pair-b": "{color.pair}"}))
    assert "--pair-b: var(--pair);" in out


def test_no_new_vars_for_tokens_without_one(tmp_path, capsys):
    css, exp = _files(tmp_path, dark={"radius.r-card": "14", "font-size.h2": "14", "color.new": "#123456"})
    assert apply(CSS, sets(dark={"color.new": "#123456"})) == CSS
    assert _run([str(exp), "--css", str(css)]) == 2
    cap = capsys.readouterr()
    assert "color.new" in cap.out + cap.err
    assert css.read_text() == CSS


def test_equal_spelling_keeps_css_text():
    out = apply(CSS, sets(light={"color.ghost": "rgba(0,0,0,.04)", "radius.r-card": "14px"}))
    assert out == CSS


def test_number_gets_px():
    assert "--r-card: 9px;" in apply(CSS, sets(light={"radius.r-card": "9"}))


def test_number_type_token_is_written_unitless():
    css = CSS.replace("--r-card: 14px;", "--r-card: 14px;\n  --fs-scale: 1;\n  --donut-gap: 0;")
    data = {"light": {"font-size": {"scale": {"$value": "1.15", "$type": "number"}},
                      "number": {"donut-gap": {"$value": "4", "$type": "number"}},
                      "radius": {"r-card": {"$value": "14", "$type": "dimension"}}},
            "dark": {}}
    data["dark"] = data["light"]
    out = apply(css, load_sets(data))
    assert "--fs-scale: 1.15;" in out
    assert "--donut-gap: 4;" in out
    assert "--r-card: 14px;" in out


def test_nested_penpot_export_loads():
    data = {"light": {"color": {"ink": {"$value": "#171519", "$type": "color"}}},
            "dark": {"color": {"ink": {"$value": "#f7f6f7", "$type": "color"}}},
            "$themes": [], "$metadata": {"tokenSetOrder": ["light", "dark"]}}
    assert load_sets(data) == {"light": {"color.ink": "#171519"}, "dark": {"color.ink": "#f7f6f7"}}


def test_flat_dump_loads():
    data = {"sets": {"light": {"color.ink": {"type": "color", "value": "#1"}},
                     "dark": {"color.ink": {"type": "color", "value": "#2"}}}}
    assert load_sets(data) == {"light": {"color.ink": "#1"}, "dark": {"color.ink": "#2"}}


def _run(argv):
    """Exit code of main, whether it returns or calls sys.exit; a crash becomes a string."""
    try:
        return main(argv)
    except SystemExit as e:
        return e.code
    except Exception as e:  # noqa: BLE001
        return f"raised {type(e).__name__}"


def _files(tmp_path, light=None, dark=None, css_text=CSS, s=None):
    css = tmp_path / "tokens.css"
    css.write_text(css_text)
    exp = tmp_path / "export.json"
    s = s if s is not None else sets(light=light, dark=dark)
    exp.write_text(json.dumps({k: {n: {"$value": v} for n, v in d.items()} for k, d in s.items()}))
    return css, exp


def test_check_exits_1_on_diff_and_writes_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(mod, "HAND_VARS", {"light": {"font", "ghost"}, "dark": set()}, raising=False)
    css, exp = _files(tmp_path, light={"color.ink": "#000000"})
    assert main([str(exp), "--css", str(css), "--check"]) == 1
    assert css.read_text() == CSS


def test_check_exits_0_when_equal(tmp_path, monkeypatch):
    monkeypatch.setattr(mod, "HAND_VARS", {"light": {"font", "ghost"}, "dark": set()}, raising=False)
    css, exp = _files(tmp_path)
    assert main([str(exp), "--css", str(css), "--check"]) == 0


def test_write_updates_file(tmp_path, monkeypatch):
    monkeypatch.setattr(mod, "HAND_VARS", {"light": {"font", "ghost"}, "dark": set()}, raising=False)
    css, exp = _files(tmp_path, light={"color.ink": "#000000"})
    assert main([str(exp), "--css", str(css)]) == 0
    assert "--ink: #000000;" in css.read_text()


# ---- MF-33 T1: strict export (spec rules 2-6) ----------------------------------------

CSS2 = CSS.replace("  --font:", "  --fs-h2: 14px;\n  --soft: var(--ink);\n  --font:")
REPORT = r"^{s}: \d+ tokens, {b} board-only, {e} errors$"


def sets2(light=None, dark=None):
    return sets(light={"color.soft": "#171519", "font-size.h2": "14", **(light or {})}, dark=dark)


@pytest.fixture
def hand(monkeypatch):
    monkeypatch.setattr(mod, "HAND_VARS", {"light": {"font"}, "dark": set()}, raising=False)


def _report(out, s, b, e):
    return re.search(REPORT.format(s=s, b=b, e=e), out, re.M) is not None


def test_font_size_token_sets_fs_var():
    out = apply(CSS2, sets2(light={"font-size.h2": "16"}))
    assert "--fs-h2: 16px;" in out


def test_font_size_token_is_covered_by_fs_var(tmp_path, capsys, hand):
    css, exp = _files(tmp_path, css_text=CSS2, s=sets2())
    assert _run([str(exp), "--css", str(css), "--check"]) == 0
    assert _report(capsys.readouterr().out, "light", 0, 0)


def test_token_with_no_var_is_error_exit_2_nothing_written(tmp_path, capsys, hand):
    css, exp = _files(tmp_path, css_text=CSS2, s=sets2(light={"color.nope": "#123456", "color.ink": "#000000"}))
    assert _run([str(exp), "--css", str(css)]) == 2
    cap = capsys.readouterr()
    assert "color.nope" in cap.out + cap.err
    assert _report(cap.out, "light", 0, 1)
    assert css.read_text() == CSS2


def test_coverage_errors_names_token_with_no_var():
    errs = mod.coverage_errors(CSS2, sets2(light={"color.nope": "#123456"}), {"light": {"font"}, "dark": set()})
    assert len(errs) == 1 and "color.nope" in errs[0]


def test_coverage_error_exits_2_also_with_check(tmp_path, hand):
    css, exp = _files(tmp_path, css_text=CSS2, s=sets2(light={"color.nope": "#123456"}))
    assert _run([str(exp), "--css", str(css), "--check"]) == 2
    assert css.read_text() == CSS2


def test_cat_token_is_board_only(tmp_path, capsys, hand):
    css, exp = _files(tmp_path, css_text=CSS2, s=sets2(light={"color.cat-food": "#abcdef"}, dark={"color.cat-food": "#123456"}))
    assert _run([str(exp), "--css", str(css), "--check"]) == 0
    out = capsys.readouterr().out
    assert _report(out, "light", 1, 0) and _report(out, "dark", 1, 0)


def test_cat_prefix_is_listed_in_board_only():
    assert "color.cat-" in mod.BOARD_ONLY


def test_dark_token_without_dark_var_passes_when_equal_to_light(tmp_path, capsys, hand):
    dark = {"color.ghost": "#0000000a", "radius.r-card": "14", "font-size.h2": "14px"}
    css, exp = _files(tmp_path, css_text=CSS2, s=sets2(dark=dark))
    assert _run([str(exp), "--css", str(css), "--check"]) == 0
    assert _report(capsys.readouterr().out, "dark", 0, 0)


def test_dark_token_equal_to_light_var_resolved_in_dark_scope_passes(tmp_path, capsys, hand):
    # --soft: var(--ink) lives only in :root; the browser resolves --ink in dark scope (#f7f6f7)
    css, exp = _files(tmp_path, css_text=CSS2, s=sets2(dark={"color.soft": "#f7f6f7"}))
    assert _run([str(exp), "--css", str(css), "--check"]) == 0
    assert _report(capsys.readouterr().out, "dark", 0, 0)


def test_dark_token_differing_from_light_var_resolved_in_dark_scope_is_error(tmp_path, capsys, hand):
    s = sets2(dark={"color.soft": "#171519"})
    errs = mod.coverage_errors(CSS2, s, {"light": {"font"}, "dark": set()})
    assert len(errs) == 1 and "color.soft" in errs[0]
    css, exp = _files(tmp_path, css_text=CSS2, s=s)
    assert _run([str(exp), "--css", str(css)]) == 2
    assert _report(capsys.readouterr().out, "dark", 0, 1)


def test_dark_token_differing_from_light_literal_is_error():
    errs = mod.coverage_errors(CSS2, sets2(dark={"color.ghost": "#ff0000"}), {"light": {"font"}, "dark": set()})
    assert len(errs) == 1 and "color.ghost" in errs[0]


def test_var_outside_hand_vars_with_no_token_is_error():
    errs = mod.coverage_errors(CSS2, sets2(), {"light": set(), "dark": set()})
    assert len(errs) == 1 and "font" in errs[0]


def test_var_listed_in_hand_vars_is_fine_and_a_dark_var_is_checked_per_block():
    assert mod.coverage_errors(CSS2, sets2(), {"light": {"font"}, "dark": set()}) == []
    s = sets2()
    del s["dark"]["color.pair"]
    errs = mod.coverage_errors(CSS2, s, {"light": {"font"}, "dark": set()})
    assert len(errs) == 1 and "pair" in errs[0]


def test_coverage_errors_are_sorted_and_not_empty_strings():
    s = sets2(light={"color.zzz": "#1", "color.aaa": "#2"})
    errs = mod.coverage_errors(CSS2, s, {"light": {"font"}, "dark": set()})
    assert len(errs) == 2 and errs == sorted(errs) and all(errs)


def test_report_line_per_set_when_clean(tmp_path, capsys, hand):
    css, exp = _files(tmp_path, css_text=CSS2, s=sets2())
    assert _run([str(exp), "--css", str(css), "--check"]) == 0
    out = capsys.readouterr().out
    assert "light: 8 tokens, 0 board-only, 0 errors" in out
    assert "dark: 3 tokens, 0 board-only, 0 errors" in out


def test_missing_set_exits_2_with_message_on_stderr(tmp_path, capsys):
    exp = tmp_path / "export.json"
    exp.write_text(json.dumps({"light": {"color.ink": {"$value": "#1"}}}))
    css = tmp_path / "tokens.css"
    css.write_text(CSS)
    assert _run([str(exp), "--css", str(css)]) == 2
    cap = capsys.readouterr()
    assert "dark" in cap.err and cap.out == ""
    assert css.read_text() == CSS


def test_unreadable_json_exits_2_with_message_on_stderr(tmp_path, capsys):
    exp = tmp_path / "export.json"
    exp.write_text("{not json")
    css = tmp_path / "tokens.css"
    css.write_text(CSS)
    assert _run([str(exp), "--css", str(css)]) == 2
    assert capsys.readouterr().err.strip()
    assert css.read_text() == CSS


def test_no_argument_run_reads_default_export(tmp_path, monkeypatch, hand):
    css, exp = _files(tmp_path, css_text=CSS2, s=sets2(light={"color.ink": "#000000", "color.quiet": "#000000"}))
    monkeypatch.setattr(mod, "DEFAULT_EXPORT", exp)
    assert _run(["--css", str(css)]) == 0
    assert "--ink: #000000;" in css.read_text()



# ---- MF-33 T1 fix: a BOARD_ONLY prefix is board-only only when tokens.css has no var for it ----

CSS3 = CSS2.replace("  --font:", "  --cat-none: #cccccc;\n  --font:").replace(
    "  --pair: #33241e;\n", "  --pair: #33241e;\n  --cat-none: #444444;\n"
)
NONE = {"color.cat-none": "#cccccc"}
NONE_D = {"color.cat-none": "#444444"}


def test_cat_token_with_a_var_is_covered():
    errs = mod.coverage_errors(CSS3, sets2(light=NONE, dark=NONE_D), {"light": {"font"}, "dark": set()})
    assert errs == []


def test_cat_token_with_a_var_has_its_value_written():
    out = apply(CSS3, sets2(light={"color.cat-none": "#111111"}, dark={"color.cat-none": "#222222"}))
    assert "--cat-none: #111111;" in out and "--cat-none: #222222;" in out


def test_cat_token_with_a_var_and_new_value_makes_check_exit_1(tmp_path, hand):
    css, exp = _files(tmp_path, css_text=CSS3, s=sets2(light={"color.cat-none": "#111111"}, dark=NONE_D))
    assert main([str(exp), "--css", str(css), "--check"]) == 1
    assert css.read_text() == CSS3


def test_report_counts_only_cat_tokens_without_a_var(tmp_path, capsys, hand):
    css, exp = _files(tmp_path, css_text=CSS3, s=sets2(light=NONE, dark=NONE_D))
    assert _run([str(exp), "--css", str(css), "--check"]) == 0
    out = capsys.readouterr().out
    assert _report(out, "light", 0, 0) and _report(out, "dark", 0, 0)
    css, exp = _files(tmp_path, css_text=CSS3, s=sets2(light={**NONE, "color.cat-food": "#abcdef"}, dark=NONE_D))
    assert _run([str(exp), "--css", str(css), "--check"]) == 0
    out = capsys.readouterr().out
    assert _report(out, "light", 1, 0) and _report(out, "dark", 0, 0)


def test_missing_css_file_exits_2_naming_the_path(tmp_path, capsys):
    _, exp = _files(tmp_path)
    gone = tmp_path / "nope.css"
    assert _run([str(exp), "--css", str(gone)]) == 2
    assert str(gone) in capsys.readouterr().err


def test_css_without_root_block_exits_2_naming_the_block(tmp_path, capsys):
    css, exp = _files(tmp_path, css_text="body { color: red; }")
    assert _run([str(exp), "--css", str(css)]) == 2
    assert ":root {" in capsys.readouterr().err
