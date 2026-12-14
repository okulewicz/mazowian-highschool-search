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

from warsaw_plan import read_sidecar
DISTRICTS = (
    "Bemowo", "Białołęka", "Bielany", "Mokotów", "Ochota", "Praga-Południe",
    "Praga-Północ", "Rembertów", "Śródmieście", "Targówek", "Ursus", "Ursynów",
    "Wawer", "Wesoła", "Wilanów", "Włochy", "Wola", "Żoliborz",
)
DISTRICT_RE = "|".join(re.escape(d).replace(r"\-", "[- ]") for d in DISTRICTS)
ROW_START = re.compile(r"(?m)^(\d{1,5}) (?=(?:%s)\s)" % DISTRICT_RE)
LINE_WRAP_HYPHEN = re.compile(r"(?<=[^\W\d_])-[ \t]*\n\s*(?=[^\W\d_])")
PAGE_FOOTER = re.compile(
    r"Minimalna liczba punktów, z jaką kandydaci.*?Data przygotowania raportu:\s*\d{2}\.\d{2}\.\d{4}",
    re.DOTALL,
)
CLASS_TYPES = re.compile(
    r"\b(?:integracyjny - część ogólnodostępna|mistrzostwa sportowego|przygotowania wojskowego"
    r"|(?:ogólnodostępn|dwujęzyczn|integracyjn|sportow|międzynarodow|mundurow|wstępn)[ya])$"
)
CYCLE = re.compile(r"\b(\d{4}/\d{4})\b")
REPORT_DATE = re.compile(r"Data przygotowania raportu:\s*(\d{2})\.(\d{2})\.(\d{4})")
SUBJECTS = re.compile(r"[a-ząćęłńóśźż]{2,6}(?:, [a-ząćęłńóśźż]{2,6})*")
POINTS = r"(?:\d+(?:,\d+)?|[^\W\d_]+)"
ROW = re.compile(
    r"^(?P<lp>\d+) (?P<district>%s) (?P<rest>.+?) (?P<min>%s) (?P<max>%s) (?P<median>%s)$"
    % (DISTRICT_RE, POINTS, POINTS, POINTS)
)
LABEL_KIND = re.compile(r" - \((?P<kind>[A-Za-z/]{1,4})\) - ")


def split_school_label(rest):
    """Split ``<school> <class code>[ - <discipline>] - (<kind>) - ...`` into (school, label, kind).

    The class code starts at the first word like ``1A``, ``1SlH``, ``0H``, ``1/1`` or a lone
    ``1`` (``1 LB/pływ.``) that does not follow ``nr``, and may have more words (``1A PŁ``,
    ``1A (ang/ros)``). Without such a word it is the last word before the first `` - ``
    (``A``). Returns None when the layout is not found.
    """
    kind = LABEL_KIND.search(rest)
    if not kind:
        return None
    words = rest[:kind.start()].split(" ")
    start = None
    for index in range(1, len(words)):
        word, previous = words[index], words[index - 1].lower().rstrip(".")
        if previous != "nr" and re.fullmatch(r"[01][^\W\d_]\S*|1(?:/\S+)?", word):
            start = index
            break
    if start is None:
        start = len(rest[:kind.start()].split(" - ")[0].split(" ")) - 1
        # Short codes such as ``kt1 kt2`` spread over more words.
        while start > 1 and re.fullmatch(r"[a-z]+\d+", words[start - 1]):
            start -= 1
    if start < 1:
        return None
    return " ".join(words[:start]), " ".join(words[start:]) + rest[kind.start():], kind.group("kind")


def balanced(text):
    depth = 0
    for char in text:
        depth += {"(": 1, ")": -1}.get(char, 0)
        if depth < 0:
            return False
    return depth == 0


def parse_points(token):
    """Return (value, special): a number, or None plus the raw text (e.g. Laureat)."""
    if re.fullmatch(r"\d+(?:,\d+)?", token):
        return float(token.replace(",", ".")), None
    return None, token


def split_label(label):
    """Split ``1B - (O) - mat, geo, ang (ang - niem) ogolnodostepny``.

    Returns subjects, language track, class type and profession. The class type is
    the text after the last closing bracket. A vocational label names the profession
    first (``Technik programista - mat (ang - niem)``); it is split off at the last
    `` - `` before the first bracket, or it opens the bracket
    (``mat (Technik informatyk - ang - niem)``), so it never ends up in the languages.
    Subjects and languages are returned only for
    abbreviated subjects followed by one balanced bracketed language track, otherwise
    ``None`` (raw label kept). Without any bracket the class type is taken only when
    the label ends with a known type word, otherwise it is ``None``.
    """
    rest = label[LABEL_KIND.search(label).end():]
    end = rest.rfind(")")
    if end < 0:
        known = CLASS_TYPES.search(rest)
        profession = rest.split(" - ")[0] if " - " in rest else None
        return None, None, rest[known.start():] if known else None, profession
    class_type = rest[end + 1:].strip() or None
    start = rest.find("(")
    subjects_text, profession = rest[:start].strip(), None
    if " - " in subjects_text:
        profession, subjects_text = subjects_text.rsplit(" - ", 1)
    languages = rest[start + 1:end].strip()
    head = languages.split(" - ", 1)
    if len(head) == 2 and head[0][:1].isupper():
        # The profession may open the bracket instead: ``mat (Technik informatyk - ang - niem)``.
        if profession:
            return None, None, class_type, None
        profession, languages = head
    if not SUBJECTS.fullmatch(subjects_text) or not balanced(languages):
        return None, None, class_type, profession
    return subjects_text.split(", "), languages, class_type, profession


def extract_metadata(text):
    """Return the admission cycle(s) and report date(s) found in page footers."""
    footers = [m.group(0) for m in PAGE_FOOTER.finditer(text)]
    cycles = sorted({c for f in footers for c in CYCLE.findall(f)})
    dates = sorted({"%s-%s-%s" % (y, m, d) for f in footers for d, m, y in REPORT_DATE.findall(f)})
    return {"admission_cycles": cycles, "report_dates": dates}


def parse_text(text):
    """Return (records, unparsed_rows); nothing is guessed for unrecognised rows.

    A word hyphenated at a line end (``Nowaka-`` / ``Jeziorańskiego``) is joined back.
    """
    text = LINE_WRAP_HYPHEN.sub("-", PAGE_FOOTER.sub("", text))
    starts = list(ROW_START.finditer(text))
    records, unparsed = [], []
    for position, match in enumerate(starts):
        end = starts[position + 1].start() if position + 1 < len(starts) else len(text)
        row = " ".join(text[match.start():end].split())
        parsed = ROW.match(row)
        label = split_school_label(parsed.group("rest")) if parsed else None
        if not parsed or not label:
            unparsed.append(row)
            continue
        school, class_label, kind = label
        subjects, languages, class_type, profession = split_label(class_label)
        record = {
            "lp": int(parsed.group("lp")),
            "district": parsed.group("district").replace(" ", "-"),
            "school": school,
            "class_label": class_label,
            "class_code": class_label.split(" - ")[0],
            "class_kind": kind,
            "extended_subjects": subjects,
            "languages": languages,
            "class_type": class_type,
            "profession": profession,
        }
        special = {}
        for name in ("min", "max", "median"):
            value, raw = parse_points(parsed.group(name))
            record[name + "_points"] = value
            if raw:
                special[name] = raw
        record["special"] = special
        records.append(record)
    move_code_words(records)
    return records, unparsed


def move_code_words(records):
    """Move short words wrongly left at the end of a school name to the class code.

    ``... Żmichowskiej A 1`` and ``... nr 1 at bt`` keep a code word in the school name when
    another row of the same district gives the name without it (``... Żmichowskiej 0W``);
    a doubled last word (``im. Mieszka I I TD``) is one name word plus one code word.
    """
    names = {(r["district"], r["school"]) for r in records}
    for record in records:
        words = record["school"].split(" ")
        moved = 0
        for count in (1, 2):
            tail = words[-count:]
            if len(words) > count + 1 and all(len(w) <= 3 and not w.isdigit() and w.lower() != "nr" for w in tail) \
                    and (record["district"], " ".join(words[:-count])) in names:
                moved = count
                break
        if not moved and len(words) > 2 and words[-1] == words[-2]:
            moved = 1
        if moved:
            record["school"] = " ".join(words[:-moved])
            record["class_label"] = " ".join(words[-moved:]) + " " + record["class_label"]
            record["class_code"] = record["class_label"].split(" - ")[0]


def build_document(text, path):
    """Return the output document for the PDF text; provenance comes from ``<path>.meta.json``."""
    records, unparsed = parse_text(text)
    metadata = extract_metadata(text)
    metadata["source_file"] = os.path.basename(path)
    metadata["source_url"], metadata["retrieved_at"] = read_sidecar(path)
    return {"metadata": metadata, "records": records, "unparsed": unparsed}


def main(argv):
    if len(argv) != 3:
        sys.exit("usage: warsaw_thresholds.py INPUT.pdf OUTPUT.json")
    from pypdf import PdfReader  # only needed for the real PDF; see requirements.txt

    text = "\n".join(page.extract_text() for page in PdfReader(argv[1]).pages)
    document = build_document(text, argv[1])
    with open(argv[2], "w", encoding="utf-8") as out:
        json.dump(document, out, ensure_ascii=False, indent=1)
    print("parsed %d rows, %d unparsed" % (len(document["records"]), len(document["unparsed"])))


if __name__ == "__main__":
    main(sys.argv)
