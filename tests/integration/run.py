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
from pathlib import Path

sys.path.insert(0, "/app")
from routing.build_graph import JAVA_MAIN, OTP_IMAGE, build
from tiles.generate import run_generation

network = os.environ["OTP_SMOKE_NETWORK"]
volume = os.environ["DATA_VOLUME"]
suffix = uuid.uuid4().hex[:8]
otp = "highschool-fixture-otp-" + suffix
frontend = "highschool-fixture-web-" + suffix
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
    status, tile = request("http://web:8080/tiles/map.pmtiles", headers={"Range": "bytes=0-127"})
    if status != 206 or not tile.startswith(b"PMTiles"):
        raise RuntimeError("Frontend did not serve PMTiles range requests")
    _, proxy_result = request("http://web:8080/otp/gtfs/v1", body, headers)
    if json.loads(proxy_result).get("errors"):
        raise RuntimeError("Frontend routing proxy rejected the query")
    _, manifest = request("http://web:8080/sources/manifest.json")
    if json.loads(manifest)["snapshot_id"] != "f" * 32:
        raise RuntimeError("Frontend did not serve the source manifest")
    subprocess.run(
        ["docker", "run", "--rm", "--network", network,
         "--mount", f"type=volume,source={volume},target=/data",
         "-e", "PLAYWRIGHT_BASE_URL=http://frontend.test:8080",
         "-e", "TILE_TEST_ROOT=/data/tiles",
         os.environ.get("E2E_IMAGE", "mazowian-highschool-local-e2e:latest")],
        check=True,
    )
    print("Fixture graph, point-to-point routing, local tiles and frontend proxy are working.")
finally:
    for container in reversed(containers):
        command = ["docker", "rm", "-f", container] if container == frontend else ["docker", "stop", container]
        result = subprocess.run(command, capture_output=True, text=True)
        if result.returncode:
            print(f"Could not stop fixture container {container}: {result.stderr}", file=sys.stderr)
