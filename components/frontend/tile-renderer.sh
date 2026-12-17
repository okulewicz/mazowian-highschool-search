#!/bin/bash
# Renders the basemap of the tile archive that `current` points to when the container starts.
# The style is published under the archive version, so a request for any other version gets 404
# and the frontend cache can never store tiles of one archive under the key of another.
set -eu
tiles=/data/tiles
version=$(node -e '
const m = JSON.parse(require("fs").readFileSync(process.argv[1], "utf8"));
if (m.schema_version !== 1 || !/^[0-9a-f]{64}$/.test(m.version)) process.exit(1);
process.stdout.write(m.version);
' "$tiles/current/manifest.json")

work=/tmp/render
mkdir -p "$work"
cp -r /opt/render/fonts "$work/fonts"
cp /opt/render/style.json "$work/style.json"
cat > "$work/config.json" <<EOF
{
  "options": {
    "paths": { "root": "$work", "fonts": "fonts", "styles": ".", "pmtiles": "$tiles/versions/$version" },
    "formatQuality": { "png": 90 },
    "maxSize": 1024,
    "serveStaticMaps": true,
    "serveAllStyles": false,
    "serveAllFonts": false
  },
  "styles": { "$version": { "style": "style.json", "serve_rendered": true, "serve_data": false } },
  "data": { "local": { "pmtiles": "map.pmtiles" } }
}
EOF
NODE_PATH=/usr/src/app/node_modules node /usr/local/bin/tile-padder.js &
exec /usr/src/app/docker-entrypoint.sh --config "$work/config.json" --bind 127.0.0.1 --port 8082 --silent
