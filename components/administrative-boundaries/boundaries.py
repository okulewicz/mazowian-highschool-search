"""Publish the outline of the powiaty that have downloaded school data.

Reads ``school-data/current/schools.json``, downloads the matching powiat polygons from the PRG
``A02_Granice_powiatow`` WFS layer (GUGiK), merges them into one outline (shared borders cancel)
and publishes ``boundaries/current/coverage.geojson`` atomically:

    <root>/boundaries/versions/<id>/coverage.geojson
    <root>/boundaries/current  -> versions/<id>      (the frontend serves this)

The job is idempotent: while the covered powiat set is unchanged the published outline is kept and
nothing is downloaded. A fetch or parse failure leaves ``current`` untouched; a valid school set
that is empty or matches no powiat publishes an empty outline (the frontend shows "brak").
Runs are serialized with a lock file.
"""
import argparse
import fcntl
import hashlib
import json
import math
import os
import re
import shutil
import sys
import tempfile
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

SERVICE_URL = "https://mapy.geoportal.gov.pl/wss/service/PZGIK/PRG/WFS/AdministrativeBoundaries"
TYPE_NAME = "ms:A02_Granice_powiatow"
ATTRIBUTION = ("Źródło: Główny Urząd Geodezji i Kartografii, Państwowy Rejestr Granic "
               "(usługa WFS, warstwa A02_Granice_powiatow). Dane przetworzone przez tę aplikację "
               "(połączone w jeden obrys).")
MAX_RESPONSE_BYTES = 64 * 1024 * 1024
GML = "{http://www.opengis.net/gml/3.2}"
MS = "{http://mapserver.gis.umn.edu/mapserver}"
COORD_DIGITS = 6


def normalize_powiat(name):
    text = re.sub(r"\s+", " ", name.casefold()).strip()
    text = re.sub(r" \(ziemski\)$", "", text)
    return re.sub(r"^(powiat|m\. ?st\.|miasto) ", "", text)


def covered_powiaty(schools):
    """Return (normalized names, number of schools whose powiat is unknown)."""
    names, unknown = set(), 0
    for record in schools.get("records", []):
        powiat = record.get("powiat")
        if not powiat and record.get("city") == "Warszawa":
            powiat = "Warszawa"
        if powiat:
            names.add(normalize_powiat(powiat))
        else:
            unknown += 1
    return names, unknown


def coverage_key(names):
    return hashlib.sha256("\n".join(sorted(names)).encode("utf-8")).hexdigest()


class _SameHostHttps(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target, origin = urllib.parse.urlparse(newurl), urllib.parse.urlparse(req.full_url)
        if target.scheme != "https" or target.hostname != origin.hostname or target.port not in (None, 443):
            raise ValueError("The boundaries service redirected outside its HTTPS host")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_powiaty(url=SERVICE_URL):
    """Download all Mazowieckie powiaty (TERYT prefix 14) as GML."""
    filter_xml = ('<fes:Filter xmlns:fes="http://www.opengis.net/fes/2.0"><fes:PropertyIsLike wildCard="*" '
                  'singleChar="?" escapeChar="!"><fes:ValueReference>JPT_KOD_JE</fes:ValueReference>'
                  '<fes:Literal>14*</fes:Literal></fes:PropertyIsLike></fes:Filter>')
    query = urllib.parse.urlencode({
        "Service": "WFS", "Version": "2.0.0", "Request": "GetFeature", "typeNames": TYPE_NAME,
        "srsName": "urn:ogc:def:crs:EPSG::4326", "filter": filter_xml,
    })
    if urllib.parse.urlparse(url).scheme != "https":
        raise ValueError("The boundaries service must use HTTPS")
    opener = urllib.request.build_opener(_SameHostHttps)
    with opener.open(f"{url}?{query}", timeout=300) as response:
        body = response.read(MAX_RESPONSE_BYTES + 1)
    if len(body) > MAX_RESPONSE_BYTES:
        raise ValueError("Boundaries response is too large")
    return body


def parse_powiaty(gml):
    """Return {normalized name: (teryt, display name, rings)}; rings are lists of (lon, lat)."""
    if b"<!DOCTYPE" in gml or b"<!ENTITY" in gml:
        raise ValueError("Boundaries response must not declare entities")
    root = ET.fromstring(gml)
    if root.tag.endswith("ExceptionReport"):
        raise ValueError("Boundaries service returned an exception report")
    result = {}
    for feature in root.iter(f"{MS}A02_Granice_powiatow"):
        code = (feature.findtext(f"{MS}JPT_KOD_JE") or "").strip()
        name = (feature.findtext(f"{MS}JPT_NAZWA_") or "").strip()
        if not re.fullmatch(r"\d{4}", code) or not name:
            raise ValueError("Boundaries feature has no valid TERYT code or name")
        rings = []
        for pos_list in feature.iter(f"{GML}posList"):
            values = [float(value) for value in (pos_list.text or "").split()]
            if not all(math.isfinite(value) for value in values):
                raise ValueError(f"Non-finite coordinate in powiat {name}")
            if len(values) < 8 or len(values) % 2:
                raise ValueError(f"Invalid ring in powiat {name}")
            if any(not -90 <= lat <= 90 or not -180 <= lon <= 180
                   for lat, lon in zip(values[::2], values[1::2])):
                raise ValueError(f"Coordinate out of range in powiat {name}")
            # EPSG:4326 in the urn form is latitude first.
            ring = [(round(values[i + 1], COORD_DIGITS), round(values[i], COORD_DIGITS))
                    for i in range(0, len(values), 2)]
            if ring[0] != ring[-1]:
                raise ValueError(f"Unclosed ring in powiat {name}")
            rings.append(ring)
        if not rings:
            raise ValueError(f"Powiat {name} has no geometry")
        result[normalize_powiat(name)] = (code, name, rings)
    return result


def outline(rings):
    """Chain the ring edges that occur once (shared borders occur twice and cancel) into polylines."""
    edges = {}
    for ring in rings:
        for start, end in zip(ring, ring[1:]):
            if start != end:
                key = frozenset((start, end))
                edges[key] = edges.get(key, 0) + 1
    adjacency = {}
    for key, count in edges.items():
        if count % 2:
            start, end = tuple(key)
            adjacency.setdefault(start, set()).add(end)
            adjacency.setdefault(end, set()).add(start)
    lines = []
    while adjacency:
        # Prefer an open end or junction so paths are not split; closed loops start anywhere.
        start = next((p for p, n in adjacency.items() if len(n) != 2), next(iter(adjacency)))
        line = [start]
        current = start
        while adjacency.get(current):
            following = min(adjacency[current])
            adjacency[current].discard(following)
            adjacency[following].discard(current)
            line.append(following)
            current = following
            if current == start:
                break
        for point in [point for point, neighbours in adjacency.items() if not neighbours]:
            del adjacency[point]
        if len(line) > 1:
            lines.append([[lon, lat] for lon, lat in line])
    return lines


def build_coverage(names, powiaty, retrieved_at):
    matched = {name: powiaty[name] for name in sorted(names) if name in powiaty}
    lines = outline([ring for _, _, rings in matched.values() for ring in rings])
    return {
        "type": "FeatureCollection",
        "schema_version": 1,
        "source": {"service_url": SERVICE_URL, "layer": TYPE_NAME, "retrieved_at": retrieved_at,
                   "attribution": ATTRIBUTION},
        "coverage_key": coverage_key(names),
        "powiaty": [{"teryt": code, "name": name} for code, name, _ in matched.values()],
        "unmatched_powiaty": sorted(names - set(matched)),
        "features": [{"type": "Feature", "properties": {"kind": "school-data-coverage"},
                      "geometry": {"type": "MultiLineString", "coordinates": lines}}],
    }


def _swap_current(base, version_id):
    temporary = os.path.join(base, f".current-{version_id}")
    os.symlink(os.path.join("versions", version_id), temporary)
    os.replace(temporary, os.path.join(base, "current"))


def publish(data_root, fetch=fetch_powiaty, now=None):
    base = os.path.join(data_root, "boundaries")
    os.makedirs(base, exist_ok=True)
    # Serialize jobs so a slower run cannot swap in an outline for an older school snapshot.
    with open(os.path.join(base, ".lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        return _publish_locked(data_root, base, fetch, now)


def _publish_locked(data_root, base, fetch, now):
    with open(os.path.join(data_root, "school-data", "current", "schools.json"), encoding="utf-8") as source:
        names, _ = covered_powiaty(json.load(source))
    current = os.path.join(base, "current", "coverage.geojson")
    if os.path.exists(current):
        with open(current, encoding="utf-8") as source:
            if json.load(source).get("coverage_key") == coverage_key(names):
                return "unchanged"
    retrieved_at = (now or datetime.now(timezone.utc)).isoformat()
    powiaty = {}
    if names:
        powiaty = parse_powiaty(fetch())
        if not powiaty:
            raise ValueError("The boundaries layer returned no powiaty")
    # An empty or unmatched school set publishes an empty outline instead of keeping a stale one.
    coverage = build_coverage(names, powiaty, retrieved_at)
    version_id = hashlib.sha256(json.dumps(coverage, sort_keys=True).encode("utf-8")).hexdigest()[:32]
    os.makedirs(os.path.join(base, "versions"), exist_ok=True)
    staging = tempfile.mkdtemp(prefix=".staging-", dir=base)
    try:
        with open(os.path.join(staging, "coverage.geojson"), "w", encoding="utf-8") as target:
            json.dump(coverage, target, ensure_ascii=False)
        os.chmod(staging, 0o755)
        final = os.path.join(base, "versions", version_id)
        shutil.rmtree(final, ignore_errors=True)
        os.rename(staging, final)
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    _swap_current(base, version_id)
    return version_id


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--data-root", default="/data")
    args = parser.parse_args(argv)
    try:
        result = publish(args.data_root)
    except Exception as error:
        print(f"boundaries failed: {error}", file=sys.stderr)
        return 1
    print(f"boundaries: {result}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
