"""Rebuild artifacts from a chosen cached snapshot, without downloading data."""

import json
import os
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, "/app")
from routing.build_graph import build
from tiles.generate import run_generation

snapshot_id = os.environ["TEST_SNAPSHOT_ID"]
if not re.fullmatch(r"[a-f0-9]{32}", snapshot_id):
    raise ValueError("TEST_SNAPSHOT_ID must be a snapshot ID")

source = Path("/cache/transport/snapshots") / snapshot_id
manifest = json.loads((source / "manifest.json").read_text(encoding="utf-8"))
if manifest.get("snapshot_id") != snapshot_id:
    raise ValueError("Cached snapshot does not match the selected ID")

root = Path("/data")
destination = root / "transport/snapshots" / snapshot_id
destination.parent.mkdir(parents=True)
shutil.copytree(source, destination)
build(root / "transport", root / "routing", snapshot_path=destination)
osm = next(item for item in manifest["sources"] if item["kind"] == "osm")
run_generation(destination / "mazowieckie.osm.pbf", osm["sha256"], root / "tiles",
               osm["source_url"], osm["retrieved_at"])
print(f"Cached snapshot {snapshot_id} passed graph and tile generation.")
