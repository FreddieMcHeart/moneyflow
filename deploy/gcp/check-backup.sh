#!/usr/bin/env bash
# Fails when billing is off or the newest ready backup is too old. Google Cloud reports neither.
# Usage: [MAX_AGE_HOURS=48] deploy/gcp/check-backup.sh PROJECT DATABASE
set -euo pipefail

fail() {
  echo "FAIL: $*" >&2
  exit 1
}

[ $# -eq 2 ] || fail "usage: check-backup.sh PROJECT DATABASE"
project="$1"
database="$2"
max_hours="${MAX_AGE_HOURS:-48}"
[[ "$max_hours" =~ ^[0-9]{1,6}$ ]] || fail "MAX_AGE_HOURS must be a whole number, not '$max_hours'"
max_hours=$((10#$max_hours))

errors="$(mktemp)"
trap 'rm -f "$errors"' EXIT
why() { head -n 1 "$errors"; }

billing="$(gcloud billing projects describe "$project" --format=json 2>"$errors")" ||
  fail "can't read the billing of $project: $(why)"
enabled="$(jq -r '.billingEnabled == true' <<<"$billing" 2>/dev/null)" ||
  fail "can't read the billing of $project: the answer isn't the expected JSON"
[ "$enabled" = true ] || fail "billing is off for $project"

backups="$(gcloud firestore backups list --project="$project" --format=json 2>"$errors")" ||
  fail "can't read the backups of $project: $(why)"
# seconds since the newest ready backup of this database, or "none"
age="$(jq -r --arg database "projects/$project/databases/$database" '
  [.[] | select(.database == $database and .state == "READY")
       | .snapshotTime | sub("\\.[0-9]+Z$"; "Z") | fromdateiso8601]
  | if length == 0 then "none" else (now - max | floor) end' <<<"$backups" 2>/dev/null)" ||
  fail "can't read the backups of $project: the answer isn't the expected JSON"
[ -n "$age" ] || fail "can't read the backups of $project: the answer is empty"
[ "$age" != none ] || fail "no ready backup of $database in $project"

hours=$((age / 3600))
# ok only inside the if: an error in the arithmetic must end in the failure below
if [ "$age" -lt $((max_hours * 3600)) ]; then
  echo "ok: billing is on, the newest backup of $database is ${hours}h old"
  exit 0
fi
fail "the newest backup of $database is ${hours}h old, the limit is ${max_hours}h"
