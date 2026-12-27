#!/usr/bin/env bash
# Fails when the newest successful run of the moneyflow-bank job is too old, or there is none.
# A failed run and a running one are not successes.
# Usage: [MAX_AGE_HOURS=36] deploy/gcp/check-bank-load.sh PROJECT REGION
set -euo pipefail

fail() {
  echo "FAIL: $*" >&2
  exit 1
}

[ $# -eq 2 ] || fail "usage: check-bank-load.sh PROJECT REGION"
project="$1"
region="$2"
max_hours="${MAX_AGE_HOURS:-36}"
[[ "$max_hours" =~ ^[0-9]{1,6}$ ]] || fail "MAX_AGE_HOURS must be a whole number, not '$max_hours'"
max_hours=$((10#$max_hours))

errors="$(mktemp)"
trap 'rm -f "$errors"' EXIT
why() { head -n 1 "$errors"; }

runs="$(gcloud run jobs executions list --job=moneyflow-bank --region="$region" \
  --project="$project" --format=json 2>"$errors")" ||
  fail "can't read the runs of moneyflow-bank in $project: $(why)"
# seconds since the newest successful run ended, or "none"
age="$(jq -r '
  [.[] | select(any(.status.conditions[]?; .type == "Completed" and .status == "True"))
       | .status.completionTime | sub("\\.[0-9]+Z$"; "Z") | fromdateiso8601]
  | if length == 0 then "none" else (now - max | floor) end' <<<"$runs" 2>/dev/null)" ||
  fail "can't read the runs of moneyflow-bank in $project: the answer isn't the expected JSON"
[ -n "$age" ] || fail "can't read the runs of moneyflow-bank in $project: the answer is empty"
[ "$age" != none ] || fail "no successful load in $project"

hours=$((age / 3600))
# ok only inside the if: an error in the arithmetic must end in the failure below
if [ "$age" -lt $((max_hours * 3600)) ]; then
  echo "ok: the newest successful load is ${hours}h old"
  exit 0
fi
fail "the newest successful load is ${hours}h old, the limit is ${max_hours}h"
