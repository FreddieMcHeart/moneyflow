#!/usr/bin/env bash
# Checks a built image. Needs no database. Usage: deploy/check-image.sh <image>
set -euo pipefail

image="${1:?usage: deploy/check-image.sh <image>}"
docker="${DOCKER:-docker}"
name="moneyflow-check-$$-$RANDOM"
# nothing listens there: none of the checks may need a database
db="MONEYFLOW_DATABASE_URL=mongodb://db.invalid:27017/moneyflow"

cleanup() { "$docker" rm -f "$name" >/dev/null 2>&1 || true; }
trap cleanup EXIT

fail() {
  echo "FAIL: $*" >&2
  if "$docker" inspect "$name" >/dev/null 2>&1; then "$docker" logs "$name" 2>&1 | tail -n 20 >&2; fi
  exit 1
}

uid="$("$docker" run --rm --name "$name" --entrypoint id "$image" -u)"
[ "$uid" = 10001 ] || fail "user id is $uid, not 10001"
echo "ok: user id 10001"

# detached and polled, so an image that starts serving fails instead of hanging
"$docker" run -d --name "$name" -e "$db" "$image" >/dev/null
running=true
for _ in $(seq 30); do
  running="$("$docker" inspect -f '{{.State.Running}}' "$name")"
  [ "$running" = false ] && break
  sleep 1
done
[ "$running" = false ] || fail "still running without a sign-in mode"
code="$("$docker" inspect -f '{{.State.ExitCode}}' "$name")"
[ "$code" = 2 ] || fail "without settings it exited $code, not 2"
# exit 2 has other causes too: it must be the missing sign-in mode, so the image sets none
[[ "$("$docker" logs "$name" 2>&1)" == *"set MONEYFLOW_AUTH"* ]] || fail "it did not ask for MONEYFLOW_AUTH"
echo "ok: exits 2 without settings"
cleanup

"$docker" run -d --name "$name" -p 127.0.0.1::8080 -e "$db" \
  -e MONEYFLOW_AUTH=iap \
  -e MONEYFLOW_IAP_AUDIENCE=/projects/1/locations/x/services/y \
  -e MONEYFLOW_PEOPLE=nobody@example.invalid \
  "$image" >/dev/null
address="$("$docker" port "$name" 8080/tcp | head -n 1)" || fail "it stopped, so there is no port"
page=""
for _ in $(seq 30); do
  page="$(curl -fsS --max-time 5 "http://$address/" 2>/dev/null)" && break
  sleep 1
done
[[ "$page" == *'<div id="root">'* ]] || fail "/ did not give the page"
script="$(grep -o '/assets/[^"]*\.js' <<<"$page" | head -n 1)" || fail "the page names no script"
# a missing file may answer with the page itself, so look at the type
type="$(curl -sS --max-time 5 -o /dev/null -w '%{content_type}' "http://$address$script")"
[[ "$type" == *javascript* ]] || fail "$script came as '$type'"
echo "ok: / gives the page and its script"

for want in "icon image/svg+xml" "apple-touch-icon image/png"; do
  icon="$(sed -n 's/.*<link rel="'"${want% *}"'"[^>]*href="\([^"]*\)".*/\1/p' <<<"$page")"
  [ -n "$icon" ] || fail "the page names no ${want% *}"
  type="$(curl -sS --max-time 5 -o /dev/null -w '%{content_type}' "http://$address$icon")"
  [[ "$type" == "${want#* }"* ]] || fail "$icon came as '$type'"
done
echo "ok: the icons come as pictures"

status="$(curl -sS --max-time 5 -o /dev/null -w '%{http_code}' "http://$address/api/months")"
[ "$status" = 401 ] || fail "/api/months answered $status, not 401"
echo "ok: /api/months answers 401"
