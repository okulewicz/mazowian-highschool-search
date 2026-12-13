"""Parse the Warsaw admission plan table ("Plan naboru do klas pierwszych ...").

The XLSX lists, per class group (oddzial): district, school type, school name,
street, class type, profession or bilingual language, number of classes and seats.
It has no street number, no extended subjects and no RSPO id. Reading the workbook
is separate (see ``main``); the row functions work on plain tuples, so tests need
no openpyxl, network or regional data. Nothing is guessed: a row that does not match
the expected layout goes to ``unparsed``, and an empty cell becomes ``None``.
"""
import json
import os
import re
import sys

EXPECTED_HEADER = ("dzielnica", "typ szkoły", "nazwa szkoły", "ulica", "typ oddziału")
SCHOOL_TYPES = {"LO": "LO", "T": "technikum", "BS I st.": "branzowa I stopnia"}
CLASS_TYPES = {
    "O": "ogolnodostepny",
    "I": "integracyjny",
    "D": "dwujezyczny",
    "S": "sportowy",
    "MS": "mistrzostwa sportowego",
    "MM": "miedzynarodowy",
    "KW": "wstepny",
    "OM": "mundurowy",
    "PW": "przygotowania wojskowego",
}
CYCLE = re.compile(r"\b(\d{4}/\d{4})\b")
DISTRICT, SCHOOL_TYPE, NAME, STREET, CLASS_TYPE, PROFESSION, GROUPS, SEATS = range(8)


def clean(value):
    """Collapse whitespace; empty or missing cells become None."""
    if value is None:
        return None
    text = " ".join(str(value).split())
    return text or None


def parse_count(value):
    """Return a positive number or None. Half groups (0.5) occur in the source."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if value <= 0:
        return None
    return int(value) if float(value).is_integer() else float(value)


def extract_cycle(title):
    """Return the admission cycle (for example ``2026/2027``) from the title row."""
    found = CYCLE.findall(title or "")
    return found[0] if len(set(found)) == 1 else None


def check_header(row):
    """Raise ValueError unless the header row has the expected leading columns."""
    cells = tuple((clean(c) or "").lower() for c in tuple(row)[:5])
    if cells != EXPECTED_HEADER:
        raise ValueError("unexpected header layout")


def parse_row(row):
    """Return (record, None) or (None, reason) for one data row."""
    cells = tuple(row) + (None,) * (8 - len(row))
    district, name = clean(cells[DISTRICT]), clean(cells[NAME])
    type_raw, class_code = clean(cells[SCHOOL_TYPE]), clean(cells[CLASS_TYPE])
    if not district or not name:
        return None, "missing district or school name"
    if type_raw not in SCHOOL_TYPES:
        return None, "unknown school type"
    if class_code not in CLASS_TYPES:
        return None, "unknown class type"
    groups, seats = cells[GROUPS], cells[SEATS]
    if (groups is not None and parse_count(groups) is None) or (seats is not None and parse_count(seats) is None):
        return None, "invalid number of classes or seats"
    school_type = SCHOOL_TYPES[type_raw]
    detail = clean(cells[PROFESSION])
    return {
        "district": district,
        "school_type": school_type,
        "school_type_raw": type_raw,
        "name": name,
        "street": clean(cells[STREET]),
        "class_type": CLASS_TYPES[class_code],
        "class_type_code": class_code,
        "profession_raw": detail if school_type != "LO" else None,
        "language_track_raw": detail if class_code == "D" else None,
        "profession_or_language_raw": detail,
        "groups_count": parse_count(groups),
        "seats": parse_count(seats),
    }, None


def is_note_row(row):
    """Rows without district, types and numbers (blank lines, the class type legend)."""
    cells = tuple(row) + (None,) * (8 - len(row))
    return all(cells[i] is None for i in (DISTRICT, SCHOOL_TYPE, CLASS_TYPE, GROUPS, SEATS))


def parse_rows(rows):
    """Return (records, unparsed, metadata) for the sheet rows (tuples of cell values).

    Rows are numbered like in the spreadsheet (from 1). ``unparsed`` keeps the
    row number, the reason and the raw cells. Raises ValueError if no header row
    is found or the columns are not the expected ones.
    """
    rows = [tuple(r) for r in rows]
    header = next((i for i, r in enumerate(rows) if r and clean(r[0]) == "Dzielnica"), None)
    if header is None:
        raise ValueError("header row not found")
    check_header(rows[header])
    title = next((clean(r[0]) for r in rows[:header] if clean(r[0])), None)
    start = header + 1
    if start < len(rows) and is_second_header(rows[start]):
        start += 1
    records, unparsed, notes = [], [], 0
    for index in range(start, len(rows)):
        row = rows[index]
        if is_note_row(row):
            notes += any(c is not None for c in row)
            continue
        record, reason = parse_row(row)
        if record is None:
            unparsed.append({"row": index + 1, "reason": reason, "cells": [clean(c) for c in row]})
            continue
        record["source_row"] = index + 1
        records.append(record)
    cycle = extract_cycle(title)
    for record in records:
        record["school_year"] = cycle
    return records, unparsed, {"admission_cycle": cycle, "title": title, "note_rows_skipped": notes}


def is_second_header(row):
    """The second header line has no district and only text above the number columns."""
    cells = tuple(row) + (None,) * (8 - len(row))
    return cells[DISTRICT] is None and isinstance(cells[GROUPS], str) and isinstance(cells[SEATS], str)


def main(argv):
    if len(argv) != 3:
        sys.exit("usage: warsaw_plan.py INPUT.xlsx OUTPUT.json")
    from openpyxl import load_workbook  # only needed for the real file; see requirements.txt

    workbook = load_workbook(argv[1], read_only=True, data_only=True)
    records, unparsed, metadata = parse_rows(workbook.active.iter_rows(values_only=True))
    metadata["source_file"] = os.path.basename(argv[1])
    with open(argv[2], "w", encoding="utf-8") as out:
        json.dump({"metadata": metadata, "records": records, "unparsed": unparsed}, out, ensure_ascii=False, indent=1)
    print("parsed %d rows, %d unparsed" % (len(records), len(unparsed)))


if __name__ == "__main__":
    main(sys.argv)
