#!/usr/bin/env python3
"""Add the missing ``coverage_hull`` to the published transport snapshot without downloading anything.

Snapshots refreshed before the WTP outline existed lack the field. The hull is recomputed from the
stored GTFS archive after its SHA-256 matches the manifest. The snapshot ID and every data file stay
the same, so graphs and geocoder indexes built from the snapshot remain valid; only manifest.json
changes, so a release review that binds the manifest checksum must be renewed.
"""

import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path

from refresh import _record_coverage


def backfill(snapshot_root):
    snapshot = (Path(snapshot_root) / "current").resolve(strict=True)
    manifest_path = snapshot / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    added = []
    for source in manifest["sources"]:
        if source.get("kind") != "static-gtfs" or "coverage_hull" in source:
            continue
        archive = snapshot / f"{source['id']}.gtfs.zip"
        if hashlib.sha256(archive.read_bytes()).hexdigest() != source.get("sha256"):
            raise ValueError(f"{archive.name} does not match the manifest checksum")
        source.update(_record_coverage(archive))
        added.append(source["id"])
    if not added:
        return []
    fd, temporary = tempfile.mkstemp(prefix=".manifest-", dir=snapshot)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as output:
            output.write(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")
        os.chmod(temporary, 0o444)
        os.replace(temporary, manifest_path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
    return added


if __name__ == "__main__":
    try:
        done = backfill(os.environ.get("SNAPSHOT_ROOT", "/data/transport"))
    except Exception as error:
        print(f"backfill failed: {error}", file=sys.stderr)
        sys.exit(1)
    print("added coverage_hull for: " + (", ".join(done) or "nothing (already complete)"))
