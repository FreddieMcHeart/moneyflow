"""Rule 6: the committed Penpot export and tokens.css must agree (no Penpot access needed)."""

import json
from pathlib import Path

import tools.penpot_tokens as mod

ROOT = Path(__file__).resolve().parents[2]
EXPORT = ROOT / "web/src/styles/penpot-tokens.json"
CSS = ROOT / "web/src/styles/tokens.css"


def _sets():
    assert EXPORT.exists(), f"{EXPORT} is missing: run the reader on the main Penpot file and save its result there"
    return mod.load_sets(json.loads(EXPORT.read_text()))


def test_every_token_and_var_is_accounted_for():
    sets = _sets()
    assert mod.coverage_errors(CSS.read_text(), sets, mod.HAND_VARS) == []


def test_tokens_css_equals_the_committed_export():
    sets = _sets()
    css = CSS.read_text()
    assert mod.apply(css, sets) == css
