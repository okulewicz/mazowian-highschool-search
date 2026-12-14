"""Shared parser for Asseco Omikron admission offer tables (one config entry per area).

Omikron sites render the offer with JavaScript, so the connector
(``fetch_omikron_files.py``) saves the rendered page and this module parses that
HTML. The parser is pure: no network, no files except in ``main``. The offer table
is found by its header row, which is validated against ``COLUMNS``; a changed layout
raises ``ValueError`` instead of being guessed. A row that does not match goes to
``unparsed`` with a reason, and an empty cell becomes ``None`` (never 0).

Only official public sources (school and school-operator sites) are ingested:
``OmikronArea.source_kind`` must be ``official_public``; secondary or commercial
sources are never used. Adding an area means adding one ``OmikronArea`` entry.
The real page layout was not inspected for the HTML-table parser (header aliases are an
assumption). The real ``powiat-piaseczynski`` page has no table: ``parse_api`` reads the
JSON answers the page itself receives (``omikron_offer.py api ...``).
"""
import json
import os
import re
import sys
from html.parser import HTMLParser
from urllib.parse import urlsplit

from warsaw_artifacts import class_type_from_text, source_id  # puts school-discovery on sys.path
from school_id import ascii_fold  # noqa: E402
from warsaw_plan import clean, parse_count, read_sidecar

SOURCE_KIND = "official_public"

# Canonical column -> accepted header texts (lower case). All but the profile are required.
COLUMNS = {
    "school_name": ("szkoła", "nazwa szkoły"),
    "class_label_raw": ("oddział", "klasa"),
    "profession_or_profile_raw": ("zawód / profil", "zawód", "profil"),
    "seats": ("liczba miejsc", "miejsca"),
}
OPTIONAL = {"profession_or_profile_raw"}
CYCLE = re.compile(r"\b(\d{4}/\d{4})\b")


class OmikronArea:
    def __init__(self, key, name, page_url, source_kind=SOURCE_KIND, extra_columns=None, powiat=None):
        # extra_columns: optional integer columns of this area, {field: header aliases};
        # 0 is a valid value there (for example no free seats left), empty is None.
        # powiat: the county name written to schools.json by the offer API parser.
        self.extra_columns = dict(extra_columns or {})
        self.powiat = powiat
        if source_kind != SOURCE_KIND:
            raise ValueError("only official public sources are allowed")
        parts = urlsplit(page_url)
        if parts.scheme != "https" or not parts.hostname:
            raise ValueError("page_url must be https")
        self.key, self.name, self.page_url, self.source_kind = key, name, page_url, source_kind
        self.host = parts.hostname


AREAS = {a.key: a for a in (
    OmikronArea("powiat-piaseczynski", "powiat piaseczyński", "https://powiatpiaseczynski.e-omikron.pl",
                powiat="piaseczyński"),
        OmikronArea("powiat-legionowski", "powiat legionowski", "https://rekrutacje-powiatlegionowski.pzo.edu.pl"),
    # Issue #68: the offer is partial and lists free seats of the supplementary round 2026.
    OmikronArea("powiat-pruszkowski", "powiat pruszkowski", "https://powiatpruszkowski.e-omikron.pl",
                extra_columns={"free_seats": ("wolne miejsca",)}),
)}


def is_allowed_url(area, url):
    """True only for https URLs on the area host with the default port and no credentials."""
    try:
        parts = urlsplit(url or "")
        return (parts.scheme == "https" and parts.hostname == area.host
                and parts.port in (None, 443) and parts.username is None and parts.password is None)
    except ValueError:
        return False


def map_header(header, extra_columns=None):
    """Return {canonical field: column index}; ValueError unless the header matches."""
    texts = [(clean(c) or "").lower() for c in header]
    extra = dict(extra_columns or {})
    mapping = {}
    for field, aliases in list(COLUMNS.items()) + list(extra.items()):
        found = [i for i, t in enumerate(texts) if t in aliases]
        if len(found) > 1:
            raise ValueError("ambiguous header column: %s" % field)
        if found:
            mapping[field] = found[0]
        elif field not in OPTIONAL and field not in extra:
            raise ValueError("missing header column: %s" % field)
    known = sum(COLUMNS.values(), ()) + sum(extra.values(), ())
    if any(t not in known for t in texts):
        raise ValueError("unexpected header column")
    return mapping


def parse_extra_count(raw):
    """Non-negative integer from an area-specific column, or None when invalid."""
    try:
        number = float(str(raw).strip().replace(",", "."))
    except ValueError:
        return None
    return int(number) if number >= 0 and number.is_integer() else None


def parse_rows(area, rows, school_year=None):
    """Return (records, unparsed, metadata); the first row is the header."""
    rows = [tuple(r) for r in rows]
    if not rows:
        raise ValueError("header row not found")
    mapping = map_header(rows[0], area.extra_columns)
    width = len(rows[0])
    records, unparsed = [], []
    for index, row in enumerate(rows[1:], start=2):
        if all(clean(c) is None for c in row):
            continue
        if len(row) != width:
            unparsed.append({"row": index, "reason": "cell count differs from header", "cells": [clean(c) for c in row]})
            continue
        name = clean(row[mapping["school_name"]])
        label = clean(row[mapping["class_label_raw"]])
        reason = None
        if not name or not label:
            reason = "missing school name or class label"
        seats_raw = row[mapping["seats"]]
        seats = None
        if reason is None and clean(seats_raw) is not None:
            try:
                number = float(str(seats_raw).strip().replace(",", "."))
            except ValueError:
                number = None
            seats = parse_count(number) if number is not None and number.is_integer() else None
            if seats is None:
                reason = "invalid number of seats"
        extras = {}
        for field in area.extra_columns:
            if reason is None and field in mapping and clean(row[mapping[field]]) is not None:
                value = parse_extra_count(row[mapping[field]])
                if value is None:
                    reason = "invalid %s" % field.replace("_", " ")
                extras[field] = value
            else:
                extras[field] = None
        if reason:
            unparsed.append({"row": index, "reason": reason, "cells": [clean(c) for c in row]})
            continue
        profile = mapping.get("profession_or_profile_raw")
        records.append({
            **extras,
            "school_name": name,
            "class_label_raw": label,
            "profession_or_profile_raw": clean(row[profile]) if profile is not None else None,
            "seats": seats,
            "school_year": school_year,
            "source_row": index,
        })
    return records, unparsed, {
        "area": area.key, "source_kind": area.source_kind, "admission_cycle": school_year,
    }


class _Tables(HTMLParser):
    """Collect tables as lists of rows of cell text; script and style content is ignored."""

    def __init__(self):
        super().__init__()
        self.tables, self.title, self.text = [], "", []
        self._skip = self._in_title = False
        self._cell = None

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._skip = True
        elif tag == "title":
            self._in_title = True
        elif tag == "table":
            self.tables.append([])
        elif tag == "tr" and self.tables:
            self.tables[-1].append([])
        elif tag in ("td", "th") and self.tables and self.tables[-1]:
            self._cell = []

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self._skip = False
        elif tag == "title":
            self._in_title = False
        elif tag in ("td", "th") and self._cell is not None:
            self.tables[-1][-1].append(" ".join("".join(self._cell).split()) or None)
            self._cell = None

    def handle_data(self, data):
        if self._skip:
            return
        if self._in_title:
            self.title += data
        if self._cell is not None:
            self._cell.append(data)
        self.text.append(data)


def parse_html(area, html):
    """Parse a rendered offer page; exactly one table must have a valid header."""
    page = _Tables()
    page.feed(html)
    matches = []
    for table in page.tables:
        if table:
            try:
                map_header(table[0], area.extra_columns)
            except ValueError:
                continue
            matches.append(table)
    if len(matches) != 1:
        raise ValueError("expected exactly one offer table, found %d" % len(matches))
    cycles = set(CYCLE.findall(page.title))
    return parse_rows(area, matches[0], next(iter(cycles)) if len(cycles) == 1 else None)


LIST_SEPARATOR = "╔═╝╞╛╔╕╖"  # the offer API joins the values of a multiple-choice field with this string
SCHOOL_TYPE_STEMS = (("liceum", "LO"), ("technikum", "technikum"), ("branzow", "branzowa I stopnia"))
CYCLE_NOTE = ("the offer pages carry no school year in their data: it is the operator's choice (--school-year), "
              "taken from the school descriptions that name the year")


def api_text(value):
    return " ".join(str(value).split()) or None if value is not None else None


def api_number(value):
    """Number of classes: ``1``, ``0.5``, ``0,5`` or ``1/2``; None when unreadable or not positive."""
    text = api_text(value)
    if text is None:
        return None
    try:
        if "/" in text:
            top, bottom = (float(p.replace(",", ".")) for p in text.split("/"))
            number = top / bottom
        else:
            number = float(text.replace(",", "."))
    except (ValueError, ZeroDivisionError):
        return None
    if number <= 0:
        return None
    return int(number) if number.is_integer() else number


def api_list(value):
    items = [api_text(p) for p in str(value or "").split(LIST_SEPARATOR)]
    return [i for i in items if i]


def school_type_from_name(name):
    tokens = ascii_fold(name or "").lower().split()
    return next((value for stem, value in SCHOOL_TYPE_STEMS if any(t.startswith(stem) for t in tokens)), None)


def api_street(address):
    street = api_text(address.get("street"))
    prefix = api_text(address.get("streetPrefix"))
    return " ".join(p for p in (prefix, street) if p) or None


def api_school(search_entry, details):
    """School fields from one ``searchSubmit`` entry and its ``schoolDetails`` answer."""
    short = search_entry["schoolShort"]
    detail = (details or {}).get("schoolOffer") or {}
    address = {**search_entry.get("address", {}), **{k: v for k, v in (detail.get("address") or {}).items() if v}}
    name = api_text(detail.get("fullName")) or api_text(short.get("name"))
    house, flat = api_text(address.get("house")), api_text(address.get("flat"))
    lat, lon = short.get("latitude"), short.get("longitude")
    valid = (isinstance(lat, (int, float)) and isinstance(lon, (int, float))
             and -90 <= lat <= 90 and -180 <= lon <= 180 and (lat, lon) != (0, 0))
    return {
        "name": name, "school_type": school_type_from_name(name), "street": api_street(address),
        "number": "%s/%s" % (house, flat) if house and flat else house, "postcode": api_text(address.get("zipcode")),
        "city": api_text(address.get("city")),
        "website_url": api_text(detail.get("homeSite") or search_entry.get("homeSite")),
        "public_status": api_text(((detail.get("schoolLong") or {}).get("sioPublicity"))),
        "lat": lat if valid else None, "lon": lon if valid else None,
    }


def api_class(point):
    """One admission point (a recruitment group) of ``schoolDetails`` as a class row."""
    offers = {}
    for item in point.get("admissionPointOffersForPublic") or []:
        label = api_text((item.get("offer") or {}).get("publicDisplayLabel"))
        if label:
            offers[label.lower()] = item
    value = lambda label: api_text((offers.get(label) or {}).get("offerValue"))  # noqa: E731
    listed = lambda label: api_list((offers.get(label) or {}).get("offerValue"))  # noqa: E731
    name = api_text(point.get("name"))
    type_name = api_text((point.get("admissionPointType") or {}).get("name"))
    class_type = class_type_from_text(type_name)
    subjects = listed("przedmioty rozszerzone")
    languages = listed("pierwszy język obcy") + listed("drugi język obcy")
    professions = listed("zawód")
    groups = api_number(value("liczba oddziałów"))
    threshold = point.get("treshold")
    note = None
    if isinstance(threshold, (int, float)) and not isinstance(threshold, bool):
        note = "treshold: 0 w źródle (brak)" if threshold == 0 else "próg minimalny w źródle: %s (rodzaj punktów nieznany)" % threshold
    requirements = [label for label, item in offers.items()
                    if label.startswith("wymagane") and str(item.get("offerValue")).lower() == "true"]
    extra = {"source_row": point.get("id"), "class_type_raw": type_name,
             "qualification_group": api_text((point.get("qualificationGroup") or {}).get("name")),
             "qualifications_raw": "; ".join(listed("kwalifikacje w ramach zawodów")) or None,
             "sport_discipline": value("dyscyplina sportowa")}
    if len(subjects) > 3:
        extra["extended_subjects_raw"] = ", ".join(subjects)
    complete = (groups is not None and class_type is not None
                and (0 < len(subjects) <= 3 or bool(professions)))
    return {
        "key": value("identyfikator grupy rekrutacyjnej") or name, "class_label_raw": name,
        "class_code": value("identyfikator grupy rekrutacyjnej"), "class_type": class_type,
        "extended_subjects": subjects if 0 < len(subjects) <= 3 else None,
        "language_track_raw": "; ".join(languages) or None, "languages": languages or None,
        "groups_count": groups, "seats": None,
        "min_points": None, "max_points": None, "median_points": None, "points_kind": None,
        "points_note": note, "profession_raw": ", ".join(professions) or None,
        "bilingual_language": value("język obcy - poziom dwujęzyczny"),
        "non_point_requirements_raw": "; ".join(r.capitalize() for r in requirements) or None,
        "parse_status": "parsed" if complete else "partial",
        "extra": {k: v for k, v in extra.items() if v is not None},
    }


def parse_api(area, search, details_by_school, school_year):
    """Return the offer document (see ``source_artifacts``) from the saved API answers.

    ``search`` is the ``searchSubmit`` answer, ``details_by_school`` maps a school id to its
    ``schoolDetails`` answer. Anything unexpected is ``unparsed`` with a reason; a changed
    layout (no school list) raises ``ValueError`` instead of being guessed."""
    if not isinstance(search, dict) or not isinstance(search.get("schoolOfferList"), list):
        raise ValueError("searchSubmit answer has no schoolOfferList")
    if not re.fullmatch(r"\d{4}/\d{4}", school_year or ""):
        raise ValueError("school year (like 2026/2027) is required: the offer data does not state it")
    records, unparsed = [], []
    for index, entry in enumerate(search["schoolOfferList"]):
        try:
            school_id = entry["schoolShort"]["id"]
        except (KeyError, TypeError):
            unparsed.append({"entry": index, "reason": "school entry without schoolShort.id"})
            continue
        details = details_by_school.get(school_id)
        if not isinstance(details, dict) or not isinstance(details.get("admissionPointList"), list):
            unparsed.append({"school_id": school_id, "reason": "no usable schoolDetails answer"})
            continue
        try:
            school = api_school(entry, details)
        except (AttributeError, TypeError, ValueError):
            unparsed.append({"school_id": school_id, "reason": "unexpected school structure"})
            continue
        if not school["name"] or not school["city"]:
            unparsed.append({"school_id": school_id, "reason": "missing school name or city"})
            continue
        for point in details["admissionPointList"]:
            if not isinstance(point, dict) or not api_text(point.get("name")):
                unparsed.append({"school_id": school_id, "reason": "admission point without name"})
                continue
            try:
                records.append({"school": school, "class": api_class(point)})
            except (AttributeError, TypeError, ValueError):
                unparsed.append({"school_id": school_id, "reason": "unexpected structure of admission point %s" % point.get("id")})
    return {
        "metadata": {
            "schema_version": 1, "area": area.key, "source_kind": area.source_kind,
            "source_id": source_id("omikron-" + area.key, school_year), "admission_cycle": school_year,
            "admission_cycle_note": CYCLE_NOTE, "powiat": area.powiat,
            "source_title": "Informator o ofercie (Asseco Omikron), %s" % area.name,
            "source_publisher": "%s (system Asseco Omikron)" % area.host,
            "coordinates_source": "%s (współrzędne szkoły z oficjalnej strony oferty)" % area.host,
        },
        "records": records, "unparsed": unparsed,
    }


def read_api_dir(directory):
    """Load ``search.json`` and ``school-<id>.json`` files written by the connector's ``--offer-api`` mode."""
    def load(name):
        with open(os.path.join(directory, name), encoding="utf-8") as f:
            return json.load(f)
    details = {}
    for name in os.listdir(directory):
        match = re.fullmatch(r"school-(\d+)\.json", name)
        if match:
            details[int(match.group(1))] = load(name)
    return load("search.json"), details


def main_api(argv):
    if len(argv) != 6 or argv[2] not in AREAS:
        sys.exit("usage: omikron_offer.py api AREA INPUT_DIR SCHOOL_YEAR(2026/2027) OUTPUT.json\n"
                 "INPUT_DIR comes from fetch_omikron_files.py --offer-api (search.json, school-<id>.json, offer.meta.json)")
    area, directory, year, output = AREAS[argv[2]], argv[3], argv[4], argv[5]
    url, when = read_sidecar(os.path.join(directory, "offer"))
    if not url or not is_allowed_url(area, url) or not when:
        sys.exit("missing or invalid offer.meta.json in %s (source_url on the area host, retrieved_at): refusing to emit" % directory)
    search, details = read_api_dir(directory)
    offer = parse_api(area, search, details, year)
    offer["metadata"]["source_url"], offer["metadata"]["retrieved_at"] = url, when
    with open(output, "w", encoding="utf-8") as out:
        json.dump(offer, out, ensure_ascii=False, indent=1)
    print("parsed %d classes of %d schools, %d unparsed" % (
        len(offer["records"]), len({r["school"]["name"] + str(r["school"]["street"]) for r in offer["records"]}),
        len(offer["unparsed"])))


def main(argv):
    if len(argv) > 1 and argv[1] == "api":
        return main_api(argv)
    if len(argv) != 4 or argv[1] not in AREAS:
        sys.exit("usage: omikron_offer.py AREA(%s) INPUT.html OUTPUT.json" % "|".join(AREAS))
    area = AREAS[argv[1]]
    url, when = read_sidecar(argv[2])
    if not url or not is_allowed_url(area, url) or not when:
        sys.exit("missing or invalid %s.meta.json (source_url on the area host, retrieved_at): refusing to emit" % argv[2])
    with open(argv[2], encoding="utf-8") as f:
        records, unparsed, metadata = parse_html(area, f.read())
    metadata["schema_version"] = 1
    metadata["source_file"] = os.path.basename(argv[2])
    metadata["source_url"], metadata["retrieved_at"] = url, when
    with open(argv[3], "w", encoding="utf-8") as out:
        json.dump({"metadata": metadata, "records": records, "unparsed": unparsed}, out, ensure_ascii=False, indent=1)
    print("parsed %d rows, %d unparsed" % (len(records), len(unparsed)))


if __name__ == "__main__":
    main(sys.argv)
