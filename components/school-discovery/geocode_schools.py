"""Look up school coordinates in the self-hosted Photon geocoder (OpenStreetMap, ODbL).

Every candidate must be in the record's city and inside the Warsaw bounding box. A
candidate in another district (when both Photon and the record name one) is accepted
only when the names match. Candidates closer than 150 m count as one place. The steps
stop at the first one giving one place:

1. Name (``geocode_precision: "poi"``): a school POI (``amenity=school|college`` or a
   named school building) found by ``<name> <city>`` and, when that fails, by shorter
   variants (Photon finds
   nothing for long names): the name without the patron and without "z Oddziałami
   ...", the Roman number in Arabic form ("41 Liceum Ogólnokształcące", "Liceum
   Ogólnokształcące nr 41") and "<type> <patron surname>". A POI is the school when
   the names match (diacritics, case and punctuation ignored; one may contain the
   other) or when the school type agrees and number and patron agree (both sides
   state at least one of them, none conflicts). A POI whose address (a street with a
   house number) is on another street counts only if no candidate is on the stated
   street; one without such an address only if none is addressed there. While every
   candidate is addressed on another street, all variants are asked and the results
   are combined. Several places here give ``ambiguous`` and stop the search.
2. Street POI (``"poi_street"``, approximate): in the record's district, one
   secondary-school POI of another type addressed (with a house number) on the
   stated street, or one "Zespół Szkół" complex addressed on that street or with the
   school's patron (the complex hosting it).
3. Street (``"street"``, approximate): the stated street itself in the record's
   district; if its OSM segments lie within 1000 m, their centroid.

Otherwise ``unknown`` without coordinates. Coordinates are never invented: anything
coarser than the school's own POI is labelled by ``geocode_precision``. When the
school's own POI (``"poi"``) has a house number on the stated street and the record has neither
``number`` nor ``postcode``, both are copied from OSM and ``address_source`` is
``"geocoder"`` (same attribution as ``geocode_source``); source values are never
overwritten.

The geocoder is the one from ``components/geocoder`` (compose network, no external
fallback). Queries and results are never logged. Run it manually (see the
school-discovery brief); never in CI.
"""
import argparse
import json
import math
import os
import re
import sys
import urllib.parse
import urllib.request

from school_id import name_key

SOURCE = "OpenStreetMap contributors (ODbL), self-hosted Photon"
LAT_RANGE, LON_RANGE = (51.95, 52.45), (20.70, 21.40)
SAME_PLACE_METERS = 150
STREET_SPREAD_METERS = 1000
SCHOOL_VALUES = {"school", "college"}
STREET_PREFIXES = {"ul", "ulica", "al", "aleja", "aleje", "pl", "plac", "os", "osiedle"}
SCHOOL_TYPES = {"liceum", "technikum", "branzowa"}
TYPE_QUERY = {"liceum": "Liceum", "technikum": "Technikum", "branzowa": "Branżowa Szkoła"}
RANK = {"street": 1, "poi_street": 2, "poi": 3}
LEADING_NUMBER = re.compile(r"^\s*([IVXLCDM]+|\d+)\.?\s*(?=Liceum|Technikum|LO\b)")
NR_NUMBER = re.compile(r"\bnr\.?\s*(\d+)", re.IGNORECASE)
PATRON = re.compile(r"(?:^|\s)(?:im\.|im|imienia)\s+(.+)$", re.IGNORECASE)
DIVISIONS = re.compile(r"\s+z\s+oddzia\w*\s+\S+", re.IGNORECASE)
QUOTED = re.compile(r"[\"„”“].*?[\"„”“]")
CITY_SUFFIX = re.compile(r"\s+w\s+Warszawie\b.*$")
ROMAN = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}


def roman_to_int(text):
    values = [ROMAN[c] for c in text]
    return sum(-v if i + 1 < len(values) and v < values[i + 1] else v for i, v in enumerate(values))


def school_number(name):
    """Number of the school: leading Roman or Arabic ("XLI Liceum", "41 Liceum") or "nr 41"."""
    match = LEADING_NUMBER.match(name or "")
    if match:
        token = match.group(1)
        return int(token) if token.isdigit() else roman_to_int(token)
    match = NR_NUMBER.search(name or "")
    return int(match.group(1)) if match else None


def spaced(name):
    """Separate a Roman number glued to the type ("XLIVLiceum" in the Warsaw plan)."""
    return re.sub(r"^(\s*[IVXLCDM]+)(?=Liceum)", r"\1 ", name or "")


def school_kind(name):
    words = set(name_key(spaced(name)).split())
    if words & {"podstawowa", "przedszkole", "policealna", "wyzsza", "doroslych", "uczelnia"}:
        return "other"
    if words & {"zespol", "centrum"}:
        return "complex"
    for kind in ("liceum", "technikum", "branzowa"):
        if kind in words:
            return kind
    return None


def patron_text(name):
    match = PATRON.search(name or "")
    return CITY_SUFFIX.sub("", QUOTED.sub(" ", match.group(1))) if match else ""


def patron_word(name):
    """Last word of the patron (usually the surname) as written, or None."""
    words = [w.strip(".,()") for w in patron_text(name).split()]
    words = [w for w in words if len(re.sub(r"[\W\d_]", "", w)) >= 3]
    return words[-1] if words else None


def patron_key(name):
    word = patron_word(name)
    return name_key(word).split()[-1] if word else None


def base_name(name):
    """The name without the patron and without "z Oddziałami ..." ("XLIVLiceum" spaced)."""
    text = re.split(r"(?:^|\s)(?:im\.|im|imienia)\s", spaced(name), maxsplit=1, flags=re.IGNORECASE)[0]
    return " ".join(DIVISIONS.sub("", text).split())


def street_key(street):
    return " ".join(t for t in name_key(street).split() if t not in STREET_PREFIXES)


def street_word(street):
    words = [t for t in street_key(street).split() if len(t) >= 3 and not t.isdigit()]
    return words[-1] if words else None


def street_numbers(street):
    return sorted(t for t in street_key(street).split() if t.isdigit())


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


def same_school(ours, theirs):
    """Names match, or type agrees and number/patron agree without conflict."""
    ours, theirs = spaced(ours), spaced(theirs)
    if names_match(ours, theirs):
        return True
    kind = school_kind(ours)
    if kind not in SCHOOL_TYPES or school_kind(theirs) != kind:
        return False
    numbers, patrons = (school_number(ours), school_number(theirs)), (patron_key(ours), patron_key(theirs))
    if any(a and b and a != b for a, b in (numbers, patrons)):
        return False
    return all(numbers) or all(patrons)


def streets_compatible(ours, theirs):
    """Unknown, or the same street: numbers kept ("1 Maja" is not "3 Maja"); the rest may be
    abbreviated ("gen. J. Zajączka" = "Józefa Zajączka") or contained ("Wysockiego")."""
    a, b = street_key(ours), street_key(theirs)
    if not a or not b:
        return True
    if street_numbers(a) != street_numbers(b):
        return False
    return names_match(a, b) or (street_word(a) is not None and street_word(a) == street_word(b))


def same_street(ours, theirs):
    return bool(street_key(ours) and street_key(theirs)) and streets_compatible(ours, theirs)


def address_street(props):
    """Photon's street is the POI's own address only with a house number; else a nearby road."""
    return props.get("street") if props.get("housenumber") else None


def in_area(feature, school):
    props = feature.get("properties") or {}
    coords = (feature.get("geometry") or {}).get("coordinates") or []
    if len(coords) != 2:
        return False
    lon, lat = coords
    if name_key(props.get("city")) != name_key(school.get("city") or "Warszawa"):
        return False
    return LAT_RANGE[0] <= lat <= LAT_RANGE[1] and LON_RANGE[0] <= lon <= LON_RANGE[1]


def in_district(feature, school):
    district, theirs = name_key(school.get("district")), name_key((feature.get("properties") or {}).get("district"))
    return not district or not theirs or district == theirs


def is_school_poi(feature, school):
    """A school amenity, or a named school building (complexes are often mapped only as buildings)."""
    props = feature.get("properties") or {}
    if props.get("osm_value") not in SCHOOL_VALUES or props.get("osm_key") not in ("amenity", "building"):
        return False
    return (props.get("osm_key") == "amenity" or bool(props.get("name"))) and in_area(feature, school)


def places(features):
    """Group features closer than SAME_PLACE_METERS; each place keeps its first feature."""
    found = []
    for feature in features:
        lon, lat = feature["geometry"]["coordinates"]
        if all(distance_m((lat, lon), (p[0], p[1])) > SAME_PLACE_METERS for p in found):
            found.append((lat, lon, feature))
    return found


def name_candidates(school, features):
    """Places of POIs that are this school; a different district is tolerated only for matching names."""
    name = spaced(school["name"])
    accepted = []
    for feature in features:
        theirs = spaced((feature.get("properties") or {}).get("name"))
        if is_school_poi(feature, school) and same_school(name, theirs) and (
                in_district(feature, school) or names_match(name, theirs)):
            accepted.append(feature)
    street = school.get("street")
    on_street = [f for f in accepted if same_street(street, address_street(f["properties"]))]
    unknown_address = [f for f in accepted if not street_key(street) or not street_key(address_street(f["properties"]))]
    found = places(on_street or unknown_address or accepted)
    local = [p for p in found if in_district(p[2], school)]
    return local if len(found) > 1 and local else found


def off_street(school, feature):
    """The POI is addressed (with a house number) on a street other than the stated one."""
    theirs = address_street(feature["properties"])
    return bool(street_key(school.get("street")) and street_key(theirs)) and not same_street(school.get("street"), theirs)


def variant_queries(school, city):
    name = school["name"]
    kind, number, patron = school_kind(name), school_number(name), patron_word(name)
    queries = [base_name(name)]
    if kind == "liceum" and number:
        queries += ["%d Liceum Ogólnokształcące" % number, "Liceum Ogólnokształcące nr %d" % number]
    if kind in TYPE_QUERY and patron:
        queries.append("%s %s" % (TYPE_QUERY[kind], patron))
    return ["%s %s" % (q, city) for q in queries]


def street_query(street):
    words = [w for w in (street or "").split() if not w.endswith(".") and name_key(w) not in STREET_PREFIXES]
    return " ".join(words)


def street_poi_candidates(school, features):
    """Another secondary school or a complex on the stated street, or a complex with the school's patron."""
    name, street = school["name"], school.get("street")
    kind, patron = school_kind(name), patron_key(name)
    accepted = []
    for feature in features:
        props = feature.get("properties") or {}
        theirs = school_kind(props.get("name"))
        if not (is_school_poi(feature, school) and in_district(feature, school)):
            continue
        if same_street(street, address_street(props)) and theirs in (SCHOOL_TYPES | {"complex"}) - {kind}:
            accepted.append(feature)
        elif theirs == "complex" and patron and patron_key(props.get("name")) == patron:
            accepted.append(feature)
    return places(accepted)


def street_centroid(school, features):
    segments = [f for f in features if (f.get("properties") or {}).get("osm_key") == "highway" and in_area(f, school)
                and in_district(f, school) and same_street(school.get("street"), f["properties"].get("name"))]
    points = [(f["geometry"]["coordinates"][1], f["geometry"]["coordinates"][0]) for f in segments]
    if not points or max(distance_m(a, b) for a in points for b in points) > STREET_SPREAD_METERS:
        return None
    return sum(p[0] for p in points) / len(points), sum(p[1] for p in points) / len(points)


def osm_ref(props):
    return "%s%s" % (props.get("osm_type") or "", props.get("osm_id") or "")


def matched(school, lat, lon, precision, props=None):
    result = {"lat": lat, "lon": lon, "geocode_status": "matched", "geocode_precision": precision,
              "geocode_source": SOURCE, "geocode_osm_id": osm_ref(props) if props else None}
    own_address = not (school.get("number") or school.get("postcode")) or school.get("address_source") == "geocoder"
    own_poi = precision == "poi" and props and props.get("housenumber")
    if own_poi and own_address and same_street(school.get("street"), props.get("street")):
        result.update(number=props["housenumber"], postcode=props.get("postcode"), address_source="geocoder")
    return result


def not_found(status):
    return {"lat": None, "lon": None, "geocode_status": status, "geocode_precision": None,
            "geocode_source": None, "geocode_osm_id": None}


def geocode_school(school, fetch):
    """Return the geocoding fields for one school record."""
    city = school.get("city") or "Warszawa"
    seen, features = set(), []

    def ask(query):
        if query not in seen:
            seen.add(query)
            features.extend(fetch(query).get("features") or [])

    ask("%s %s" % (school["name"], city))
    found = name_candidates(school, features)
    if not found or all(off_street(school, p[2]) for p in found):
        for query in variant_queries(school, city):
            ask(query)
        found = name_candidates(school, features)
    if len(found) > 1:
        return not_found("ambiguous")
    if found:
        lat, lon, feature = found[0]
        return matched(school, lat, lon, "poi", feature["properties"])
    street = street_query(school.get("street"))
    if not street:
        return not_found("unknown")
    ask("szkoła %s %s" % (street, city))
    ask("Zespół Szkół %s %s" % (street, city))
    if patron_word(school["name"]):
        ask("Zespół Szkół %s %s" % (patron_word(school["name"]), city))
    found = street_poi_candidates(school, features)
    if len(found) == 1:
        lat, lon, feature = found[0]
        return matched(school, lat, lon, "poi_street", feature["properties"])
    ask("%s %s" % (street, city))
    centroid = street_centroid(school, features)
    if centroid:
        return matched(school, centroid[0], centroid[1], "street")
    return not_found("unknown")


def has_coordinates(school):
    return school.get("geocode_status") == "matched" and school.get("lat") is not None and school.get("lon") is not None


def geocode_all(schools, fetch, force=False, upgrade=False):
    """Update records in place; returns counts per status plus ``skipped``.

    Matched records are skipped unless ``force`` (redo all) or ``upgrade`` (retry the
    approximate ``street``/``poi_street`` ones and keep them unless a finer match is found).
    Coordinates given by the source (``geocode_precision: "source"``) are never replaced.
    """
    counts = {"matched": 0, "ambiguous": 0, "unknown": 0, "skipped": 0}
    for school in schools:
        retry_approximate = upgrade and school.get("geocode_precision") in ("street", "poi_street")
        source_coordinates = school.get("geocode_precision") == "source" and has_coordinates(school)
        if source_coordinates or (has_coordinates(school) and not force and not retry_approximate):
            counts["skipped"] += 1
            continue
        result = geocode_school(school, fetch)
        if retry_approximate and not force and RANK.get(result["geocode_precision"], 0) <= RANK[school["geocode_precision"]]:
            counts["skipped"] += 1
            continue
        if school.get("address_source") == "geocoder":
            school.update(number=None, postcode=None, address_source=None)
        school.update(result)
        counts[result["geocode_status"]] += 1
    return counts


def geocode_file(path, fetch, force=False, upgrade=False):
    with open(path, encoding="utf-8") as f:
        document = json.load(f)
    counts = geocode_all(document["records"], fetch, force=force, upgrade=upgrade)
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
    parser.add_argument("--upgrade", action="store_true",
                        help="also retry approximate matches (street, poi_street); keep them unless a finer match is found")
    args = parser.parse_args(argv)
    counts = geocode_file(args.schools, photon_fetch(args.photon), force=args.force, upgrade=args.upgrade)
    print("matched %(matched)d, ambiguous %(ambiguous)d, unknown %(unknown)d, skipped %(skipped)d" % counts)


if __name__ == "__main__":
    main(sys.argv[1:])
