"""Build and publish school data locally (``schools.json``, ``classes.json``).

Public redistribution stays gated until each source's terms are confirmed.
The local publishing mode is an operational safeguard, not a source license.

``run_local`` reads the parser outputs ``plan.json`` and/or ``points.json`` from the input
directory, builds the two files (ids and coordinates stay frozen from the currently
published version), optionally adds coordinates through the geocoder, and ``publish``
validates against the JSON Schemas and swaps ``school-data/current`` atomically:

    <root>/school-data/versions/<id>/{schools.json,classes.json,manifest.json}
    <root>/school-data/current  -> versions/<id>      (the frontend serves this)
    <root>/school-data/previous -> versions/<old id>  (last known good)

A failure leaves ``current`` untouched and removes the staging directory.
"""
import argparse
import datetime
import glob
import hashlib
import json
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "school-discovery"))

import geocode_schools  # noqa: E402
import piaseczno_thresholds  # noqa: E402
import schema_check  # noqa: E402
import source_artifacts  # noqa: E402
import warsaw_artifacts  # noqa: E402

FILES = ("schools.json", "classes.json")
NOTICE = ("Reuse terms are unconfirmed. Verify every source and its attribution before public redistribution; "
          "this publisher supports local/LAN use only.")
PROCESSING = "Dane wyodrębniono i znormalizowano."
LEGACY_NOTICE = ("Local/LAN use only (owner decision of 14 Dec 2026). The reuse terms of the source files (Warsaw, "
                 "powiat piaseczynski) are not confirmed, so do not redistribute or deploy this data publicly.")
LEGACY_SOURCES = {
    "warsaw-plan-2026-2027", "warsaw-min-points-2026-2027", "omikron-powiat-piaseczynski-2026-2027",
    "piaseczno-thresholds-county-2024-2025", "piaseczno-thresholds-school-2025-2026",
}


def check_previous_manifest(data_root):
    path = os.path.join(data_root, "school-data", "current", "manifest.json")
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as source:
        manifest = json.load(source)
    if manifest.get("demo") is True:
        return
    details = manifest.get("source_details")
    if not isinstance(details, list) or not all(isinstance(item, dict) for item in details):
        raise ValueError("unsupported current manifest source details")
    legacy = manifest.get("notice") == LEGACY_NOTICE and bool(details) and all(
        item.get("id") in LEGACY_SOURCES and item.get("distribution") == "local-only"
        and item.get("terms_status") == "unconfirmed" for item in details)
    if manifest.get("distribution") is not None and not (
        legacy and manifest["distribution"] == "local-only"
    ):
        raise ValueError("unsupported current manifest distribution; refusing to discard it")
    for item in details:
        if item.get("terms_status") not in (None, "unconfirmed") or (
            item.get("distribution") is not None and not legacy
        ):
            raise ValueError("unsupported current source terms or distribution; refusing to discard them")


def reject_source_terms(value):
    """Refuse source restrictions this publisher cannot yet retain reliably."""
    if isinstance(value, dict):
        for key, item in value.items():
            if key in ("terms_status", "distribution") and item is not None:
                raise ValueError("unsupported source metadata %s; refusing to discard it" % key)
            reject_source_terms(item)
    elif isinstance(value, list):
        for item in value:
            reject_source_terms(item)


def read_documents(directory):
    documents = {}
    for name in FILES:
        with open(os.path.join(directory, name), encoding="utf-8") as f:
            documents[name] = json.load(f)
        reject_source_terms(documents[name])
        errors = schema_check.validate(documents[name], schema_check.load_schema(name.split(".")[0]))
        if errors:
            raise ValueError("%s does not match the schema: %s" % (name, "; ".join(errors[:5])))
    return documents


def content_hash(documents):
    """Hash of the data without the generation time, so an unchanged rebuild is not republished."""
    digest = hashlib.sha256()
    for name in FILES:
        body = {k: v for k, v in documents[name].items() if k != "generated_at"}
        digest.update(json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    return digest.hexdigest()


def file_sha256(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def link_target(base, name):
    try:
        return os.readlink(os.path.join(base, name))
    except OSError:
        return None


def replace_link(base, name, target):
    temporary = os.path.join(base, ".%s.link" % name)
    if os.path.lexists(temporary):
        os.remove(temporary)
    os.symlink(target, temporary)
    os.replace(temporary, os.path.join(base, name))


SYNTHETIC_SOURCE = "synthetic-fixture"
DEMO_NOTICE = "Dane demonstracyjne: syntetyczne, nieprawdziwe szkoły i progi. Służą tylko do obejrzenia interfejsu."
KNOWN_SOURCES = (
    ("warsaw-plan-", "Plan naboru do klas pierwszych szkół ponadpodstawowych", "planu naboru m.st. Warszawy"),
    ("warsaw-min-points-", "Minimalna liczba punktów (progi zakwalifikowanych)", "progów minimalnych m.st. Warszawy"),
    ("omikron-powiat-piaseczynski-", "Informator o ofercie (Asseco Omikron), powiat piaseczyński",
     "informatora o ofercie (Omikron, powiat piaseczyński)"),
)


def short_edition(edition):
    """``2026/2027`` -> ``2026/27`` (a label for people)."""
    return edition[:5] + edition[7:] if edition and len(edition) == 9 and edition[4] == "/" else (edition or "")


def describe_sources(classes_document, demo=False):
    """One entry per source id of the classes file, built only from the records' own metadata."""
    details = []
    for source in classes_document.get("sources", []):
        rows = [r for r in classes_document["records"] if r.get("source") == source]
        editions = sorted({r["school_year"] for r in rows if r.get("school_year")})
        edition = editions[-1] if editions else None
        known = next(((t, l) for prefix, t, l in KNOWN_SOURCES if source.startswith(prefix)), None)
        pick = lambda key: next((r[key] for r in rows if r.get(key)), None)  # noqa: E731
        title, label = known or (pick("source_title") or source, pick("source_title") or source)
        publisher = "m.st. Warszawa" if source.startswith("warsaw-") else pick("source_publisher")
        details.append({
            "id": source,
            "title": "Syntetyczne dane demonstracyjne" if demo else title,
            "publisher": "brak (dane syntetyczne)" if demo else publisher,
            "label": ("dane demonstracyjne (syntetyczne)" if demo else
                      ("%s %s" % (label, short_edition(edition))).strip()),
            "kind": "synthetic" if demo else pick("source_kind"),
            "source_url": None if demo else pick("source_url"),
            "retrieved_at": None if demo else max((r["retrieved_at"] for r in rows if r.get("retrieved_at")), default=None),
            "edition": edition,
            "points_kind": pick("points_kind"),
            "terms_status": "synthetic" if demo else "unconfirmed",
            "distribution": None,
            "processing": None if demo else PROCESSING,
        })
    return details


def publish(source_dir, data_root, local_use_only=False, now=None, demo=False):
    """Publish ``schools.json``/``classes.json`` from ``source_dir``; returns the version id.

    ``demo`` marks synthetic data: the manifest gets ``demo: true`` and the frontend shows a notice."""
    if not local_use_only:
        raise PermissionError("this publisher requires local use: source reuse terms are not confirmed")
    check_previous_manifest(data_root)
    documents = read_documents(source_dir)
    if demo and {r.get("source") for r in documents["classes.json"]["records"]} != {SYNTHETIC_SOURCE}:
        raise ValueError("--demo accepts only synthetic data (every class record needs source %r)" % SYNTHETIC_SOURCE)
    digest = content_hash(documents)
    details = describe_sources(documents["classes.json"], demo)
    # The source descriptions are part of what is published, so a changed label republishes too.
    digest = hashlib.sha256((digest + json.dumps(details, sort_keys=True, ensure_ascii=False)).encode("utf-8")).hexdigest()
    if demo:
        digest = hashlib.sha256((digest + "demo").encode("utf-8")).hexdigest()
    base = os.path.join(data_root, "school-data")
    versions = os.path.join(base, "versions")
    os.makedirs(versions, exist_ok=True)
    current = link_target(base, "current")
    if current and os.path.basename(current).endswith(digest[:8]):
        return os.path.basename(current)
    moment = now or datetime.datetime.now(datetime.timezone.utc)
    version = "%s-%s" % (moment.strftime("%Y%m%dT%H%M%SZ"), digest[:8])
    staging = tempfile.mkdtemp(prefix=".staging-", dir=base)
    try:
        for name in FILES:
            shutil.copyfile(os.path.join(source_dir, name), os.path.join(staging, name))
        manifest = {
            "version": version, "published_at": moment.strftime("%Y-%m-%dT%H:%M:%SZ"), "content_sha256": digest,
            "schema_version": 1, "distribution": None, "notice": NOTICE,
            "sources": documents["classes.json"].get("sources", []),
            "source_details": details,
            "files": {name: {"records": len(documents[name]["records"]), "sha256": file_sha256(os.path.join(staging, name))}
                      for name in FILES},
            "attribution": "Geocoding: OpenStreetMap contributors (ODbL).",
        }
        if demo:
            manifest["demo"] = True
            manifest["notice"] = DEMO_NOTICE
        with open(os.path.join(staging, "manifest.json"), "w", encoding="utf-8") as out:
            json.dump(manifest, out, ensure_ascii=False, indent=1)
        os.chmod(staging, 0o755)  # mkdtemp is 0700; the frontend container reads it as another user
        os.rename(staging, os.path.join(versions, version))
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    if current:
        replace_link(base, "previous", current)
    replace_link(base, "current", os.path.join("versions", version))
    keep = {os.path.basename(t) for t in (link_target(base, "current"), link_target(base, "previous")) if t}
    for name in os.listdir(versions):
        if name not in keep:
            shutil.rmtree(os.path.join(versions, name), ignore_errors=True)
    return version


def seed_documents(work, previous_dir):
    """Documents to merge offers into: this run's Warsaw build, else the currently published real ones, else none.

    Published synthetic demo data is never carried into a real snapshot."""
    for directory in (work, previous_dir):
        if directory == previous_dir and (warsaw_artifacts.read_json(os.path.join(directory, "manifest.json")) or {}).get("demo"):
            continue
        schools = warsaw_artifacts.read_json(os.path.join(directory, "schools.json"))
        classes = warsaw_artifacts.read_json(os.path.join(directory, "classes.json"))
        if schools is not None and classes is not None:
            reject_source_terms(schools)
            reject_source_terms(classes)
            return schools, classes
    return None, None


def add_offers(work, offer_paths, previous_dir):
    """Merge offer documents of other sources (``source_artifacts``) into ``work``."""
    schools, classes = seed_documents(work, previous_dir)
    for path in offer_paths:
        schools, classes, report = source_artifacts.merge_offer(warsaw_artifacts.read_json(path), schools, classes)
        print("offer %s: %d classes, %d unparsed, %d ambiguous ids" % (
            report["source"], report["classes_from_source"], len(report["unparsed"]), len(report["ambiguous_key"])))
    warsaw_artifacts.write_json(os.path.join(work, "schools.json"), schools)
    warsaw_artifacts.write_json(os.path.join(work, "classes.json"), classes)


def run_local(input_dir, data_root, fetch=None, local_use_only=True):
    """Build from parser output in ``input_dir``, geocode with ``fetch`` (optional), publish.

    ``plan.json``/``points.json`` are the Warsaw parser outputs; ``offers/*.json`` are other offers.
    ``thresholds/*.json`` enrich the resulting or current catalog with official historical records."""
    plan, points = (os.path.join(input_dir, n) for n in ("plan.json", "points.json"))
    offers = sorted(glob.glob(os.path.join(input_dir, "offers", "*.json")))
    thresholds = sorted(glob.glob(os.path.join(input_dir, "thresholds", "*.json")))
    warsaw = os.path.exists(plan) or os.path.exists(points)
    if not (warsaw or offers or thresholds):
        raise FileNotFoundError("no plan.json, points.json, offers/*.json or thresholds/*.json in %s" % input_dir)
    for path in ([p for p in (plan, points) if os.path.exists(p)] + offers + thresholds):
        with open(path, encoding="utf-8") as source:
            reject_source_terms(json.load(source))
    base = os.path.join(data_root, "school-data")
    previous = os.path.join(base, "current")
    check_previous_manifest(data_root)
    for name in FILES:
        path = os.path.join(previous, name)
        if os.path.exists(path):
            with open(path, encoding="utf-8") as source:
                reject_source_terms(json.load(source))
    os.makedirs(base, exist_ok=True)
    work = tempfile.mkdtemp(prefix=".build-", dir=base)
    try:
        if warsaw:
            warsaw_artifacts.main(
                (["--plan", plan] if os.path.exists(plan) else []) + (["--points", points] if os.path.exists(points) else [])
                + ["--previous-dir", previous, "--out", work])
        if offers:
            add_offers(work, offers, previous)
        if thresholds:
            schools, classes = seed_documents(work, previous)
            if schools is None or classes is None:
                raise ValueError("publish the official school offer before importing historical thresholds")
            for path in thresholds:
                archive = warsaw_artifacts.read_json(path)
                classes = piaseczno_thresholds.merge(archive, schools, classes)
                print("%s: %d historical threshold rows" % (archive["metadata"]["source_id"], len(archive["records"])))
            warsaw_artifacts.write_json(os.path.join(work, "schools.json"), schools)
            warsaw_artifacts.write_json(os.path.join(work, "classes.json"), classes)
        if fetch is not None:
            counts = geocode_schools.geocode_file(os.path.join(work, "schools.json"), fetch)
            print("geocoding: matched %(matched)d, ambiguous %(ambiguous)d, unknown %(unknown)d, skipped %(skipped)d" % counts)
        return publish(work, data_root, local_use_only=local_use_only)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def main(argv):
    parser = argparse.ArgumentParser(description="Build and publish Warsaw school data for local use.")
    parser.add_argument("--input", help="directory with Warsaw plan.json/points.json, offers/*.json and/or thresholds/*.json")
    parser.add_argument("--artifacts", help="directory with ready schools.json and classes.json (needs --demo)")
    parser.add_argument("--demo", action="store_true", help="mark the data as synthetic demo data (with --artifacts)")
    parser.add_argument("--data-root", required=True, help="data volume root (contains school-data/)")
    parser.add_argument("--photon", help="Photon base URL; without it no coordinates are looked up")
    parser.add_argument("--local-use-only", action="store_true",
                        help="required: local publishing only; verify source terms before any public use")
    args = parser.parse_args(argv)
    if not args.local_use_only:
        parser.error("--local-use-only is required (public publication stays gated until the terms are confirmed)")
    if bool(args.input) == bool(args.artifacts):
        parser.error("give exactly one of --input and --artifacts")
    if args.artifacts:
        if not args.demo:
            parser.error("--artifacts publishes ready files and is allowed only with --demo (synthetic data)")
        print("published demo version", publish(args.artifacts, args.data_root, local_use_only=True, demo=True))
        return
    fetch = geocode_schools.photon_fetch(args.photon) if args.photon else None
    try:
        print("published version", run_local(args.input, args.data_root, fetch=fetch))
    except OSError as error:
        sys.exit("failed, nothing was published (is the geocoder running? omit --photon to skip coordinates): %s" % error.__class__.__name__)


if __name__ == "__main__":
    main(sys.argv[1:])
