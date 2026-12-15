#!/bin/sh
set -eu

refresh_graph_manifest() {
    source=/data/routing/active/graph-manifest.json
    target=/var/run/graph-manifest.json
    temporary=/var/run/graph-manifest.tmp
    if [ ! -r "$source" ]; then
        rm -f "$target" "$temporary"
        return
    fi
    if ! cp "$source" "$temporary"; then
        rm -f "$target" "$temporary"
        echo "Cannot copy routing graph manifest" >&2
        return 1
    fi
    if ! chmod 644 "$temporary" || ! mv -f "$temporary" "$target"; then
        rm -f "$target" "$temporary"
        echo "Cannot publish routing graph metadata" >&2
        return 1
    fi
}

if ! refresh_graph_manifest; then
    echo "Routing graph metadata is unavailable" >&2
fi
(
    while sleep 1; do
        if ! refresh_graph_manifest; then
            echo "Routing graph metadata is unavailable" >&2
        fi
    done
) &
