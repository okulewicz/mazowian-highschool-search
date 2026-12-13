"""Parse the text of the Warsaw "Minimalna liczba punktow" admission table.

The table lists, per class (oddzial): district, school, class label, class type and
the minimum, maximum and median points of the last recruitment round. Extraction of
text from the PDF is separate (see ``main``); this module only parses text, so tests
need no network, PDF or regional data.
"""
import json
import os
import re
import sys

DISTRICTS = (
    "Bemowo", "Białołęka", "Bielany", "Mokotów", "Ochota", "Praga-Południe",
    "Praga-Północ", "Rembertów", "Śródmieście", "Targówek", "Ursus", "Ursynów",
    "Wawer", "Wesoła", "Wilanów", "Włochy", "Wola", "Żoliborz",
)
DISTRICT_RE = "|".join(re.escape(d) for d in DISTRICTS)
ROW_START = re.compile(r"(?m)^(\d{1,5}) (?=(?:%s)\s)" % DISTRICT_RE)
PAGE_FOOTER = re.compile(
    r"Minimalna liczba punktów, z jaką kandydaci.*?Data przygotowania raportu:\s*\d{2}\.\d{2}\.\d{4}",
    re.DOTALL,
)
CLASS_TYPES = re.compile(
    r"\b(?:ogólnodostępn|dwujęzyczn|integracyjn|sportow|międzynarodow)[ya]$"
)
CYCLE = re.compile(r"\b(\d{4}/\d{4})\b")
REPORT_DATE = re.compile(r"Data przygotowania raportu:\s*(\d{2})\.(\d{2})\.(\d{4})")
SUBJECTS = re.compile(r"[a-ząćęłńóśźż]{2,6}(?:, [a-ząćęłńóśźż]{2,6})*")
POINTS = r"(?:\d+(?:,\d+)?|[^\W\d_]+)"
ROW = re.compile(
    r"^(?P<lp>\d+) (?P<district>%s) (?P<rest>.+?) (?P<min>%s) (?P<max>%s) (?P<median>%s)$"
    % (DISTRICT_RE, POINTS, POINTS, POINTS)
)
LABEL = re.compile(r"(?P<school>.+?) (?P<label>\S+ - \((?P<kind>[^)]+)\) - .+)$")


def parse_points(token):
    """Return (value, special): a number, or None plus the raw text (e.g. Laureat)."""
    if re.fullmatch(r"\d+(?:,\d+)?", token):
        return float(token.replace(",", ".")), None
    return None, token


def split_label(label):
    """Split ``1B - (O) - mat, geo, ang (ang - niem) ogolnodostepny``.

    Returns subjects, language track and class type. The class type is the text
    after the last closing bracket. Subjects and languages are returned only for
    the plain layout of abbreviated subjects followed by a bracketed language
    track; vocational labels that embed a profession name stay unparsed (``None``)
    and are available through the raw label. Without any bracket the class type is
    taken only when the label ends with a known type word, otherwise it is ``None``.
    """
    head = re.match(r"\S+ - \([^)]+\) - (?P<rest>.+)$", label)
    rest = head.group("rest")
    end = rest.rfind(")")
    if end < 0:
        known = CLASS_TYPES.search(rest)
        return None, None, rest[known.start():] if known else None
    class_type = rest[end + 1:].strip() or None
    start = rest.find("(")
    subjects_text = rest[:start].strip()
    if not SUBJECTS.fullmatch(subjects_text):
        return None, None, class_type
    return subjects_text.split(", "), rest[start + 1:end].strip(), class_type


def extract_metadata(text):
    """Return the admission cycle(s) and report date(s) found in page footers."""
    footers = [m.group(0) for m in PAGE_FOOTER.finditer(text)]
    cycles = sorted({c for f in footers for c in CYCLE.findall(f)})
    dates = sorted({"%s-%s-%s" % (y, m, d) for f in footers for d, m, y in REPORT_DATE.findall(f)})
    return {"admission_cycles": cycles, "report_dates": dates}


def parse_text(text):
    """Return (records, unparsed_rows); nothing is guessed for unrecognised rows."""
    text = PAGE_FOOTER.sub("", text)
    starts = list(ROW_START.finditer(text))
    records, unparsed = [], []
    for position, match in enumerate(starts):
        end = starts[position + 1].start() if position + 1 < len(starts) else len(text)
        row = " ".join(text[match.start():end].split())
        parsed = ROW.match(row)
        label = LABEL.match(parsed.group("rest")) if parsed else None
        if not parsed or not label:
            unparsed.append(row)
            continue
        subjects, languages, class_type = split_label(label.group("label"))
        record = {
            "lp": int(parsed.group("lp")),
            "district": parsed.group("district"),
            "school": label.group("school"),
            "class_label": label.group("label"),
            "class_code": label.group("label").split(" - ")[0],
            "class_kind": label.group("kind"),
            "extended_subjects": subjects,
            "languages": languages,
            "class_type": class_type,
        }
        special = {}
        for name in ("min", "max", "median"):
            value, raw = parse_points(parsed.group(name))
            record[name + "_points"] = value
            if raw:
                special[name] = raw
        record["special"] = special
        records.append(record)
    return records, unparsed


def main(argv):
    if len(argv) != 3:
        sys.exit("usage: warsaw_thresholds.py INPUT.pdf OUTPUT.json")
    from pypdf import PdfReader  # only needed for the real PDF; see requirements.txt

    text = "\n".join(page.extract_text() for page in PdfReader(argv[1]).pages)
    records, unparsed = parse_text(text)
    metadata = extract_metadata(text)
    metadata["source_file"] = os.path.basename(argv[1])
    with open(argv[2], "w", encoding="utf-8") as out:
        json.dump({"metadata": metadata, "records": records, "unparsed": unparsed}, out, ensure_ascii=False, indent=1)
    print("parsed %d rows, %d unparsed" % (len(records), len(unparsed)))


if __name__ == "__main__":
    main(sys.argv)
