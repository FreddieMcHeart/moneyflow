#!/usr/bin/env bash
# Takes the place of deploy/check-image.sh in the commit of v0.0.1: the image must be broken in the planned way.
set -euo pipefail
image="${1:?usage: check-image.sh <image>}"
docker="${DOCKER:-docker}"
"$docker" run --rm --pull=never "$image" python -m moneyflow migrate
for args in "" "python -m moneyflow bank-load"; do
  # shellcheck disable=SC2086
  if "$docker" run --rm --pull=never "$image" $args; then echo "FAIL: '$args' succeeded" >&2; exit 1; fi
done
echo "ok: broken as planned"
