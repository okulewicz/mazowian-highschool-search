"""Offline import of official aggregate Piaseczno thresholds, not applicant lists."""
import argparse
from collections import defaultdict
from datetime import datetime
from html.parser import HTMLParser
import math
from pathlib import Path
import re
import sys

from source_artifacts import resolved_class_record
from warsaw_artifacts import Builder, SOURCE_KIND, source_id, write_json
from school_id import name_key

POWIAT = "piaseczyński"
COUNTY_URL = "https://piaseczno.pl/wp-content/uploads/2025/02/Punkty-zakwalifikowanych-rekrutacja-zasadnicza-2024-4.xls"
SCHOOL_URL = ("https://t1piaseczno.edupage.org/a/zasady-rekrutacji"
              "?eqa=dGV4dD10ZXh0L3RleHQxNCZzdWJwYWdlPTEmc2tnZHllYXI9MjAyNg%3D%3D")
HEADERS = ("miejscowosc", "typ szkoly", "szkola", "ulica", "typ oddzialu", "zawod klasa",
           "minimalna liczba punktow", "srednia liczba punktow", "maksymalna liczba punktow")
SCHOOL_TYPES = {"LO": "LO", "T": "technikum", "BS I st.": "branzowa I stopnia"}
TECHNIKUM = {"city": "Piaseczno", "street": "ul. Szpitalna", "number": "10",
             "school_type": "technikum", "name": "Technikum nr 1"}


def text(value):
    return " ".join(str(value).replace("\u200b", "").split())


def points(value):
    if not value:
        return None
    result = float(str(value).replace(",", "."))
    if not math.isfinite(result) or result < 0:
        raise ValueError(f"invalid points: {value!r}")
    return result or None


def record(school, label, row, minimum, maximum=None, profession=None, language=None, **extra):
    return {"school": school, "class": {
        "class_label_raw": label, "min_points": minimum, "max_points": maximum,
        "profession_raw": profession, "language_track_raw": language, "parse_status": "parsed",
        "extra": {"source_row": row, **extra},
    }}


def county_rows(rows):
    if (len(rows) < 4 or not rows[0] or not rows[1] or "2024/2025" not in text(rows[0][0])
            or "powiat piaseczynski" not in name_key(rows[1][0])
            or tuple(map(name_key, rows[2])) != HEADERS):
        raise ValueError("unexpected Piaseczno 2024/2025 worksheet title or headers")
    records, unparsed = [], []
    for row, values in enumerate(rows[3:], 4):
        if len(values) != len(HEADERS):
            unparsed.append({"source_row": row, "reason": f"expected {len(HEADERS)} cells, got {len(values)}"})
            continue
        city, kind, name, address, _, label, minimum, mean, maximum = map(text, values)
        if not any((kind, name, address, label, minimum, mean, maximum)) and name_key(city) in (
                "", "licea ogolnoksztalcace", "technika", "branzowe szkoly i stopnia"):
            continue
        try:
            match = re.fullmatch(r"(.+?)\s+(\d+[A-Za-z]?)", address)
            if not (match and city and name and label and kind in SCHOOL_TYPES):
                raise ValueError("missing school, address, class or known school type")
            lo, avg, hi = map(points, (minimum, mean, maximum))
            numbers = [n for n in (lo, avg, hi) if n is not None]
            if numbers != sorted(numbers):
                raise ValueError("min/mean/max out of order")
            school = {"city": city, "name": name, "street": match[1], "number": match[2],
                      "school_type": SCHOOL_TYPES[kind]}
            records.append(record(school, label, row, lo, hi, label if kind != "LO" else None,
                                  source_points_raw={"min": minimum, "mean": mean, "max": maximum}))
        except ValueError as exc:
            unparsed.append({"source_row": row, "reason": str(exc)})
    return records, unparsed


class Paragraphs(HTMLParser):
    def __init__(self):
        super().__init__()
        self.paragraphs = []
        self.current = None

    def handle_starttag(self, tag, attrs):
        if tag == "p":
            self.current = []
        elif tag == "br" and self.current is not None:
            self.current.append("\n")

    def handle_endtag(self, tag):
        if tag == "p" and self.current is not None:
            self.paragraphs.append("".join(self.current))
            self.current = None

    def handle_data(self, data):
        if self.current is not None:
            self.current.append(data.replace("\n", " "))


def school_line(line, row):
    decimal = r"(\d+(?:[,.]\d+)?)"
    single = re.fullmatch(r"(Technik [^:]+?)\s*[-–]\s*" + decimal, line)
    if single:
        profession, values = single[1], [(None, single[2])]
    else:
        grouped = re.fullmatch(r"(Technik [^:]+):\s*klasa (.+)", line)
        if not grouped:
            raise ValueError("expected an admitted minimum")
        profession = grouped[1]
        parts = re.split(r",\s+(?=z językiem )", grouped[2])
        values = []
        for part in parts:
            match = re.fullmatch(r"(z językiem [\w]+)\s*[-–:]\s*" + decimal, part)
            if not match:
                raise ValueError("malformed language group")
            values.append((match[1], match[2]))
    records = []
    for language, raw in values:
        minimum = points(raw)
        if minimum is None:
            raise ValueError("expected a positive admitted minimum")
        label = f"{profession} ({language})" if language else profession
        records.append(record(TECHNIKUM, label, row, minimum,
                              profession=profession, language=language, source_points_raw=line))
    return records


def school_rows(html):
    parser = Paragraphs()
    parser.feed(html)
    starts = [i for i, paragraph in enumerate(parser.paragraphs[:-1]) if re.fullmatch(
        r"minimalna liczba punktow kandydatow przyjetych\s*do klas w roku 2025 2026", name_key(paragraph))]
    if len(starts) != 1:
        raise ValueError("expected one admitted-threshold heading for 2025/2026")
    records, unparsed = [], []
    for row, line in enumerate(parser.paragraphs[starts[0] + 1].splitlines(), 1):
        try:
            records.extend(school_line(text(line), row))
        except ValueError as exc:
            unparsed.append({"source_row": row, "reason": str(exc)})
    return records, unparsed


def import_thresholds(kind, content, retrieved_at):
    timestamp = datetime.fromisoformat(retrieved_at)
    if timestamp.utcoffset() is None:
        raise ValueError("retrieved_at needs a time zone")
    if kind == "county":
        year, points_kind, url, publisher = "2024/2025", "zakwalifikowani", COUNTY_URL, "Powiat Piaseczyński"
        records, unparsed = county_rows(content)
    else:
        year, points_kind, url, publisher = "2025/2026", "przyjeci", SCHOOL_URL, "Zespół Szkół Nr 1 w Piasecznie"
        records, unparsed = school_rows(content)
    for row in records:
        row["class"].update(points_year=int(year[:4]), points_kind=points_kind)
    return {"metadata": {
        "schema_version": 1, "source_id": source_id(f"piaseczno-thresholds-{kind}", year),
        "source_kind": SOURCE_KIND, "source_url": url, "retrieved_at": timestamp.isoformat(),
        "admission_cycle": year, "source_publisher": publisher, "powiat": POWIAT,
        "source_title": ("Progi zakwalifikowanych (rekrutacja zasadnicza)" if kind == "county"
                         else "Minimalne progi przyjętych (Technikum nr 1)"),
    }, "records": records, "unparsed": unparsed}


def address_key(school):
    street = re.sub(r"^ul ", "", name_key(school.get("street")))
    street = {"al brzoz": "aleja brzoz", "ks cz oszkiela": "ks czeslawa oszkiela"}.get(street, street)
    return (name_key(school.get("city")), street, name_key(school.get("number")), school.get("school_type"))


def merge(archive, schools, classes):
    metadata = archive["metadata"]
    source = metadata["source_id"]
    if (metadata.get("source_kind") != SOURCE_KIND or metadata.get("source_url") not in (COUNTY_URL, SCHOOL_URL)
            or archive["unparsed"] or not archive["records"]):
        raise ValueError(f"{source}: expected a nonempty official archive without unparsed rows")
    by_address = defaultdict(list)
    for school in schools["records"]:
        key = address_key(school)
        if school.get("powiat") == POWIAT and all(key):
            by_address[key].append(school)
    builder = Builder((), ())
    results = []
    for row in archive["records"]:
        candidates = by_address[address_key(row["school"])]
        if len(candidates) != 1:
            raise ValueError(f"{source}: missing or ambiguous school for {row['school']}")
        school = candidates[0]
        school_id = school["school_id"]
        unresolved = sorted({"ambiguous_key", "possible_rename"}.intersection(school.get("flags", [])))
        if unresolved:
            raise ValueError(f"{source}: unresolved school identity for {school_id}: {', '.join(unresolved)}")
        details = row["class"]
        results.append(resolved_class_record(builder, school_id, True, details, metadata,
                                             prefix=f"prog-{details['points_kind']}-"))
    kept = [row for row in classes["records"] if row.get("source") != source]
    return {**classes, "sources": sorted(set(classes["sources"]) | {source}), "records": kept + results}


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=("county", "school"))
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--retrieved-at", required=True, help="ISO 8601 timestamp of the input's download")
    args = parser.parse_args(argv)
    if args.kind == "county":
        import xlrd

        with xlrd.open_workbook(args.input) as book:
            sheet = book.sheet_by_name("Plan naboru 2024 2025")
            content = [sheet.row_values(i) for i in range(sheet.nrows)]
    else:
        content = args.input.read_text(encoding="utf-8")
    result = import_thresholds(args.kind, content, args.retrieved_at)
    write_json(args.output, result)
    if result["unparsed"] or not result["records"]:
        parser.exit(1, f"Threshold archive needs review: {result['unparsed']}\n")
    print(f"{args.kind}: {len(result['records'])} threshold rows")


if __name__ == "__main__":
    main(sys.argv[1:])
