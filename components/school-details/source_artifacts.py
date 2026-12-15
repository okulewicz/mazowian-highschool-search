"""Shared writer of ``schools.json`` and ``classes.json`` for adapters outside Warsaw.

An adapter (the first is ``omikron_offer.py``) writes one *offer document*:

    {"metadata": {"source_id", "source_kind": "official_public", "source_url", "retrieved_at",
                  "admission_cycle": "2026/2027", "powiat", "source_title", "source_publisher",
                  "coordinates_source" (optional)},
     "records": [{"school": {...}, "class": {...}}, ...],
     "unparsed": [{"reason": ..., ...}, ...]}

This module turns it into the data contract of ``components/school-data-format``
and merges it into the documents already built (for example the Warsaw ones from
``warsaw_artifacts.py``), so several sources end up in one set. It reuses the Warsaw
writer code (identity through ``school_id.IdRegistry``, frozen ids, threshold cleanup).
Rules: ``source_kind`` must be ``official_public``; unknown values are ``null`` (a
threshold of ``0`` is a missing one); a source that gave no year is refused; rows the
adapter could not read stay in the report with a reason. For non-Warsaw schools the
id slot ``district`` takes the city, because the district exists only in Warsaw.
Pure functions plus a small CLI; no network and no real data in the repository.
"""
import argparse
import datetime
import json
import os
import re
import sys

from warsaw_artifacts import (CLASS_TYPE_ENUM, SOURCE_KIND, Builder, clean_points, read_json, write_json)
from school_id import slugify  # noqa: E402  (warsaw_artifacts puts school-discovery on the path)

CYCLE = re.compile(r"^\d{4}/\d{4}$")
SCHOOL_FILL = ("street", "number", "postcode", "city", "powiat", "gmina", "website_url", "public_status", "operator", "rspo_id")
CLASS_FIELDS = (
    "class_code", "class_type", "extended_subjects", "language_track_raw", "languages", "groups_count", "seats",
    "points_kind", "points_note", "points_year", "points_scale", "profession", "profession_raw", "profile_name",
    "scored_subjects", "bilingual_language", "bilingual_note", "non_point_requirements_raw",
)


def validate_metadata(metadata):
    if metadata.get("source_kind") != SOURCE_KIND:
        raise ValueError("only official public sources are allowed (source_kind %r)" % metadata.get("source_kind"))
    for key in ("source_id", "source_url", "retrieved_at", "admission_cycle"):
        if not metadata.get(key):
            raise ValueError("offer metadata needs %s" % key)
    if not CYCLE.match(metadata["admission_cycle"]):
        raise ValueError("admission_cycle must look like 2026/2027")


def apply_school(record, school, metadata):
    """Fill what the record does not know yet; ids and earlier values stay frozen."""
    for key in SCHOOL_FILL:
        if record.get(key) is None and school.get(key) is not None:
            record[key] = school[key]
    if record.get("powiat") is None:
        record["powiat"] = metadata.get("powiat")
    lat, lon = school.get("lat"), school.get("lon")
    if record.get("geocode_status") != "matched" and isinstance(lat, (int, float)) and isinstance(lon, (int, float)):
        record.update(lat=lat, lon=lon, geocode_status="matched", geocode_precision="source",
                      geocode_source=metadata.get("coordinates_source") or metadata["source_id"],
                      geocode_osm_id=None)


def class_record(builder, row, metadata):
    school, source_class = row["school"], row["class"]
    builder.city = school.get("city") or builder.city
    identity = {"district": builder.city, "street": school.get("street"), "school_type": school.get("school_type")}
    record, resolution = builder.school(identity, school["name"], metadata["source_id"],
                                        metadata["admission_cycle"], metadata["retrieved_at"])
    apply_school(record, school, metadata)
    confirmed = bool(record.get("street") and record.get("school_type") and not resolution.flags)
    return resolved_class_record(builder, record["school_id"], confirmed, source_class, metadata)


def resolved_class_record(builder, school_id, confirmed, source_class, metadata, prefix="oferta-"):
    source, cycle = metadata["source_id"], metadata["admission_cycle"]
    label = source_class["class_label_raw"]
    key = prefix + (slugify(source_class.get("key") or source_class.get("class_code") or label) or "klasa")
    number = builder.next_number(school_id, cycle, key)
    year = cycle.replace("/", "-")
    class_type = source_class.get("class_type")
    values = {name: clean_points(source_class.get(name)) for name in ("min_points", "max_points", "median_points")}
    subjects = source_class.get("extended_subjects")
    result = {
        "class_id": "%s-%s-%s%s" % (school_id, year, key, "" if number == 1 else "-%d" % number),
        "school_id": school_id, "school_year": cycle,
        "id_status": "confirmed" if confirmed else "provisional",
        "class_label_raw": label, "class_type": class_type if class_type in CLASS_TYPE_ENUM else None,
        **{name: source_class.get(name) for name in CLASS_FIELDS if name not in ("class_type", "extended_subjects")},
        "extended_subjects": subjects if isinstance(subjects, list) and len(subjects) <= 3 else None,
        **values,
        "source": source, "source_kind": SOURCE_KIND, "source_url": metadata["source_url"],
        "retrieved_at": metadata["retrieved_at"], "source_title": metadata.get("source_title"),
        "source_publisher": metadata.get("source_publisher"),
        "parse_status": source_class.get("parse_status") if source_class.get("parse_status") in ("parsed", "partial") else "partial",
    }
    # Extra keys only extend the record; they never overwrite a contract field.
    result.update({k: v for k, v in (source_class.get("extra") or {}).items() if k not in result})
    return result


def build(offer, previous_schools=(), previous_classes=(), generated_at=None):
    """Return (schools_doc, classes_doc, report); the previous documents' records are kept."""
    metadata = offer["metadata"]
    validate_metadata(metadata)
    builder = Builder(previous_schools, previous_classes, rebuilt=lambda source: source == metadata["source_id"])
    # A new name is a possible rename only for a source that was loaded before; another source's schools are just new.
    builder.registry.flag_unknown_names = any(
        metadata["source_id"] in (s.get("source") or "").split("; ") for s in previous_schools)
    classes = [class_record(builder, row, metadata) for row in offer["records"]]
    replaced = {(c["school_year"], c["source"]) for c in classes}
    kept = [c for c in builder.previous_classes if (c.get("school_year"), c.get("source")) not in replaced]
    source = metadata["source_id"]
    envelope = {
        "schema_version": 1,
        "generated_at": generated_at or datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    sources = sorted({c["source"] for c in kept if c.get("source")} | {source})
    schools = sorted(builder.schools.values(), key=lambda s: s["school_id"])
    flagged = lambda flag: sorted(s["school_id"] for s in schools if flag in s["flags"])  # noqa: E731
    report = {
        "source": source, "schools": len(schools), "classes": len(classes) + len(kept), "classes_from_source": len(classes),
        "unparsed": offer.get("unparsed", []), "ambiguous_key": flagged("ambiguous_key"),
        "possible_rename": sorted(i for i, f in builder.created_flags.items() if "possible_rename" in f),
    }
    return dict(envelope, sources=sources, records=schools), dict(envelope, sources=sources, records=kept + classes), report


def merge_offer(offer, schools_doc, classes_doc):
    """Add one offer to existing documents (either may be ``None`` for an empty start)."""
    return build(offer, (schools_doc or {}).get("records", []), (classes_doc or {}).get("records", []))


def main(argv):
    parser = argparse.ArgumentParser(description="Write schools.json and classes.json from an offer document.")
    parser.add_argument("--offer", required=True, action="append", help="offer document (repeat for several sources)")
    parser.add_argument("--previous-dir", help="directory with schools.json/classes.json to merge into")
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    previous = args.previous_dir or ""
    schools = read_json(os.path.join(previous, "schools.json"), None)
    classes = read_json(os.path.join(previous, "classes.json"), None)
    reports = []
    for path in args.offer:
        schools, classes, report = merge_offer(read_json(path), schools, classes)
        reports.append(report)
    os.makedirs(args.out, exist_ok=True)
    write_json(os.path.join(args.out, "schools.json"), schools)
    write_json(os.path.join(args.out, "classes.json"), classes)
    with open(os.path.join(args.out, "report.json"), "w", encoding="utf-8") as out:
        json.dump(reports, out, ensure_ascii=False, indent=1)
    print("schools %d, classes %d" % (len(schools["records"]), len(classes["records"])))


if __name__ == "__main__":
    main(sys.argv[1:])
