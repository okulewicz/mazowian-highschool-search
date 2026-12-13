"""Offline experiment: which OSM-related OTP 2.10 work can be reused?

Uses only the tiny synthetic OSM/GTFS fixture and the pinned OTP image. It
exercises the coarse street-graph reuse (`--buildStreet` / `--loadStreet`)
behind a fingerprint sidecar, and OTP's opt-in visibility task cache.

Run from the repository root (needs Docker and the pinned OTP image):

    python3 tests/integration/otp_reuse.py

or inside the update image like the other integration tests (see run.sh).
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
for candidate in (Path("/app"), HERE.parent.parent / "components"):
    if (candidate / "routing" / "build_graph.py").is_file():
        sys.path.insert(0, str(candidate))
        break
sys.path.insert(0, str(HERE))

from routing.build_graph import JAVA_MAIN, OTP_IMAGE, container_mount, sha256_file  # noqa: E402
import fixture  # noqa: E402

SIDECAR = "streetGraph.fingerprint.json"
# Transit-only configuration; everything else is treated as street-relevant.
TRANSIT_ONLY_CONFIG = {"gtfsDefaults", "transitFeeds"}
BASE_CONFIG = {
    "gtfsDefaults": {"blockBasedInterlining": False},
    "areaVisibility": True,
    "cache": {"enabled": True, "tasks": ["visibility"]},
}
CACHE_FILE = "visibility-cache-1.obj"


def osm_pbf(area_shift=0):
    """Street with a bus stop node plus one walkable pedestrian area."""
    nodes = [  # id, lat, lon in 1e-7 degrees
        (1, 522300000, 210000000), (2, 522300000, 210050000), (3, 522300000, 210100000),
        (4, 522310000, 210050000), (5, 522310000, 210080000 + area_shift),
        (6, 522305000, 210080000 + area_shift),
    ]
    keys = [b"", b"highway", b"residential", b"pedestrian", b"area", b"yes"]
    strings = b"".join(fixture.data(1, item) for item in keys)

    def deltas(index):
        previous, values = 0, []
        for node in nodes:
            values.append(fixture.zigzag(node[index] - previous))
            previous = node[index]
        return b"".join(values)

    dense = fixture.data(1, fixture.zigzag(1) * len(nodes))
    dense += fixture.data(8, deltas(1)) + fixture.data(9, deltas(2))

    def way(identifier, refs, tags):
        encoded, previous = [], 0
        for ref in refs:
            encoded.append(fixture.zigzag(ref - previous))
            previous = ref
        body = fixture.integer(1, identifier)
        body += fixture.data(2, b"".join(fixture.varint(k) for k, _ in tags))
        body += fixture.data(3, b"".join(fixture.varint(v) for _, v in tags))
        return body + fixture.data(8, b"".join(encoded))

    ways = [way(10, [1, 2, 3], [(1, 2)]), way(11, [2, 4, 5, 6, 2], [(1, 3), (4, 5)])]
    bbox = fixture.signed(1, 20990000000) + fixture.signed(2, 21020000000)
    bbox += fixture.signed(3, 52240000000) + fixture.signed(4, 52220000000)
    header = fixture.data(1, bbox) + fixture.data(4, b"OsmSchema-V0.6") + fixture.data(4, b"DenseNodes")
    primitive = fixture.data(1, strings) + fixture.data(2, fixture.data(2, dense))
    primitive += b"".join(fixture.data(2, fixture.data(3, item)) for item in ways)
    return fixture.block("OSMHeader", header) + fixture.block("OSMData", primitive)


def write_inputs(workdir, *, area_shift=0, departure="08:00:00", config=None):
    (workdir / "mazowieckie.osm.pbf").write_bytes(osm_pbf(area_shift))
    fixture.gtfs_fixture(workdir / "fixture.gtfs.zip", "RAIL", 2, departure, "08:02:00")
    (workdir / "build-config.json").write_text(json.dumps(config or BASE_CONFIG, indent=2) + "\n")


def run_otp(workdir, flag):
    mounts, graph_dir = container_mount(workdir)
    started = time.monotonic()
    result = subprocess.run(
        ["docker", "run", "--rm", "--network", "none", "--memory", "4g", "--cpus", "2",
         *mounts, "--entrypoint", "java", OTP_IMAGE, "-Xmx2g", *JAVA_MAIN, flag, "--save", graph_dir],
        capture_output=True, text=True, check=False,
    )
    elapsed = time.monotonic() - started
    log = result.stdout + result.stderr
    if result.returncode != 0:
        raise RuntimeError(f"OTP {flag} failed:\n{log[-3000:]}")
    return elapsed, log


def street_fingerprint(workdir):
    config = json.loads((workdir / "build-config.json").read_text())
    street_config = {key: value for key, value in config.items() if key not in TRANSIT_ONLY_CONFIG}
    canonical = json.dumps(street_config, sort_keys=True, separators=(",", ":")).encode()
    return {
        "otp_image": OTP_IMAGE,
        "street_config_sha256": hashlib.sha256(canonical).hexdigest(),
        "osm_sha256": sha256_file(workdir / "mazowieckie.osm.pbf"),
        "dem_sha256": [],
    }


def street_graph(workdir):
    """Reuse streetGraph.obj only when every recorded fingerprint matches."""
    graph, sidecar = workdir / "streetGraph.obj", workdir / SIDECAR
    wanted = street_fingerprint(workdir)
    try:
        recorded = json.loads(sidecar.read_text())
    except (OSError, ValueError):
        recorded = None  # missing or corrupt sidecar: treat as a miss
    if graph.is_file() and recorded == wanted:
        return "hit", 0.0, ""
    graph.unlink(missing_ok=True)
    sidecar.unlink(missing_ok=True)
    elapsed, log = run_otp(workdir, "--buildStreet")
    if not graph.is_file():
        raise RuntimeError("--buildStreet produced no streetGraph.obj")
    sidecar.write_text(json.dumps(wanted, indent=2) + "\n")
    return "miss", elapsed, log


def full_build(workdir):
    state, street_seconds, street_log = street_graph(workdir)
    (workdir / "graph.obj").unlink(missing_ok=True)
    transit_seconds, transit_log = run_otp(workdir, "--loadStreet")
    if not (workdir / "graph.obj").is_file():
        raise RuntimeError("--loadStreet produced no graph.obj")
    return {"street": state, "street_seconds": street_seconds, "street_log": street_log,
            "transit_seconds": transit_seconds, "transit_log": transit_log,
            "street_sha256": sha256_file(workdir / "streetGraph.obj"),
            "graph_sha256": sha256_file(workdir / "graph.obj")}


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def reparses_osm(log):
    return "Parse OSM Ways progress tracking started" in log


def smoke(workdir):
    if os.environ.get("OTP_SMOKE_NETWORK"):
        from routing.build_graph import smoke_test
        smoke_test(workdir)


def main():
    workdir = Path(tempfile.mkdtemp(prefix="run-", dir="/data" if os.environ.get("DATA_VOLUME") else None))
    timings = {}
    try:
        write_inputs(workdir)
        first = full_build(workdir)
        check(first["street"] == "miss" and reparses_osm(first["street_log"]), "first build must parse OSM")
        check(not reparses_osm(first["transit_log"]), "--loadStreet must not parse OSM")
        check("Loading VISIBILITY cache" not in first["street_log"], "cold build must not find a cache")
        cache = workdir / CACHE_FILE
        check(cache.is_file(), "visibility cache was not written")
        smoke(workdir)
        timings["cold street build"] = first["street_seconds"]
        timings["transit on loaded street graph"] = first["transit_seconds"]

        unchanged = full_build(workdir)
        check(unchanged["street"] == "hit" and not unchanged["street_log"], "unchanged inputs must reuse the street graph")
        check(unchanged["street_sha256"] == first["street_sha256"], "reused street graph changed")
        check(not reparses_osm(unchanged["transit_log"]), "reuse must not parse OSM")
        smoke(workdir)

        write_inputs(workdir, departure="08:05:00")
        gtfs_only = full_build(workdir)
        check(gtfs_only["street"] == "hit", "a GTFS-only change must reuse the street graph")
        check(gtfs_only["street_sha256"] == first["street_sha256"], "street graph changed on GTFS-only change")
        check(gtfs_only["graph_sha256"] != unchanged["graph_sha256"], "GTFS change did not change the full graph")

        transit_config = dict(BASE_CONFIG, gtfsDefaults={"blockBasedInterlining": True})
        write_inputs(workdir, departure="08:05:00", config=transit_config)
        check(full_build(workdir)["street"] == "hit", "a transit-only config change must reuse the street graph")

        street_config = dict(BASE_CONFIG, islandPruning={"islandWithoutStopsMaxSize": 11})
        write_inputs(workdir, departure="08:05:00", config=street_config)
        config_change = full_build(workdir)
        check(config_change["street"] == "miss" and reparses_osm(config_change["street_log"]),
              "a street-config change must rebuild the street graph")

        write_inputs(workdir, departure="08:05:00")
        (workdir / SIDECAR).write_text("{")
        check(full_build(workdir)["street"] == "miss", "a corrupt sidecar must force a rebuild")
        cache_before = sha256_file(cache)
        (workdir / "streetGraph.obj").unlink()
        (workdir / SIDECAR).unlink()
        rebuilt = full_build(workdir)
        check(rebuilt["street"] == "miss" and "Loading VISIBILITY cache" in rebuilt["street_log"],
              "a rebuild with identical OSM must load the visibility cache")
        check(rebuilt["street_sha256"] == first["street_sha256"], "street graph build is not repeatable")
        check(sha256_file(cache) == cache_before, "identical rebuild rewrote different visibility cache entries")

        write_inputs(workdir, area_shift=3000)
        stale_sha = sha256_file(workdir / "streetGraph.obj")
        run_otp(workdir, "--loadStreet")
        check(sha256_file(workdir / "streetGraph.obj") == stale_sha,
              "OTP unexpectedly touched the street graph")  # it loads a stale graph silently
        osm_change = full_build(workdir)
        check(osm_change["street"] == "miss" and reparses_osm(osm_change["street_log"]),
              "an OSM change must rebuild the street graph")
        check("Loading VISIBILITY cache" in osm_change["street_log"], "visibility cache was not consulted")
        check(osm_change["street_sha256"] != first["street_sha256"], "OSM change did not change the street graph")
        check(sha256_file(cache) != cache_before, "changed area did not replace the visibility cache entry")
        check(json.loads((workdir / SIDECAR).read_text())["osm_sha256"] == sha256_file(workdir / "mazowieckie.osm.pbf"),
              "sidecar does not describe the new OSM")
        timings["street build after OSM change"] = osm_change["street_seconds"]
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
    print("OTP street-graph reuse and invalidation verified; wall seconds:", json.dumps(timings, indent=2))


if __name__ == "__main__":
    main()