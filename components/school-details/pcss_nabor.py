"""Parse the public offer table of a Nabor PCSS portal (one adapter, config per area).

Covers powiat plonski (issue #54) and powiat zyrardowski (issue #55), both served by
``nabor.pcss.pl``. Only official public sources are used (the powiat's own admission
portal); every area in ``AREAS`` carries ``source_kind = "official_public"`` and the
parser refuses an area that does not. Secondary or commercial sources are not ingested.

The parser is pure (no network). It reads HTML with the standard library and expects
one table whose header row is exactly ``EXPECTED_HEADER``. The page layout was NOT
checked against the live portal (terms of reuse unconfirmed, nothing was fetched):
a different layout raises ``ValueError`` instead of being guessed, and rows that do not
fit go to ``unparsed`` with a reason. Empty cells become ``None``, never ``0``.
"""
import datetime
import json
import re
import sys
from html.parser import HTMLParser
from urllib.parse import urlsplit

SCHEMA_VERSION = 1
SOURCE_KIND = "official_public"
AREAS = {
    "plonsk": {"powiat": "płoński", "url": "https://nabor.pcss.pl/plonsk", "source_kind": SOURCE_KIND},
    "zyrardow": {"powiat": "żyrardowski", "url": "https://nabor.pcss.pl/zyrardow", "source_kind": SOURCE_KIND},
}
EXPECTED_HEADER = ("szkoła", "oddział", "typ szkoły", "przedmioty rozszerzone", "języki", "liczba miejsc")
SCHOOL, CLASS_LABEL, SCHOOL_TYPE, SUBJECTS, LANGUAGES, SEATS = range(6)
SCHOOL_TYPES = {
    "lo": "LO",
    "liceum ogólnokształcące": "LO",
    "technikum": "technikum",
    "branżowa szkoła i stopnia": "branzowa I stopnia",
    "szkoła branżowa i stopnia": "branzowa I stopnia",
}
YEAR = re.compile(r"\b(\d{4}/\d{4})\b")
EMPTY = {"", "-", "–"}


class _Tables(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables, self.text, self._row, self._cell, self._skip, self._depth = [], [], None, None, 0, 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._skip += 1
        elif tag == "table":
            self._depth += 1
            if self._depth > 1:
                raise ValueError("nested tables are not supported")
            self.tables.append([])
        elif tag == "tr" and self._depth:
            self._row = []
            self.tables[-1].append(self._row)
        elif tag in ("td", "th") and self._row is not None:
            self._cell = []

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self._skip = max(0, self._skip - 1)
        elif tag in ("td", "th") and self._cell is not None:
            self._row.append(clean("".join(self._cell)))
            self._cell = None
        elif tag == "tr":
            self._row = None
        elif tag == "table":
            self._depth = max(0, self._depth - 1)

    def handle_data(self, data):
        if self._skip:
            return
        self.text.append(data)
        if self._cell is not None:
            self._cell.append(data)


def clean(value):
    """Collapse whitespace; empty or missing cells become None."""
    if value is None:
        return None
    text = " ".join(str(value).split())
    return text or None


def extract_tables(html):
    """Return (tables, page_text); a table is a list of rows of cleaned cell texts."""
    parser = _Tables()
    parser.feed(html)
    parser.close()
    return parser.tables, " ".join(parser.text)


def parse_seats(value):
    """Return (seats, ok): empty -> (None, True); positive whole number -> (n, True)."""
    if value is None or value in EMPTY:
        return None, True
    if value.isascii() and value.isdecimal() and int(value) > 0:
        return int(value), True
    return None, False


def parse_row(row):
    """Return (record, None) or (None, reason) for one data row."""
    if len(row) != len(EXPECTED_HEADER):
        return None, "unexpected number of cells"
    name, type_raw = row[SCHOOL], row[SCHOOL_TYPE]
    if not name:
        return None, "missing school name"
    school_type = SCHOOL_TYPES.get((type_raw or "").lower())
    if school_type is None:
        return None, "unknown school type"
    seats, ok = parse_seats(row[SEATS])
    if not ok:
        return None, "invalid number of seats"
    subjects_raw = None if row[SUBJECTS] in EMPTY else row[SUBJECTS]
    subjects = None
    if subjects_raw:
        subjects = [s for s in (clean(p) for p in re.split(r"[,;/]", subjects_raw)) if s] or None
        if subjects and len(subjects) > 3:
            return None, "more than three extended subjects"
    languages = None if row[LANGUAGES] in EMPTY else row[LANGUAGES]
    return {
        "name": name,
        "school_type": school_type,
        "school_type_raw": type_raw,
        "class_label_raw": row[CLASS_LABEL],
        "extended_subjects": subjects or None,
        "extended_subjects_raw": subjects_raw,
        "language_track_raw": languages,
        "seats": seats,
        "parse_status": "parsed" if seats is not None else "partial",
    }, None


def parse_html(html, area):
    """Return (records, unparsed, metadata) for the offer page of ``area``.

    Raises ValueError for an unknown or non-official area, nested tables, or when no
    table with the expected header exists (for example a script-rendered page shell).
    """
    config = AREAS.get(area)
    if config is None:
        raise ValueError("unknown area: %s" % area)
    if config["source_kind"] != SOURCE_KIND:
        raise ValueError("only official public sources are ingested")
    tables, text = extract_tables(html)
    matching = [t for t in tables if t and tuple((c or "").lower() for c in t[0]) == EXPECTED_HEADER]
    if not matching:
        raise ValueError("offer table with the expected header not found")
    years = sorted(set(YEAR.findall(text)))
    year = years[0] if len(years) == 1 else None
    records, unparsed = [], []
    for t_index, table in enumerate(matching, 1):
        for r_index, row in enumerate(table[1:], 2):
            if all(c is None for c in row):
                continue
            record, reason = parse_row(row)
            if record is None:
                unparsed.append({"table": t_index, "row": r_index, "reason": reason, "cells": list(row)})
                continue
            record.update({"powiat": config["powiat"], "school_year": year, "source_kind": config["source_kind"],
                           "source_table": t_index, "source_row": r_index})
            records.append(record)
    return records, unparsed, {
        "system": "pcss", "area": area, "powiat": config["powiat"], "school_year": year,
        "source_kind": config["source_kind"], "tables_found": len(matching),
    }


def read_sidecar(path, area):
    """Return (source_url, retrieved_at) from ``<file>.meta.json``.

    Each is None if absent or invalid; the URL must be https on the host of the area's source.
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
    if parts is None or parts.scheme != "https" or parts.hostname != urlsplit(AREAS[area]["url"]).hostname:
        url = None
    return url, when


def build_output(records, unparsed, metadata, source_url, retrieved_at):
    """Return the output object: schema version, metadata, records with provenance, unparsed."""
    metadata = dict(metadata, source_url=source_url, retrieved_at=retrieved_at)
    records = [dict(r, source_url=source_url, retrieved_at=retrieved_at) for r in records]
    return {"schema_version": SCHEMA_VERSION, "metadata": metadata, "records": records, "unparsed": unparsed}


def main(argv):
    if len(argv) != 4 or argv[1] not in AREAS:
        sys.exit("usage: pcss_nabor.py {%s} INPUT.html OUTPUT.json" % "|".join(AREAS))
    with open(argv[2], encoding="utf-8") as f:
        records, unparsed, metadata = parse_html(f.read(), argv[1])
    url, when = read_sidecar(argv[2], argv[1])
    with open(argv[3], "w", encoding="utf-8") as out:
        json.dump(build_output(records, unparsed, metadata, url, when), out, ensure_ascii=False, indent=1)
    print("parsed %d rows, %d unparsed" % (len(records), len(unparsed)))


if __name__ == "__main__":
    main(sys.argv)
