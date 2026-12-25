#!/usr/bin/env bash
# Quality gates, in order. Stops at the first failure. CI runs "fast" and "mutation" as two jobs.
# ub tools (crapper, dryer, mutator) live outside the repo: UB_TOOLS, default ~/dev/ub-tools.
set -euo pipefail
cd "$(dirname "$0")"
UB="${UB_TOOLS:-$HOME/dev/ub-tools}"
ROOT="$PWD"
MODE="${1:-all}"
case "$MODE" in all|fast|mutation) ;; *) echo "usage: ./check.sh [fast|mutation]" >&2; exit 2;; esac

if [ "$MODE" != mutation ]; then
echo "== gate 1/5: pytest"
# The one test run also records the coverage that gate 3 scores, so the suite does not run twice.
cov="$ROOT/target/coverage/python"
rm -rf "$cov"
mkdir -p "$cov"
uv run coverage run --data-file="$cov/.coverage" --source=src -m pytest -q
uv run coverage lcov -q --data-file="$cov/.coverage" -o "$cov/lcov.info"

echo "== gate 2/5: import contracts"
uv run lint-imports

echo "== gate 3/5: CRAP < 10 per function"
# --threshold exits 2 when the worst score is HIGHER than N; 9.99 makes a score of exactly 10 fail.
"$UB/crapper/crapper" --root "$ROOT" --use-existing-coverage --threshold 9.99 src

echo "== gate 4/5: duplication, similarity >= 0.8"
dup_out="$("$UB/dryer/dryer" --root "$ROOT" --threshold 0.8 src)"
echo "$dup_out"
if grep -q '^DUPLICATE' <<<"$dup_out"; then
    echo "FAIL duplication gate: dryer reported DUPLICATE candidates" >&2
    exit 1
fi
fi

if [ "$MODE" != fast ]; then
echo "== gate 5/5: mutation testing on src/moneyflow/core"
# --no-coverage: coverage.py marks no hit on the later lines of a multi-line expression, so mutants there were skipped
# as "uncovered". Without the filter every mutant runs, and the gate needs no full pytest run and no MongoDB.
mut_out="$(mktemp)"
trap 'rm -f "$mut_out"' EXIT
"$UB/mutator/mutator" --root "$ROOT" --no-coverage --mutate-all \
    --test-command "$ROOT/.venv/bin/python -m pytest -q -x tests/core tests/test_core_stdlib_only.py" \
    src/moneyflow/core | tee "$mut_out"
# mutator exits 0 when it ran no mutant, so a run that kills nothing has to fail here.
killed="$(awk '$1 == "Total" {print $2}' "$mut_out")"
if [ "${killed:-0}" -eq 0 ]; then
    echo "FAIL mutation gate: 0 mutants killed, the run checked nothing" >&2
    exit 1
fi
fi

echo "== gates passed ($MODE)"
