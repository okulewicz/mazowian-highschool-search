#!/bin/sh
set -eu

image=${FRONTEND_IMAGE:-mazowian-highschool-local-frontend:latest}
root=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
tmp=$(mktemp -d)
container=
volume=
cleanup() {
    if [ -n "$container" ]; then
        docker rm -f "$container" >/dev/null 2>&1 || true
    fi
    if [ -n "$volume" ]; then
        docker volume rm "$volume" >/dev/null 2>&1 || true
    fi
    rm -f "$tmp/cert.pem" "$tmp/key.pem" "$tmp/missing.log"
    rmdir "$tmp"
}
trap cleanup EXIT

TLS_CERT_FILE="$tmp/cert.pem" TLS_KEY_FILE="$tmp/key.pem" \
    docker compose -f "$root/docker-compose.release.yml" config --format json |
    python3 -c 'import json, sys
mounts = json.load(sys.stdin)["services"]["frontend"]["volumes"]
assert any(m["type"] == "tmpfs" and m["target"] == "/data/school-data" and m["read_only"] for m in mounts)
'

source_label=$(docker image inspect --format '{{ index .Config.Labels "org.opencontainers.image.source" }}' "$image")
if [ -n "$source_label" ] && [ "$source_label" != "<no value>" ]; then
    echo "Frontend image must not link its private package to a public source repository" >&2
    exit 1
fi

openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=localhost \
    -keyout "$tmp/key.pem" -out "$tmp/cert.pem" >/dev/null 2>&1

if docker run --rm \
    -v "$root/components/frontend/nginx-tls.conf:/etc/nginx/tls.conf:ro" \
    "$image" nginx -t >"$tmp/missing.log" 2>&1; then
    echo "TLS configuration unexpectedly accepted missing secrets" >&2
    exit 1
fi
if ! grep -q "cannot load certificate" "$tmp/missing.log"; then
    cat "$tmp/missing.log" >&2
    exit 1
fi

volume=$(docker volume create)
docker run --rm --entrypoint /bin/sh -v "$volume:/data" "$image" -c \
    'mkdir -p /data/school-data/current && echo synthetic > /data/school-data/current/schools.json'
container=$(docker run -d --network none \
    --mount "type=volume,source=$volume,target=/data,readonly" \
    --mount "type=tmpfs,destination=/data/school-data,readonly,tmpfs-mode=0555" \
    -v "$root/components/frontend/nginx-tls.conf:/etc/nginx/tls.conf:ro" \
    -v "$tmp/cert.pem:/run/secrets/tls_certificate:ro" \
    -v "$tmp/key.pem:/run/secrets/tls_private_key:ro" "$image")
for attempt in 1 2 3 4 5 6 7 8 9 10; do
    if docker run --rm --network "container:$container" \
        -v "$tmp/cert.pem:/cert.pem:ro" python:3.12-slim \
        python -c "import ssl, urllib.request, urllib.error
context = ssl.create_default_context(cafile='/cert.pem')
urllib.request.urlopen('https://localhost:8443/', context=context, timeout=2).read()
try:
    urllib.request.urlopen('https://localhost:8443/data/schools.json', context=context, timeout=2)
except urllib.error.HTTPError as error:
    assert error.code == 404
else:
    raise SystemExit('Masked catalog unexpectedly exposed')
" >/dev/null 2>&1; then
        exit 0
    fi
    sleep 1
done
echo "HTTPS frontend failed to become ready" >&2
docker logs "$container" >&2
exit 1
