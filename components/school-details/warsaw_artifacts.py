"""Write ``schools.json`` and ``classes.json`` for Warsaw from the two parser outputs.

Inputs are the JSON files written by ``warsaw_plan.py`` (admission plan, seats and
street) and ``warsaw_thresholds.py`` (points table, "zakwalifikowani do przyjecia").
Output follows the data contract in ``components/school-data-format``: the shared
envelope, unknown values as ``null`` (a threshold of ``0`` is a missing one), raw
source text kept, ``school_id`` from the shared function of ``school-discovery``.
Pure functions plus a small CLI; no network and no real data in the repository.

The two sources have no reliable common class key (the plan has no class code, the
points table has no seats), so they give separate class records tagged with ``source``
instead of a guessed join. Rows the parsers could not read stay in ``report.json``
(``plan_unparsed``, ``points_unparsed``); they have no school to attach to.
"""
import argparse
import copy
import datetime
import json
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "school-discovery"))

from school_id import IdRegistry, ascii_fold, name_key, slugify  # noqa: E402

CITY = "Warszawa"
POINTS_SCALE = 200
SOURCE_KIND = "official_public"
CLASS_TYPE_ENUM = {
    "ogolnodostepny", "dwujezyczny", "integracyjny", "sportowy", "mistrzostwa sportowego",
    "wstepny", "mundurowy", "miedzynarodowy",
}
TYPE_STEMS = (
    ("ogolnodostep", "ogolnodostepny"), ("dwujezyczn", "dwujezyczny"), ("integracyjn", "integracyjny"),
    ("mistrzostwa sportowego", "mistrzostwa sportowego"), ("sportow", "sportowy"),
    ("miedzynarodow", "miedzynarodowy"), ("wstepn", "wstepny"), ("mundurow", "mundurowy"),
)


def source_id(prefix, cycle):
    return "%s-%s" % (prefix, cycle.replace("/", "-"))


def class_type_from_text(text):
    folded = ascii_fold(text or "").lower()
    return next((value for stem, value in TYPE_STEMS if folded.startswith(stem)), None)


def clean_points(value):
    """A threshold is a positive number or None; ``0`` in the source means missing."""
    if value is None or value <= 0:
        return None
    return int(value) if float(value).is_integer() else float(value)


def points_note(record):
    notes = ["%s: %s" % (name, raw) for name, raw in record.get("special", {}).items()]
    zeros = [name for name in ("min", "max", "median") if record.get(name + "_points") == 0]
    notes += ["%s: 0 w źródle (brak)" % name for name in zeros]
    return "; ".join(notes) or None


def new_school(district, name, source, cycle, retrieved_at, city=CITY, powiat=None):
    return {
        "school_id": None, "rspo_id": None, "name": name, "aliases": [], "school_type": None,
        "public_status": None, "operator": None, "street": None, "number": None, "postcode": None,
        "city": city, "district": district if city == CITY else None, "gmina": None, "powiat": powiat,
        "lat": None, "lon": None, "geocode_status": "unknown", "website_url": None, "flags": [],
        "source": source, "retrieved_at": retrieved_at, "source_year": cycle,
    }


class Builder:
    def __init__(self, previous_schools, previous_classes, city=CITY, powiat=None, rebuilt=lambda source: False):
        """``rebuilt(source_id)`` tells which sources this run derives anew: their schools' ``ambiguous_key``
        comes from this run only, so a stale one carried forward from the previous publication is dropped."""
        self.schools = {s["school_id"]: copy.deepcopy(s) for s in previous_schools}
        for record in self.schools.values():
            if any(rebuilt(s) for s in (record.get("source") or "").split("; ")):
                record["flags"] = [f for f in record.get("flags") or [] if f != "ambiguous_key"]
        self.previous_classes = list(previous_classes)
        # Outside Warsaw the id's district slot is the city (the record's district stays empty).
        self.registry = IdRegistry({**s, "district": s.get("district") or s.get("city")} for s in self.schools.values())
        self.created_flags = {}
        self.sequence = {}
        self.resolved = {}
        self.city, self.powiat = city, powiat

    def resolve(self, row, name):
        """Rows with the same identity fields resolve once per run (no self-made ambiguity)."""
        street, school_type = row.get("street"), row.get("school_type")
        key = (name_key(row["district"]), name_key(name), name_key(street), school_type)
        if key not in self.resolved:
            self.resolved[key] = self.registry.resolve(row["district"], name, street=street, school_type=school_type)
        return self.resolved[key]

    def school(self, row, name, source, cycle, retrieved_at):
        """Resolve one source row to a school record; returns (record, resolution)."""
        resolution = self.resolve(row, name)
        record = self.schools.get(resolution.school_id)
        if record is None:
            record = new_school(row["district"], name, source, cycle, retrieved_at, self.city, self.powiat)
            record["school_id"] = resolution.school_id
            self.schools[resolution.school_id] = record
        for key in ("street", "school_type"):
            if record.get(key) is None and row.get(key):
                record[key] = row[key]
        sources = set(filter(None, (record.get("source") or "").split("; "))) | {source}
        record["source"] = "; ".join(sorted(sources))
        for flag in resolution.flags:
            if flag not in record["flags"]:
                record["flags"].append(flag)
        if resolution.created and resolution.flags:
            self.created_flags[resolution.school_id] = resolution.flags
        return record, resolution

    def next_number(self, school_id, year, kind):
        key = (school_id, year, kind)
        self.sequence[key] = self.sequence.get(key, 0) + 1
        return self.sequence[key]


def id_status(record, resolution):
    return "confirmed" if record.get("street") and record.get("school_type") and not resolution.flags else "provisional"


def plan_class(builder, row, cycle, source, meta):
    record, resolution = builder.school(row, row["name"], source, cycle, meta.get("retrieved_at"))
    detail = row.get("profession_or_language_raw")
    code = row.get("class_type_code")
    class_type = row["class_type"] if row["class_type"] in CLASS_TYPE_ENUM else None
    key = "plan-" + "-".join(filter(None, (slugify(code), slugify(detail))))
    number = builder.next_number(record["school_id"], cycle, key)
    complete = row.get("seats") is not None and row.get("groups_count") is not None and class_type is not None
    return {
        "class_id": "%s-%s-%s%s" % (record["school_id"], cycle.replace("/", "-"), key, "" if number == 1 else "-%d" % number),
        "school_id": record["school_id"], "school_year": cycle,
        "id_status": id_status(record, resolution),
        "class_label_raw": "%s - %s" % (code, detail) if detail else code,
        "class_code": None, "class_type": class_type, "class_type_code": code,
        "extended_subjects": None, "language_track_raw": row.get("language_track_raw"), "languages": None,
        "groups_count": row.get("groups_count"), "seats": row.get("seats"),
        "min_points": None, "max_points": None, "median_points": None, "points_kind": None,
        "points_note": None, "points_year": None, "points_scale": None,
        "profession": None, "profession_raw": row.get("profession_raw"),
        "bilingual_language": row.get("language_track_raw"),
        "source": source, "source_kind": SOURCE_KIND, "source_url": meta.get("source_url"),
        "retrieved_at": meta.get("retrieved_at"), "parse_status": "parsed" if complete else "partial",
    }


def points_class(builder, row, cycle, source, meta):
    record, resolution = builder.school(row, row["school"], source, cycle, meta.get("retrieved_at"))
    year = cycle.replace("/", "-")
    code = row["class_code"]
    number = builder.next_number(record["school_id"], cycle, "points:" + code)
    values = {name: clean_points(row.get(name + "_points")) for name in ("min", "max", "median")}
    note = points_note(row)
    # Bilingual, sports and preparatory classes add test points: values above 200 have no known scale.
    above_scale = any(v is not None and v > POINTS_SCALE for v in values.values())
    if above_scale:
        note = "; ".join(filter(None, (note, "powyżej %d pkt: skala nieznana" % POINTS_SCALE)))
    class_type = class_type_from_text(row.get("class_type"))
    languages = row.get("languages")
    # The contract allows at most three extended subjects; a longer list is a pool to choose from,
    # which stays readable in class_label_raw but is not a set of extended subjects.
    subjects = row.get("extended_subjects")
    subjects = subjects if isinstance(subjects, list) and len(subjects) <= 3 else None
    complete = (subjects is not None and class_type is not None
                and all(v is not None for v in values.values()) and not note)
    return {
        "class_id": "%s-%s-%s%s" % (record["school_id"], year, code, "" if number == 1 else "-%d" % number),
        "school_id": record["school_id"], "school_year": cycle, "id_status": id_status(record, resolution),
        "class_label_raw": row["class_label"], "class_code": code, "class_type": class_type,
        "extended_subjects": subjects, "language_track_raw": languages,
        "languages": languages.split(" - ") if languages else None,
        "groups_count": None, "seats": None, "profession": None, "profession_raw": row.get("profession"),
        "min_points": values["min"], "max_points": values["max"], "median_points": values["median"],
        "points_kind": "zakwalifikowani", "points_note": note, "points_year": int(cycle[:4]),
        "points_scale": None if above_scale else POINTS_SCALE,
        "source": source, "source_kind": SOURCE_KIND, "source_url": meta.get("source_url"),
        "retrieved_at": meta.get("retrieved_at"), "parse_status": "parsed" if complete else "partial",
    }


def short_key(name):
    """Name without patron and school complex, spaces ignored (``XLIVLiceum`` = ``XLIV Liceum``)."""
    short = re.split(r"\s(?:w\s+(?:zespole|centrum)|im\.)\s", name, maxsplit=1, flags=re.IGNORECASE)[0]
    return name_key(short).replace(" ", "")


def points_names(points_rows, plan_rows):
    """Map points-table school names onto plan names of the same district; returns {(district, name): plan name}.

    The points table often appends the school complex (``... w Zespole Szkół nr 35``) and moves the
    patron; the plan uses the short name. A name is mapped only when its short key equals exactly one
    plan school's in the district and no other points name maps there; anything else stays as written.
    """
    plan_names = {(r["district"], r["name"]) for r in plan_rows}
    by_key = {}
    for district, name in plan_names:
        by_key.setdefault((name_key(district), short_key(name)), set()).add(name)
    candidates = {}
    for district, name in {(r["district"], r["school"]) for r in points_rows}:
        if (district, name) in plan_names:
            continue
        found = by_key.get((name_key(district), short_key(name)), set())
        if len(found) == 1:
            candidates[(district, name)] = (district, next(iter(found)))
    targets = [target for target in candidates.values()]
    return {key: target[1] for key, target in candidates.items()
            if targets.count(target) == 1 and target not in {(r["district"], r["school"]) for r in points_rows}}


def build(plan, points, previous_schools=(), previous_classes=(), generated_at=None):
    """Return (schools_doc, classes_doc, report) from parser outputs (either may be None)."""
    if plan is None and points is None:
        raise ValueError("need the plan, the points table or both")
    builder = Builder(previous_schools, previous_classes, rebuilt=lambda source: source.startswith("warsaw-"))
    sources, classes, report = [], [], {"plan_unparsed": [], "points_unparsed": []}
    if plan is not None:
        cycle = plan["metadata"].get("admission_cycle")
        if not cycle:
            raise ValueError("admission plan has no single admission cycle")
        source = source_id("warsaw-plan", cycle)
        sources.append(source)
        classes += [plan_class(builder, r, cycle, source, plan["metadata"]) for r in plan["records"]]
        report["plan_unparsed"] = plan["unparsed"]
    if points is not None:
        cycles = points["metadata"].get("admission_cycles") or []
        if len(cycles) != 1:
            raise ValueError("points table needs exactly one admission cycle, found %d" % len(cycles))
        source = source_id("warsaw-min-points", cycles[0])
        sources.append(source)
        renamed = points_names(points["records"], plan["records"] if plan is not None else [])
        rows = [dict(r, school=renamed.get((r["district"], r["school"]), r["school"])) for r in points["records"]]
        classes += [points_class(builder, r, cycles[0], source, points["metadata"]) for r in rows]
        report["points_unparsed"] = points["unparsed"]
        report["points_names_matched"] = sorted([d, n, p] for (d, n), p in renamed.items())
    replaced = {(c["school_year"], c["source"]) for c in classes}
    kept = [c for c in builder.previous_classes if (c.get("school_year"), c.get("source")) not in replaced]
    envelope = {
        "schema_version": 1,
        "generated_at": generated_at or datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    all_sources = sources + [s for s in sorted({c["source"] for c in kept if c.get("source")}) if s not in sources]
    schools = sorted(builder.schools.values(), key=lambda s: s["school_id"])
    flagged = lambda flag: sorted(s["school_id"] for s in schools if flag in s["flags"])  # noqa: E731
    report.update(
        schools=len(schools), classes=len(classes) + len(kept),
        possible_rename=sorted(i for i, f in builder.created_flags.items() if "possible_rename" in f),
        ambiguous_key=flagged("ambiguous_key"),
    )
    return (dict(envelope, sources=all_sources, records=schools),
            dict(envelope, sources=all_sources, records=kept + classes), report)


def read_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def write_json(path, document):
    with open(path, "w", encoding="utf-8") as out:
        json.dump(document, out, ensure_ascii=False, separators=(",", ":"))


def main(argv):
    parser = argparse.ArgumentParser(description="Write schools.json and classes.json for Warsaw.")
    parser.add_argument("--plan", help="output of warsaw_plan.py")
    parser.add_argument("--points", help="output of warsaw_thresholds.py")
    parser.add_argument("--previous-dir", help="directory with the previous schools.json/classes.json (ids stay frozen)")
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    previous = args.previous_dir or ""
    schools, classes, report = build(
        read_json(args.plan) if args.plan else None, read_json(args.points) if args.points else None,
        previous_schools=(read_json(os.path.join(previous, "schools.json"), {}) or {}).get("records", []),
        previous_classes=(read_json(os.path.join(previous, "classes.json"), {}) or {}).get("records", []),
    )
    os.makedirs(args.out, exist_ok=True)
    write_json(os.path.join(args.out, "schools.json"), schools)
    write_json(os.path.join(args.out, "classes.json"), classes)
    with open(os.path.join(args.out, "report.json"), "w", encoding="utf-8") as out:
        json.dump(report, out, ensure_ascii=False, indent=1)
    print("schools %d, classes %d, ambiguous_key %d, possible_rename %d" % (
        report["schools"], report["classes"], len(report["ambiguous_key"]), len(report["possible_rename"])))


if __name__ == "__main__":
    main(sys.argv[1:])
