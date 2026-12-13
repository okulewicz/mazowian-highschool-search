"""Build and publish the Warsaw school data for LOCAL use (``schools.json``, ``classes.json``).

Owner decision (14 Dec 2026): Warsaw files may be used locally or on the LAN; publishing
redistributable artifacts stays gated until the reuse terms are confirmed. So the only
mode here is ``--local-use-only`` and the manifest says ``distribution: local-only``.
Do not deploy the data volume publicly while such a version is current.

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
import hashlib
import json
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "school-discovery"))

import geocode_schools  # noqa: E402
import schema_check  # noqa: E402
import warsaw_artifacts  # noqa: E402

FILES = ("schools.json", "classes.json")
NOTICE = ("Local/LAN use only (owner decision of 14 Dec 2026). The reuse terms of the Warsaw source files are "
          "not confirmed, so do not redistribute or deploy this data publicly.")


def read_documents(directory):
    documents = {}
    for name in FILES:
        with open(os.path.join(directory, name), encoding="utf-8") as f:
            documents[name] = json.load(f)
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


def publish(source_dir, data_root, local_use_only=False, now=None):
    """Publish ``schools.json``/``classes.json`` from ``source_dir``; returns the version id."""
    if not local_use_only:
        raise PermissionError("only local use is allowed: the reuse terms of the Warsaw files are not confirmed")
    documents = read_documents(source_dir)
    digest = content_hash(documents)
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
            "schema_version": 1, "distribution": "local-only", "notice": NOTICE,
            "sources": documents["classes.json"].get("sources", []),
            "files": {name: {"records": len(documents[name]["records"]), "sha256": file_sha256(os.path.join(staging, name))}
                      for name in FILES},
            "attribution": "Geocoding: OpenStreetMap contributors (ODbL).",
        }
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


def run_local(input_dir, data_root, fetch=None, local_use_only=True):
    """Build from parser output in ``input_dir``, geocode with ``fetch`` (optional), publish."""
    plan, points = (os.path.join(input_dir, n) for n in ("plan.json", "points.json"))
    if not (os.path.exists(plan) or os.path.exists(points)):
        raise FileNotFoundError("neither plan.json nor points.json found in %s" % input_dir)
    base = os.path.join(data_root, "school-data")
    os.makedirs(base, exist_ok=True)
    work = tempfile.mkdtemp(prefix=".build-", dir=base)
    try:
        warsaw_artifacts.main(
            (["--plan", plan] if os.path.exists(plan) else []) + (["--points", points] if os.path.exists(points) else [])
            + ["--previous-dir", os.path.join(base, "current"), "--out", work])
        if fetch is not None:
            counts = geocode_schools.geocode_file(os.path.join(work, "schools.json"), fetch)
            print("geocoding: matched %(matched)d, ambiguous %(ambiguous)d, unknown %(unknown)d, skipped %(skipped)d" % counts)
        return publish(work, data_root, local_use_only=local_use_only)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def main(argv):
    parser = argparse.ArgumentParser(description="Build and publish Warsaw school data for local use.")
    parser.add_argument("--input", required=True, help="directory with plan.json and/or points.json (parser output)")
    parser.add_argument("--data-root", required=True, help="data volume root (contains school-data/)")
    parser.add_argument("--photon", help="Photon base URL; without it no coordinates are looked up")
    parser.add_argument("--local-use-only", action="store_true",
                        help="required: the Warsaw files' terms are unconfirmed, the result is for local/LAN use only")
    args = parser.parse_args(argv)
    if not args.local_use_only:
        parser.error("--local-use-only is required (public publication stays gated until the terms are confirmed)")
    fetch = geocode_schools.photon_fetch(args.photon) if args.photon else None
    try:
        print("published version", run_local(args.input, args.data_root, fetch=fetch))
    except OSError as error:
        sys.exit("failed, nothing was published (is the geocoder running? omit --photon to skip coordinates): %s" % error.__class__.__name__)


if __name__ == "__main__":
    main(sys.argv[1:])
