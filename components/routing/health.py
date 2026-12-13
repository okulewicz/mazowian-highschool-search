#!/usr/bin/env python3
"""Report whether the active OTP graph is usable: ok, missing, stale or invalid."""

import argparse
import hashlib
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

EXIT_CODES = {"ok": 0, "missing": 2, "stale": 3, "invalid": 4}


def _sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def check(routing_root, now, max_age):
    """Return (status, detail) for routing_root/active without modifying it."""
    active = Path(routing_root) / "active"
    if not active.is_symlink() and not active.exists():
        return "missing", "No active graph has been published"
    graph_dir = active.resolve()
    manifest_path = graph_dir / "graph-manifest.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        built_at = datetime.fromisoformat(manifest["built_at"])
        if (manifest["schema_version"] != 1 or built_at.tzinfo is None
                or not manifest["otp_version"] or not manifest["inputs"]
                or not manifest["transport_snapshot_id"]):
            raise ValueError("incomplete graph manifest")
        graph_file = graph_dir / "graph.obj"
        if _sha256(graph_file) != manifest["graph_sha256"]:
            raise ValueError("graph.obj does not match its manifest checksum")
    except (OSError, ValueError, KeyError, TypeError) as error:
        return "invalid", f"Active graph is unusable: {type(error).__name__}: {error}"
    if now - built_at > max_age:
        return "stale", f"Active graph was built at {manifest['built_at']}"
    return "ok", f"Graph for snapshot {manifest['transport_snapshot_id']}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--routing-root", default="/data/routing")
    parser.add_argument("--max-age-days", type=float, required=True,
                        help="owner-defined maximum graph age; there is no default")
    args = parser.parse_args()
    status, detail = check(args.routing_root, datetime.now(timezone.utc), timedelta(days=args.max_age_days))
    print(json.dumps({"status": status, "detail": detail}))
    sys.exit(EXIT_CODES[status])


if __name__ == "__main__":
    main()
