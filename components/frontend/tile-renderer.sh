#!/bin/bash
# Renders the basemap geometry of the tile archive that `current` points to and restarts when a data update
# switches `current`. The style is published under the archive version, so a request for any other version
# gets 404 and the frontend cache can never store tiles of one archive under the key of another.
set -eu
tiles=${TILES_DIR:-/data/tiles}
current_version() {
  node -e '
const m = JSON.parse(require("fs").readFileSync(process.argv[1], "utf8"));
if (m.schema_version !== 1 || !/^[0-9a-f]{64}$/.test(m.version)) process.exit(1);
process.stdout.write(m.version);
' "$tiles/current/manifest.json"
}

version=$(current_version)

work=/tmp/render
mkdir -p "$work"
cp -r /opt/render/fonts "$work/fonts"
cp /opt/render/style.json "$work/style.json"

write_config() {
  cat > "$work/config.json" <<EOF
{
  "options": {
    "paths": { "root": "$work", "fonts": "fonts", "styles": ".", "pmtiles": "$tiles/versions/$version" },
    "formatQuality": { "png": 90 },
    "maxSize": 512,
    "serveStaticMaps": false,
    "serveAllStyles": false,
    "serveAllFonts": true
  },
  "styles": { "$version": { "style": "style.json", "serve_rendered": true, "serve_data": false } },
  "data": { "local": { "pmtiles": "map.pmtiles" } }
}
EOF
}

write_config
/usr/src/app/docker-entrypoint.sh --config "$work/config.json" --bind 127.0.0.1 --port 8082 --silent &
renderer=$!
trap 'kill "$renderer" 2>/dev/null' TERM INT

while kill -0 "$renderer" 2>/dev/null; do
  sleep "${RELOAD_POLL_SECONDS:-30}"
  latest=$(current_version 2>/dev/null) || continue
  if [ "$latest" != "$version" ]; then
    version=$latest
    write_config
    kill -HUP "$renderer"
  fi
done