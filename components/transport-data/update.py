#!/usr/bin/env python3
"""Refresh local transport, tiles and OTP graph without exposing Docker."""

import argparse
import fcntl
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

from refresh import publish_snapshot, refresh
from routing.build_graph import build
from tiles.generate import run_generation

DATA = Path("/data")
INTERVAL = timedelta(days=7)
STAMP = DATA / "last-success.json"


def due(now, stamp=STAMP):
    if not stamp.exists():
        return True
    result = json.loads(stamp.read_text(encoding="utf-8"))
    last = datetime.fromisoformat(result["completed_at"])
    if last.tzinfo is None:
        raise ValueError("Update timestamp has no timezone")
    return now >= last + INTERVAL


def restart_otp():
    result = subprocess.run(
        ["docker", "ps", "-q",
         "--filter", "label=com.docker.compose.project=mazowian-highschool-local",
         "--filter", "label=com.docker.compose.service=otp"],
        check=True, capture_output=True, text=True,
    )
    ids = result.stdout.split()
    if len(ids) > 1:
        raise RuntimeError("More than one local OTP container is running")
    if not ids:
        return
    subprocess.run(["docker", "restart", ids[0]], check=True, capture_output=True, text=True)
    request = urllib.request.Request(
        "http://otp:8080/otp/gtfs/v1",
        data=json.dumps({"query": "{ routes { gtfsId } }"}).encode(),
        headers={"Content-Type": "application/json"},
    )
    for _ in range(90):
        try:
            with urllib.request.urlopen(request, timeout=2) as response:
                body = json.load(response)
            if body.get("errors"):
                raise RuntimeError(f"OTP readiness query failed: {body['errors']}")
            return
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            time.sleep(2)
    raise RuntimeError("Restarted OTP did not become ready")


def update():
    DATA.mkdir(parents=True, exist_ok=True)
    with (DATA / ".update.lock").open("a+") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise RuntimeError("Another data update is already running") from error
        snapshot = refresh(Path("/app/sources.json"), DATA / "transport", publish=False)
        snapshot_dir = DATA / "transport/snapshots" / snapshot["snapshot_id"]
        osm = next(item for item in snapshot["sources"] if item["kind"] == "osm")
        previous_tiles = os.readlink(DATA / "tiles/current") if (DATA / "tiles/current").is_symlink() else None
        previous_graph = os.readlink(DATA / "routing/active") if (DATA / "routing/active").is_symlink() else None
        graph_activated = False
        try:
            run_generation(
                snapshot_dir / "mazowieckie.osm.pbf",
                osm["sha256"],
                DATA / "tiles",
                osm["source_url"],
                osm["retrieved_at"],
            )
            build(DATA / "transport", DATA / "routing", snapshot_path=snapshot_dir)
            graph_activated = True
            restart_otp()
            publish_snapshot(DATA / "transport", snapshot["snapshot_id"])
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
            pointers = [(DATA / "tiles/current", previous_tiles)]
            if graph_activated:
                pointers.append((DATA / "routing/active", previous_graph))
            for pointer, target in pointers:
                if target is not None:
                    replacement = pointer.with_name(f".{pointer.name}-rollback")
                    replacement.unlink(missing_ok=True)
                    replacement.symlink_to(target)
                    os.replace(replacement, pointer)
                elif pointer.is_symlink():
                    pointer.unlink()
            if graph_activated and previous_graph is not None:
                restart_otp()
            raise
        temporary = DATA / ".last-success.tmp"
        temporary.write_text(json.dumps({
            "completed_at": datetime.now(timezone.utc).isoformat(),
            "snapshot_id": snapshot["snapshot_id"],
        }) + "\n", encoding="utf-8")
        os.replace(temporary, STAMP)
        print(f"Update completed: {snapshot['snapshot_id']}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["once", "schedule"])
    args = parser.parse_args()
    if args.command == "once":
        update()
        return
    while True:
        try:
            if due(datetime.now(timezone.utc)):
                update()
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
            print(f"Scheduled update failed: {error}", file=sys.stderr, flush=True)
        time.sleep(3600)


if __name__ == "__main__":
    main()
