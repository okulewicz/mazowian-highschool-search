"""Exercise the local tile, graph, proxy and route pipeline without network data."""

import hashlib
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, "/app")
from routing.build_graph import JAVA_MAIN, OTP_IMAGE, build
from routing.health import check
from tiles.generate import run_generation

network = os.environ["OTP_SMOKE_NETWORK"]
volume = os.environ["DATA_VOLUME"]
suffix = uuid.uuid4().hex[:8]
otp = "highschool-fixture-otp-" + suffix
frontend = "highschool-fixture-web-" + suffix
renderer = "highschool-fixture-tiles-" + suffix
containers = []


def docker(*args):
    return subprocess.run(["docker", *args], check=True, capture_output=True, text=True)


def request(url, data=None, headers=None):
    value = urllib.request.Request(url, data=data, headers=headers or {})
    with urllib.request.urlopen(value, timeout=5) as response:
        return response.status, response.read()


try:
    root = Path("/data")
    build(root / "transport", root / "routing", build_cpus=2)
    health = check(root / "routing", datetime.now(timezone.utc), timedelta(days=1))
    if health[0] != "ok":
        raise RuntimeError(f"Freshly built fixture graph is not healthy: {health}")
    if check(root / "routing", datetime.now(timezone.utc) + timedelta(days=2), timedelta(days=1))[0] != "stale":
        raise RuntimeError("Old fixture graph was not reported stale")
    osm = root / "transport/current/mazowieckie.osm.pbf"
    run_generation(osm, hashlib.sha256(osm.read_bytes()).hexdigest(), root / "tiles",
                   "https://example.test/fixture", "2026-01-01T00:00:00Z")
    docker("run", "-d", "--rm", "--name", otp, "--network", network,
           "--network-alias", "otp", "--mount", f"type=volume,source={volume},target=/data,readonly",
           "--entrypoint", "java", OTP_IMAGE, "-Xmx1g", *JAVA_MAIN, "--load", "/data/routing/active")
    containers.append(otp)
    query = """{
      planConnection(
        origin: { location: { coordinate: { latitude: 52.23, longitude: 21.0 } } }
        destination: { location: { coordinate: { latitude: 52.23, longitude: 21.01 } } }
        dateTime: { earliestDeparture: "2026-12-14T06:55:00Z" }
        modes: { direct: [WALK] }
        preferences: { transit: { transfer: { cost: 120, slack: "PT5M" } } }
      ) {
        edges { node { start end generalizedCost legs { mode from { name } to { name } route { shortName } legGeometry { points } } } }
      }
    }"""
    body = json.dumps({"query": query}).encode()
    headers = {"Content-Type": "application/json"}
    for attempt in range(90):
        try:
            _, raw = request("http://otp:8080/otp/gtfs/v1", body, headers)
            break
        except (urllib.error.URLError, TimeoutError):
            if attempt == 89:
                raise
            time.sleep(2)
    result = json.loads(raw)
    if result.get("errors") or not result.get("data", {}).get("planConnection", {}).get("edges"):
        raise RuntimeError(f"Fixture routing failed: {result}")
    leg = result["data"]["planConnection"]["edges"][0]["node"]["legs"][0]
    if not leg.get("legGeometry", {}).get("points"):
        raise RuntimeError("Fixture route has no geometry")
    for departure, expected_mode, expected_route in (
        ("2026-12-14T06:55:00Z", "RAIL", "RAIL"),
        ("2026-12-14T07:55:00Z", "BUS", "BUS"),
    ):
        transit_query = query.replace("2026-12-14T06:55:00Z", departure)
        _, transit_raw = request("http://otp:8080/otp/gtfs/v1",
                                 json.dumps({"query": transit_query}).encode(), headers)
        transit_result = json.loads(transit_raw)
        connection = transit_result.get("data", {}).get("planConnection", {})
        edges = connection.get("edges", []) if connection else []
        if transit_result.get("errors") or not any(
            leg.get("mode") == expected_mode and (leg.get("route") or {}).get("shortName") == expected_route
            for edge in edges for leg in edge["node"]["legs"]
        ):
            raise RuntimeError(f"Fixture {expected_mode} transit route missing: {transit_result}")
    rail_results = []
    for departure in ("2026-12-14T06:40:00Z", "2026-12-14T06:55:00Z"):
        rail_query = query.replace("2026-12-14T06:55:00Z", departure)
        _, raw = request("http://otp:8080/otp/gtfs/v1", json.dumps({"query": rail_query}).encode(), headers)
        result = json.loads(raw)
        edges = result.get("data", {}).get("planConnection", {}).get("edges", [])
        rail_results.append(next(edge["node"] for edge in edges if any(
            (leg.get("route") or {}).get("shortName") == "RAIL" for leg in edge["node"]["legs"]
        )))
    if any(rail_results[0][field] != rail_results[1][field] for field in ("start", "end", "generalizedCost")):
        raise RuntimeError(f"Expected shifted access with the same OTP cost: {rail_results}")
    if not isinstance(rail_results[0]["generalizedCost"], int) or rail_results[0]["generalizedCost"] <= 0:
        raise RuntimeError(f"Expected computed OTP cost for the fixture trip: {rail_results[0]}")
    def plan(text):
        try:
            _, raw = request("http://otp:8080/otp/gtfs/v1", json.dumps({"query": text}).encode(), headers)
        except urllib.error.HTTPError as error:
            raw = error.read()
        return json.loads(raw)

    def first_rail_start(departure):
        result = plan(query.replace("2026-12-14T06:55:00Z", departure))
        edges = result["data"]["planConnection"]["edges"]
        for edge in edges:
            if any((leg.get("route") or {}).get("shortName") == "RAIL" for leg in edge["node"]["legs"]):
                return edge["node"]["start"]
        raise RuntimeError(f"No rail itinerary for {departure}: {result}")

    unsupported = plan(query.replace("direct: [WALK]", "direct: [HOVERCRAFT]"))
    if not unsupported.get("errors") or unsupported.get("data"):
        raise RuntimeError(f"Unsupported mode was not rejected: {unsupported}")
    if "HOVERCRAFT" not in json.dumps(unsupported["errors"]):
        raise RuntimeError(f"Unsupported mode error does not name the mode: {unsupported}")
    no_route = plan(query.replace("latitude: 52.23, longitude: 21.01", "latitude: 50.0, longitude: 19.0"))
    if no_route.get("errors") or no_route["data"]["planConnection"]["edges"] != []:
        raise RuntimeError(f"Destination outside the graph must be an empty result: {no_route}")
    bike = plan(query.replace("direct: [WALK]", "direct: [BICYCLE]"))
    bike_modes = [leg["mode"] for edge in bike.get("data", {}).get("planConnection", {}).get("edges", [])
                  for leg in edge["node"]["legs"]]
    if bike.get("errors") or "BICYCLE" not in bike_modes:
        raise RuntimeError(f"Fixture bicycle route missing: {bike}")
    invalid = plan(query.replace("latitude: 52.23, longitude: 21.0 }", "latitude: 95.0, longitude: 21.0 }", 1))
    if not invalid.get("errors") or "latitude" not in json.dumps(invalid["errors"]):
        raise RuntimeError(f"Out-of-range coordinates were not rejected clearly: {invalid}")
    # The fixture trip runs daily at 08:00 Europe/Warsaw: winter UTC+1, summer UTC+2.
    for departure, expected in (
        ("2026-12-15T07:55:00+01:00", "2026-12-15T08:00:00+01:00"),
        ("2026-07-01T05:55:00Z", "2026-07-01T08:00:00+02:00"),
        ("2026-07-01T07:55:00+02:00", "2026-07-01T08:00:00+02:00"),
    ):
        if first_rail_start(departure) != expected:
            raise RuntimeError(f"Unexpected Europe/Warsaw service time for {departure}")
    docker("run", "-d", "--name", renderer, "--network", network,
           "--network-alias", "tile-renderer",
           "--mount", f"type=volume,source={volume},target=/data,readonly",
           os.environ.get("TILE_RENDERER_IMAGE", "mazowian-highschool-local-tile-renderer:latest"))
    containers.append(renderer)
    docker("run", "-d", "--name", frontend, "--network", network,
           "--network-alias", "web", "--network-alias", "frontend.test",
           "--mount", f"type=volume,source={volume},target=/data,readonly",
           os.environ.get("FRONTEND_IMAGE", "mazowian-highschool-local-frontend:latest"))
    containers.append(frontend)
    for attempt in range(30):
        try:
            _, html = request("http://web:8080/")
            break
        except (urllib.error.URLError, TimeoutError):
            if attempt == 29:
                logs = subprocess.run(["docker", "logs", frontend], capture_output=True, text=True)
                print(logs.stdout + logs.stderr, file=sys.stderr)
                raise
            time.sleep(0.5)
    if b"Mapa dojazdu" not in html:
        raise RuntimeError("Frontend did not serve its page")
    _, tile_manifest = request("http://web:8080/tiles/manifest.json")
    tile_version = json.loads(tile_manifest)["version"]
    status, tile = request(f"http://web:8080/tiles/raster/{tile_version}/5/17/10.png")
    if status != 200 or not tile.startswith(b"\x89PNG"):
        raise RuntimeError("Frontend did not serve a rendered raster tile")
    _, proxy_result = request("http://web:8080/otp/gtfs/v1", body, headers)
    if json.loads(proxy_result).get("errors"):
        raise RuntimeError("Frontend routing proxy rejected the query")
    _, manifest = request("http://web:8080/sources/manifest.json")
    if json.loads(manifest)["snapshot_id"] != "f" * 32:
        raise RuntimeError("Frontend did not serve the source manifest")
    _, graph_manifest = request("http://web:8080/routing/graph-manifest.json")
    active_graph = json.loads((root / "routing/active/graph-manifest.json").read_text())
    if json.loads(graph_manifest)["graph_sha256"] != active_graph["graph_sha256"]:
        raise RuntimeError("Frontend did not serve the active graph manifest")
    subprocess.run(
        ["docker", "run", "--rm", "--network", network,
         "--mount", f"type=volume,source={volume},target=/data",
         "-e", "PLAYWRIGHT_BASE_URL=http://frontend.test:8080",
         "-e", "TILE_TEST_ROOT=/data/tiles",
         os.environ.get("E2E_IMAGE", "mazowian-highschool-local-e2e:latest")],
        check=True,
    )
    routing_dir = root / "routing"
    active = routing_dir / "active"
    original_target = os.readlink(active)
    probe_dir = routing_dir / "graphs" / ("metadata-probe-" + suffix)
    probe_link = routing_dir / (".metadata-probe-" + suffix)
    probe_dir.mkdir(mode=0o700)
    probe_manifest = dict(active_graph, graph_sha256="e" * 64)
    (probe_dir / "graph-manifest.json").write_text(json.dumps(probe_manifest))
    switched = False
    try:
        os.symlink(f"graphs/{probe_dir.name}", probe_link)
        os.replace(probe_link, active)
        switched = True
        for attempt in range(20):
            _, refreshed = request("http://web:8080/routing/graph-manifest.json")
            if json.loads(refreshed)["graph_sha256"] == probe_manifest["graph_sha256"]:
                break
            time.sleep(0.25)
        else:
            raise RuntimeError("Frontend did not refresh the active graph manifest")
    finally:
        if switched:
            os.symlink(original_target, probe_link)
            os.replace(probe_link, active)
        elif probe_link.is_symlink():
            probe_link.unlink()
        (probe_dir / "graph-manifest.json").unlink()
        probe_dir.rmdir()
    otp_logs = subprocess.run(["docker", "logs", otp], capture_output=True, text=True)
    otp_text = otp_logs.stdout + otp_logs.stderr
    # The startup line "Computed ellipsoid/geoid offset at (...)" names the graph centre, not a request.
    leaked = [line for line in otp_text.splitlines()
              if ("52.23" in line or "21.01" in line) and "ellipsoid/geoid" not in line]
    if leaked:
        raise RuntimeError(f"OTP logs contain query coordinates: {leaked[:3]}")
    docker("stop", otp)
    containers.remove(otp)
    try:
        request("http://web:8080/otp/gtfs/v1", body, headers)
    except urllib.error.HTTPError as error:
        if error.code not in (502, 504):
            raise RuntimeError(f"Unexpected status for an unavailable graph: {error.code}")
    else:
        raise RuntimeError("Frontend proxy answered although OTP was stopped")
    print("Fixture graph, point-to-point routing, local tiles and frontend proxy are working.")
finally:
    for container in reversed(containers):
        command = ["docker", "rm", "-f", container] if container in (frontend, renderer) else ["docker", "stop", container]
        result = subprocess.run(command, capture_output=True, text=True)
        if result.returncode:
            print(f"Could not stop fixture container {container}: {result.stderr}", file=sys.stderr)
