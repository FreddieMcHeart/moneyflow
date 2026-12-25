"""No tracked file names the old import, its tools or its .env variable; the changelog keeps the history."""

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORDS = ("MF_OLD_REPO", "tools.import_old", "tools.move_files", "tools.parity", "tools.adopt_overrides")


def test_no_tracked_file_names_the_old_import():
    listed = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, check=True, capture_output=True, text=True).stdout
    skipped = {"CHANGELOG.md", Path(__file__).relative_to(ROOT).as_posix()}
    named = {}
    for name in filter(None, listed.split("\0")):
        path = ROOT / name
        if name in skipped or not path.is_file():
            continue
        text = path.read_text(errors="ignore")
        found = [word for word in WORDS if word in text]
        if found:
            named[name] = found
    assert named == {}
