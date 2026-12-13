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
The real page layout was not inspected (terms unconfirmed), so the header
aliases are an assumption to verify manually before the first real run.
"""
import json
import os
import re
import sys
from html.parser import HTMLParser
from urllib.parse import urlsplit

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
    def __init__(self, key, name, page_url, source_kind=SOURCE_KIND, extra_columns=None):
        # extra_columns: optional integer columns of this area, {field: header aliases};
        # 0 is a valid value there (for example no free seats left), empty is None.
        self.extra_columns = dict(extra_columns or {})
        if source_kind != SOURCE_KIND:
            raise ValueError("only official public sources are allowed")
        parts = urlsplit(page_url)
        if parts.scheme != "https" or not parts.hostname:
            raise ValueError("page_url must be https")
        self.key, self.name, self.page_url, self.source_kind = key, name, page_url, source_kind
        self.host = parts.hostname


AREAS = {a.key: a for a in (
    OmikronArea("powiat-piaseczynski", "powiat piaseczyński", "https://powiatpiaseczynski.e-omikron.pl"),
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


def main(argv):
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
