"""Synthetic CSS and tokens only; nothing here reads the real tokens.css."""

import json

import pytest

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


def test_no_new_vars_for_tokens_without_one():
    out = apply(CSS, sets(dark={"radius.r-card": "14", "font-size.h2": "14", "color.new": "#123456"}))
    assert out == CSS


def test_equal_spelling_keeps_css_text():
    out = apply(CSS, sets(light={"color.ghost": "rgba(0,0,0,.04)", "radius.r-card": "14px"}))
    assert out == CSS


def test_number_gets_px():
    assert "--r-card: 9px;" in apply(CSS, sets(light={"radius.r-card": "9"}))


def test_nested_penpot_export_loads():
    data = {"light": {"color": {"ink": {"$value": "#171519", "$type": "color"}}},
            "dark": {"color": {"ink": {"$value": "#f7f6f7", "$type": "color"}}},
            "$themes": [], "$metadata": {"tokenSetOrder": ["light", "dark"]}}
    assert load_sets(data) == {"light": {"color.ink": "#171519"}, "dark": {"color.ink": "#f7f6f7"}}


def test_flat_dump_loads():
    data = {"sets": {"light": {"color.ink": {"type": "color", "value": "#1"}},
                     "dark": {"color.ink": {"type": "color", "value": "#2"}}}}
    assert load_sets(data) == {"light": {"color.ink": "#1"}, "dark": {"color.ink": "#2"}}


def test_missing_set_fails():
    with pytest.raises(SystemExit):
        load_sets({"light": {}})


def _files(tmp_path, light=None):
    css = tmp_path / "tokens.css"
    css.write_text(CSS)
    exp = tmp_path / "export.json"
    s = sets(light=light)
    exp.write_text(json.dumps({k: {n: {"$value": v} for n, v in d.items()} for k, d in s.items()}))
    return css, exp


def test_check_exits_1_on_diff_and_writes_nothing(tmp_path):
    css, exp = _files(tmp_path, light={"color.ink": "#000000"})
    assert main([str(exp), "--css", str(css), "--check"]) == 1
    assert css.read_text() == CSS


def test_check_exits_0_when_equal(tmp_path):
    css, exp = _files(tmp_path)
    assert main([str(exp), "--css", str(css), "--check"]) == 0


def test_write_updates_file(tmp_path):
    css, exp = _files(tmp_path, light={"color.ink": "#000000"})
    assert main([str(exp), "--css", str(css)]) == 0
    assert "--ink: #000000;" in css.read_text()
