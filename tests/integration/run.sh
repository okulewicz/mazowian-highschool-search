#!/usr/bin/env bash
set -euo pipefail

tests="$(cd "$(dirname "$0")" && pwd)"
suffix="$(openssl rand -hex 6)"
volume="highschool-fixture-$suffix"
network="highschool-fixture-$suffix"
volume_created=0
network_created=0
cleanup() {
  if [[ "$network_created" == 1 ]]; then docker network rm "$network" >/dev/null; fi
  if [[ "$volume_created" == 1 ]]; then docker volume rm "$volume" >/dev/null; fi
}
trap cleanup EXIT
docker volume create "$volume" >/dev/null
volume_created=1
docker network create --internal "$network" >/dev/null
network_created=1
common=(--rm --network "$network"
  --mount "type=volume,source=$volume,target=/data"
  --mount "type=bind,source=$tests,target=/tests,readonly"
  --mount "type=bind,source=/var/run/docker.sock,target=/var/run/docker.sock"
  -e "DATA_VOLUME=$volume" -e "OTP_SMOKE_NETWORK=$network"
  -e "FRONTEND_IMAGE=${FRONTEND_IMAGE:-mazowian-highschool-local-frontend:latest}"
  -e "TILE_RENDERER_IMAGE=${TILE_RENDERER_IMAGE:-mazowian-highschool-local-tile-renderer:latest}"
  -e "E2E_IMAGE=${E2E_IMAGE:-mazowian-highschool-local-e2e:latest}" --entrypoint python)
update_image="${UPDATE_IMAGE:-mazowian-highschool-local-update:latest}"
if [[ $# -gt 0 ]]; then
  [[ "$1" =~ ^[a-f0-9]{32}$ ]] || { echo "Invalid snapshot ID" >&2; exit 1; }
  docker volume inspect mazowian-highschool-data >/dev/null
  docker run "${common[@]}" --mount type=volume,source=mazowian-highschool-data,target=/cache,readonly \
    -e "TEST_SNAPSHOT_ID=$1" "$update_image" /tests/cached.py
else
  docker run "${common[@]}" "$update_image" /tests/fixture.py
  docker run "${common[@]}" "$update_image" /tests/run.py
  docker run "${common[@]}" "$update_image" /tests/otp_reuse.py
fi
