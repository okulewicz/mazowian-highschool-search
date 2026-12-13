"""Look up school coordinates in the self-hosted Photon geocoder (OpenStreetMap, ODbL).

For each school without a match it asks Photon for ``<name> Warszawa`` and accepts only
features that are schools (``amenity=school|college``) in Warsaw, inside the city's
bounding box, whose name matches the official name (diacritics, case and punctuation
ignored; one name may contain the other) and, when both sides state a street, whose
street matches. Candidates closer than 150 m count as one place. Result per school:

* one place: ``matched`` with ``lat``/``lon`` and ``geocode_precision: "poi"``;
* several distinct places: ``ambiguous``, no coordinates;
* nothing: ``unknown``, no coordinates. Coordinates are never guessed from a street.

The geocoder is the one from ``components/geocoder`` (compose network, no external
fallback). Queries and results are never logged. Output keeps the OSM attribution
(``geocode_source``). Run it manually (see the school-discovery brief); never in CI.
"""
import argparse
import json
import math
import os
import sys
import urllib.parse
import urllib.request

from school_id import name_key

SOURCE = "OpenStreetMap contributors (ODbL), self-hosted Photon"
LAT_RANGE, LON_RANGE = (51.95, 52.45), (20.70, 21.40)
SAME_PLACE_METERS = 150
SCHOOL_VALUES = {"school", "college"}
STREET_PREFIXES = {"ul", "ulica", "al", "aleja", "aleje", "pl", "plac", "os", "osiedle"}


def street_key(street):
    return " ".join(t for t in name_key(street).split() if t not in STREET_PREFIXES)


def photon_url(base, query, limit=10, lang="pl"):
    if urllib.parse.urlsplit(base).scheme not in ("http", "https"):
        raise ValueError("geocoder URL must be http or https")
    return "%s/api?%s" % (base.rstrip("/"), urllib.parse.urlencode({"q": query, "limit": limit, "lang": lang}))


def photon_fetch(base):
    """Return fetch(query) -> parsed Photon GeoJSON; errors raise (the run stops, nothing is guessed)."""
    def fetch(query):
        with urllib.request.urlopen(photon_url(base, query), timeout=15) as response:  # noqa: S310
            return json.load(response)
    return fetch


def distance_m(a, b):
    lat = math.radians((a[0] + b[0]) / 2)
    return math.hypot((a[0] - b[0]) * 111_320, (a[1] - b[1]) * 111_320 * math.cos(lat))


def names_match(ours, theirs):
    """Equal names, or one is a whole-word run inside the other ("nr 1" never matches "nr 10")."""
    a, b = name_key(ours).split(), name_key(theirs).split()
    if not a or not b:
        return False
    short, long = sorted((a, b), key=len)
    return any(long[i:i + len(short)] == short for i in range(len(long) - len(short) + 1))


def streets_compatible(ours, theirs):
    a, b = street_key(ours), street_key(theirs)
    return not a or not b or names_match(a, b)


def usable(feature, school):
    props = feature.get("properties") or {}
    coords = (feature.get("geometry") or {}).get("coordinates") or []
    if len(coords) != 2 or props.get("osm_key") != "amenity" or props.get("osm_value") not in SCHOOL_VALUES:
        return False
    lon, lat = coords
    if name_key(props.get("city")) != name_key(school.get("city") or "Warszawa"):
        return False
    if not (LAT_RANGE[0] <= lat <= LAT_RANGE[1] and LON_RANGE[0] <= lon <= LON_RANGE[1]):
        return False
    return names_match(school["name"], props.get("name")) and streets_compatible(school.get("street"), props.get("street"))


def geocode_school(school, fetch):
    """Return the geocoding fields for one school record."""
    response = fetch("%s %s" % (school["name"], school.get("city") or "Warszawa"))
    places = []
    for feature in response.get("features") or []:
        if usable(feature, school):
            lon, lat = feature["geometry"]["coordinates"]
            props = feature["properties"]
            if all(distance_m((lat, lon), (p[0], p[1])) > SAME_PLACE_METERS for p in places):
                places.append((lat, lon, "%s%s" % (props.get("osm_type") or "", props.get("osm_id") or "")))
    if len(places) == 1:
        lat, lon, osm_id = places[0]
        return {"lat": lat, "lon": lon, "geocode_status": "matched", "geocode_precision": "poi",
                "geocode_source": SOURCE, "geocode_osm_id": osm_id}
    return {"lat": None, "lon": None, "geocode_status": "ambiguous" if places else "unknown",
            "geocode_precision": None, "geocode_source": None, "geocode_osm_id": None}


def geocode_all(schools, fetch, force=False):
    """Update records in place; returns counts per status plus ``skipped``."""
    counts = {"matched": 0, "ambiguous": 0, "unknown": 0, "skipped": 0}
    for school in schools:
        if school.get("geocode_status") == "matched" and school.get("lat") is not None and school.get("lon") is not None and not force:
            counts["skipped"] += 1
            continue
        result = geocode_school(school, fetch)
        school.update(result)
        counts[result["geocode_status"]] += 1
    return counts


def geocode_file(path, fetch, force=False):
    with open(path, encoding="utf-8") as f:
        document = json.load(f)
    counts = geocode_all(document["records"], fetch, force=force)
    partial = path + ".tmp"
    with open(partial, "w", encoding="utf-8") as out:
        json.dump(document, out, ensure_ascii=False, separators=(",", ":"))
    os.replace(partial, path)
    return counts


def main(argv):
    parser = argparse.ArgumentParser(description="Add lat/lon to schools.json from the self-hosted Photon.")
    parser.add_argument("schools", help="schools.json to update in place")
    parser.add_argument("--photon", default="http://geocoder:2322", help="Photon base URL (compose network)")
    parser.add_argument("--force", action="store_true", help="also redo already matched schools")
    args = parser.parse_args(argv)
    counts = geocode_file(args.schools, photon_fetch(args.photon), force=args.force)
    print("matched %(matched)d, ambiguous %(ambiguous)d, unknown %(unknown)d, skipped %(skipped)d" % counts)


if __name__ == "__main__":
    main(sys.argv[1:])
