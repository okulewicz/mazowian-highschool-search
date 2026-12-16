#!/bin/sh
# Serve a verified copy of the published index; never let Photon create an
# empty one. Photon's embedded OpenSearch writes into its data directory, so
# the immutable published index is copied to a writable work directory.
set -eu
index="${GEOCODER_INDEX_DIR:-/data/geocoder/current}"
work="${GEOCODER_WORK_DIR:-/work}"
manifest="$index/manifest.json"
if [ ! -s "$manifest" ] || [ ! -d "$index/photon_data" ]; then
    echo "geocoder: no published index at $index; run the index build job first" >&2
    exit 1
fi
if [ -n "${GEOCODER_EXPECTED_MANIFEST:-}" ]; then
    if [ ! -r "$GEOCODER_EXPECTED_MANIFEST" ] || ! cmp -s "$manifest" "$GEOCODER_EXPECTED_MANIFEST"; then
        echo "geocoder: image manifest does not match the release data bundle" >&2
        exit 1
    fi
fi
field() { sed -n "s/^ *\"$1\": *\"\\([^\"]*\\)\".*/\\1/p" "$manifest" | head -n 1; }
version="$(field version)"
expected="$(field index_sha256)"
if [ -z "$version" ] || [ -z "$expected" ]; then
    echo "geocoder: manifest lacks version or index_sha256" >&2
    exit 1
fi
actual="$(cd "$index/photon_data" && find . -type f | LC_ALL=C sort | xargs -d '\n' sha256sum | sha256sum | cut -d' ' -f1)"
if [ "$actual" != "$expected" ]; then
    echo "geocoder: index checksum mismatch (expected $expected, got $actual)" >&2
    exit 1
fi
if [ -n "${GEOCODER_EXPECTED_MANIFEST:-}" ] || [ "$(cat "$work/.version" 2>/dev/null || true)" != "$version" ]; then
    rm -rf "$work/photon_data" "$work/.version"
    cp -a "$index/photon_data" "$work/photon_data"
    echo "$version" > "$work/.version"
fi
chmod -R u+rwX "$work/photon_data"
# shellcheck disable=SC2086
exec java ${JAVA_OPTS:-} -jar /opt/photon/photon.jar serve \
    -data-dir "$work" -listen-ip 0.0.0.0 -listen-port 2322 \
    -languages pl,en -default-language pl "$@"
