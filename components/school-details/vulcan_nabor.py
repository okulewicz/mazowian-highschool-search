"""Shared parser for VULCAN Nabor style offer pages (one config entry per area).

Pure: it works on an HTML string, never on the network (see ``fetch_vulcan_files.py``
for the connector). Each area is only a config entry in ``AREAS``.

Source rule (owner decision, 13 Dec 2026): only official public sources are
published: websites of schools and of the organs running them (and the admission
portals they operate). Secondary or commercial sources (rankings, aggregators,
paid portals) are not ingested. ``source_kind`` records this on every area and
record, and an area with any other kind is rejected.

Expected layout (assumption to confirm on the first real page; any mismatch of
the header raises ValueError instead of guessing): a table with the header
``Szkola | Oddzial | Przedmioty rozszerzone | Liczba miejsc``. Unknown or empty
cells become ``None`` (never 0); rows that do not fit go to ``unparsed`` with a
reason. ``school_id`` stays ``None``: it is assigned by ``school-discovery``.
"""
import datetime
import json
import os
import re
import sys
from html.parser import HTMLParser
from urllib.parse import urlsplit

SOURCE_KIND = "official_public"

# Add an area by adding an entry; nothing else in the code changes.
AREAS = {
    "warszawski-zachodni": {
        "area_name": "powiat warszawski zachodni",
        "base_url": "https://rekrutacja.zs1-blonie.pl/",
        "source_kind": SOURCE_KIND,
        "issue": 85,
    },
    "minski": {
        "area_name": "powiat miński",
        "base_url": "https://minskmazowiecki.edu.com.pl/",
        "source_kind": SOURCE_KIND,
        "issue": 59,
    },
    "grodziski": {
        "area_name": "powiat grodziski",
        "base_url": "https://powiatgrodziski.edu.com.pl/",
        "source_kind": SOURCE_KIND,
        "issue": 52,
        "note": "2026/27 plan published as a scan: needs OCR or manual entry; a page without the offer table raises ValueError",
    },
    # Issue #89: the organ running the schools and the admission system are still
    # unknown (recognition 13 Dec 2026), so there is no URL to read yet. The entry
    # stays "unresolved": it parses offline fixtures but cannot be fetched.
    "wolominski": {
        "area_name": "powiat wolominski",
        "base_url": None,
        "source_kind": None,
        "source_status": "unresolved",
        "issue": 89,
    },
    "otwocki": {
        "area_name": "powiat otwocki",
        "base_url": "https://otwock.edu.com.pl/",
        "source_kind": SOURCE_KIND,
        "issue": 63,
    },
    "nowodworski": {
        "area_name": "powiat nowodworski",
        "base_url": "https://mazowsze.edu.com.pl/",
        "source_kind": SOURCE_KIND,
        "issue": 60,
    },
}

EXPECTED_HEADER = ("szkola", "oddzial", "przedmioty rozszerzone", "liczba miejsc")
CYCLE = re.compile(r"\b(\d{4}/\d{4})\b")
EMPTY_MARKS = ("", "-", "--", "brak", "brak danych", "b.d.")
MAX_SUBJECTS = 3
SCHEMA_VERSION = 1


def validate_area(key, area):
    """Raise ValueError unless the area entry is complete, https and an official source.

    Exception: ``source_status == "unresolved"`` is allowed only with ``base_url`` and
    ``source_kind`` both None (no source chosen yet; such an area cannot be fetched).
    """
    if not area.get("area_name"):
        raise ValueError("area %s: missing area_name" % key)
    if area.get("source_status") == "unresolved":
        # No source chosen yet: nothing may be fetched and no kind is claimed.
        if area.get("base_url") is not None or area.get("source_kind") is not None:
            raise ValueError("area %s: an unresolved area has no base_url or source_kind" % key)
        return
    if area.get("source_kind") != SOURCE_KIND:
        raise ValueError("area %s: only official public sources are allowed" % key)
    parts = urlsplit(area.get("base_url") or "")
    if parts.scheme != "https" or not parts.hostname:
        raise ValueError("area %s: base_url must be an https URL" % key)


def get_area(key):
    if key not in AREAS:
        raise ValueError("unknown area: %s" % key)
    validate_area(key, AREAS[key])
    return AREAS[key]


def clean(value):
    """Collapse whitespace; empty or missing cells become None."""
    if value is None:
        return None
    text = " ".join(str(value).split())
    return text or None


def fold(text):
    """Lowercase and strip Polish diacritics, for header comparison only."""
    table = str.maketrans("ąćęłńóśźżĄĆĘŁŃÓŚŹŻ", "acelnoszzACELNOSZZ")
    return " ".join((text or "").translate(table).lower().split())


class _Collector(HTMLParser):
    """Collects headings and the rows of every table as lists of (is_header, text)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables, self.headings = [], []
        self._row = self._cell = self._heading = None

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self.tables.append([])
        elif tag == "tr" and self.tables:
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell = [tag == "th", []]
        elif tag in ("h1", "h2"):
            self._heading = []

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._cell is not None and self._row is not None:
            self._row.append((self._cell[0], clean("".join(self._cell[1]))))
            self._cell = None
        elif tag == "tr" and self._row is not None:
            self.tables[-1].append(self._row)
            self._row = None
        elif tag in ("h1", "h2") and self._heading is not None:
            self.headings.append(clean("".join(self._heading)))
            self._heading = None

    def handle_data(self, data):
        if self._cell is not None:
            self._cell[1].append(data)
        if self._heading is not None:
            self._heading.append(data)


def extract_cycle(headings):
    """Return the admission cycle (``2026/2027``) if the headings name exactly one."""
    found = {c for h in headings for c in CYCLE.findall(h or "")}
    return found.pop() if len(found) == 1 else None


def parse_seats(raw):
    """Return (seats, error). Empty marks and 0 give None (never a zero)."""
    if raw is None or raw.lower() in EMPTY_MARKS:
        return None, None
    if not raw.isdigit():
        return None, "invalid number of seats"
    return (int(raw) or None), None


def parse_subjects(raw):
    """Return (list or None, error); up to three extended subjects."""
    if raw is None or raw.lower() in EMPTY_MARKS:
        return None, None
    items = [s for s in (clean(p) for p in re.split(r"[,;/]", raw)) if s]
    if len(items) > MAX_SUBJECTS:
        return None, "more than three extended subjects"
    return items or None, None


def parse_row(cells):
    """Return (fields, None) or (None, reason) for one data row (list of cell texts)."""
    if len(cells) != len(EXPECTED_HEADER):
        return None, "unexpected number of cells"
    school, label, subjects_raw, seats_raw = cells
    if not school or not label:
        return None, "missing school name or class label"
    seats, error = parse_seats(seats_raw)
    subjects, error2 = parse_subjects(subjects_raw)
    if error or error2:
        return None, error or error2
    return {
        "school_name": school,
        "class_label_raw": label,
        "extended_subjects": subjects,
        "extended_subjects_raw": subjects_raw,
        "seats": seats,
        "seats_raw": seats_raw,
    }, None


def parse_offer_html(html, area_key):
    """Return (records, unparsed, metadata) for the offer table in ``html``.

    Raises ValueError for an unknown or non-official area, or when no table with
    the expected header exists. ``unparsed`` rows are numbered from 1 among the
    data rows and keep the reason and the raw cells.
    """
    area = get_area(area_key)
    collector = _Collector()
    collector.feed(html or "")
    collector.close()
    rows = next(
        (t for t in collector.tables
         if t and tuple(fold(c[1]) for c in t[0]) == EXPECTED_HEADER and all(c[0] for c in t[0])),
        None,
    )
    if rows is None:
        raise ValueError("offer table with the expected header not found")
    cycle = extract_cycle(collector.headings)
    records, unparsed = [], []
    for number, row in enumerate(rows[1:], start=1):
        cells = [c[1] for c in row]
        if all(c is None for c in cells):
            continue
        fields, reason = parse_row(cells)
        if fields is None:
            unparsed.append({"row": number, "reason": reason, "cells": cells})
            continue
        fields.update({
            "school_id": None,
            "school_year": cycle,
            "area": area_key,
            "source_kind": area["source_kind"],
            "source_row": number,
            "parse_status": "parsed",
        })
        records.append(fields)
    return records, unparsed, {
        "admission_cycle": cycle,
        "area": area_key,
        "area_name": area["area_name"],
        "source_kind": area["source_kind"],
        "coverage": "single_page",
        "note": area.get("note"),
    }


def read_sidecar(path, host):
    """Return (source_url, retrieved_at) from ``<file>.meta.json``; None for what is absent or invalid.

    The URL is accepted only when it is https and on the area's host.
    """
    try:
        with open(path + ".meta.json", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None, None
    if not isinstance(data, dict):
        return None, None
    url, when = data.get("source_url"), data.get("retrieved_at")
    try:
        datetime.datetime.fromisoformat(when.replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        when = None
    parts = urlsplit(url) if isinstance(url, str) else None
    ok = parts is not None and parts.scheme == "https" and host is not None and parts.hostname == host
    return (url if ok else None), when


def main(argv):
    if len(argv) != 4:
        sys.exit("usage: vulcan_nabor.py AREA INPUT.html OUTPUT.json")
    area = get_area(argv[1])
    with open(argv[2], encoding="utf-8") as f:
        records, unparsed, metadata = parse_offer_html(f.read(), argv[1])
    metadata["source_file"] = os.path.basename(argv[2])
    host = urlsplit(area["base_url"]).hostname if area["base_url"] else None
    metadata["source_url"], metadata["retrieved_at"] = read_sidecar(argv[2], host)
    for record in records:
        record["source_url"], record["retrieved_at"] = metadata["source_url"], metadata["retrieved_at"]
    with open(argv[3], "w", encoding="utf-8") as out:
        json.dump({"schema_version": SCHEMA_VERSION, "metadata": metadata, "records": records, "unparsed": unparsed}, out, ensure_ascii=False, indent=1)
    print("parsed %d rows, %d unparsed" % (len(records), len(unparsed)))


if __name__ == "__main__":
    main(sys.argv)
