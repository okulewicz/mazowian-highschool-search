#!/usr/bin/env python3
"""Prepare and restore a reviewed, versioned data bundle without raw inputs."""

import argparse
from datetime import date, datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tarfile
import tempfile
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "school-details"))
import schema_check  # noqa: E402


FILES = (
    "graph.obj", "graph-manifest.json", "build-config.json",
    "pipeline-build-config.json", "map.pmtiles", "tiles-manifest.json",
    "transport-manifest.json", "schools.json", "classes.json",
    "school-manifest.json", "geocoder-manifest.json", "coverage.geojson", "attestation.json",
)
DATA_FILES = tuple(name for name in FILES if name != "attestation.json")
MAX_METADATA = 16 * 1024 * 1024
MAX_FILE = 20 * 1024 * 1024 * 1024
HASH = re.compile(r"[0-9a-f]{64}")
ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}")
OTP_IMAGE = (
    "opentripplanner/opentripplanner:2.10.0@sha256:"
    "8d54e5c589186707ee365417f2202dc878c451fa3001b8edff07019531100933"
)


def fail(message):
    raise ValueError(message)


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def json_file(path):
    if path.stat().st_size > MAX_METADATA:
        fail(f"metadata too large: {path.name}")
    with path.open(encoding="utf-8") as stream:
        value = json.load(stream)
    if not isinstance(value, dict):
        fail(f"metadata must be an object: {path.name}")
    return value


def timestamp(value):
    if not isinstance(value, str):
        fail("missing timezone-aware review timestamp")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        fail("review timestamp has no timezone")
    return parsed.astimezone(timezone.utc)


def safe_url(value):
    if not isinstance(value, str):
        return False
    try:
        url = urlsplit(value)
        return bool(url.scheme == "https" and url.hostname and not url.username
                    and not url.password and url.port in (None, 443))
    except ValueError:
        return False


def known_text(value):
    return (isinstance(value, str) and bool(value.strip())
            and value.strip().lower() not in ("unknown", "unconfirmed", "n/a"))


def current(root, component, pointer, parent):
    base = root / component
    link = base / pointer
    if base.is_symlink() or not link.is_symlink():
        fail(f"{component}/{pointer} must be a versioned symlink")
    target = Path(os.readlink(link))
    if len(target.parts) != 2 or target.parts[0] != parent or not ID.fullmatch(target.parts[1]):
        fail(f"unsafe {component}/{pointer} target")
    versions = base / parent
    if versions.is_symlink():
        fail(f"unsafe {component} versions directory")
    directory = versions / target.parts[1]
    if directory.is_symlink() or not directory.is_dir():
        fail(f"invalid {component} version")
    return directory, target.parts[1]


def regular(path):
    if path.is_symlink() or not path.is_file():
        fail(f"missing or non-regular file: {path}")
    size = path.stat().st_size
    if size <= 0 or size > MAX_FILE:
        fail(f"invalid file size: {path}")
    return path


def validate_coverage(path):
    document = json_file(path)
    source = document.get("source")
    if (document.get("type") != "FeatureCollection" or document.get("schema_version") != 1
            or not isinstance(document.get("features"), list) or not isinstance(document.get("powiaty"), list)
            or not isinstance(source, dict) or not safe_url(source.get("service_url"))
            or not known_text(source.get("attribution"))):
        fail("coverage outline provenance or attribution is incomplete")
    timestamp(source.get("retrieved_at"))


def require_hash(value, name):
    if not isinstance(value, str) or not HASH.fullmatch(value):
        fail(f"invalid {name} SHA-256")
    return value


def reject_restrictions(value):
    if isinstance(value, dict):
        for key, item in value.items():
            if key == "distribution" and item not in (None, "redistributable"):
                fail("source data has restricted or unknown distribution")
            if key == "terms_status" and item not in (None, "confirmed"):
                fail("source data has unconfirmed terms")
            reject_restrictions(item)
    elif isinstance(value, list):
        for item in value:
            reject_restrictions(item)


def validate_documents(paths, *, source_root=None, review=None):
    graph = json_file(paths["graph-manifest.json"])
    transport = json_file(paths["transport-manifest.json"])
    tiles = json_file(paths["tiles-manifest.json"])
    school = json_file(paths["school-manifest.json"])
    geocoder = json_file(paths["geocoder-manifest.json"])
    if any(item.get("schema_version") != 1 for item in (graph, transport, tiles, school, geocoder)):
        fail("unsupported manifest or review schema")
    if graph.get("transport_snapshot_id") != transport.get("snapshot_id"):
        fail("graph and transport snapshot differ")
    if transport.get("distribution") not in (None, "redistributable") or transport.get("terms_status") not in (None, "confirmed"):
        fail("transport manifest has restricted or unconfirmed terms")
    if graph.get("otp_version") != "2.10.0" or graph.get("otp_image") != OTP_IMAGE:
        fail("graph was not built by a pinned OTP 2.10.0 image")
    for name, key in (("graph.obj", "graph_sha256"), ("build-config.json", "otp_build_configuration_sha256"),
                      ("pipeline-build-config.json", "build_configuration_sha256")):
        if sha256(paths[name]) != require_hash(graph.get(key), key):
            fail(f"graph artifact checksum mismatch: {name}")
    if sha256(paths["map.pmtiles"]) != require_hash(tiles.get("tiles_sha256"), "tiles"):
        fail("tile checksum mismatch")
    if not known_text(tiles.get("attribution")) or not safe_url(tiles.get("source_url")):
        fail("tile provenance is incomplete")
    timestamp(tiles.get("retrieved_at"))
    if tiles.get("tiles_bytes") != paths["map.pmtiles"].stat().st_size:
        fail("tile size mismatch")
    with paths["map.pmtiles"].open("rb") as tile_file:
        if tile_file.read(8) != b"PMTiles\x03":
            fail("unsupported tile format")
    if not HASH.fullmatch(str(tiles.get("version", ""))):
        fail("invalid tile version")
    sources = transport.get("sources")
    inputs = graph.get("inputs")
    if not isinstance(sources, list) or not sources or not isinstance(inputs, list):
        fail("missing transport sources")
    indexed = {}
    for source in sources:
        if not isinstance(source, dict) or not isinstance(source.get("id"), str) or not ID.fullmatch(source["id"]):
            fail("invalid transport source")
        key = source["id"]
        if key in indexed or source.get("kind") not in ("osm", "static-gtfs"):
            fail("duplicate or unsupported transport source")
        if source.get("distribution") not in (None, "redistributable") or source.get("terms_status") not in (None, "confirmed"):
            fail(f"transport source has restricted or unconfirmed terms: {key}")
        require_hash(source.get("sha256"), key)
        if (not safe_url(source.get("source_url")) or not known_text(source.get("license"))
                or not known_text(source.get("attribution"))):
            fail(f"incomplete provenance: {key}")
        timestamp(source.get("retrieved_at"))
        if key == "polish-trains":
            fail("Polish Trains is excluded from this release")
        if source["kind"] == "static-gtfs":
            try:
                date.fromisoformat(source["service_valid_to"])
            except (KeyError, TypeError, ValueError):
                fail(f"feed validity is missing or invalid: {key}")
        indexed[key] = source
        if source_root is not None:
            filename = "mazowieckie.osm.pbf" if source["kind"] == "osm" else f"{key}.gtfs.zip"
            source_path = regular(source_root / filename)
            if sha256(source_path) != source["sha256"] or source_path.stat().st_size != source.get("size_bytes"):
                fail(f"transport input checksum or size mismatch: {key}")
    if len(inputs) != len(indexed) or any(
        not isinstance(item, dict) or item.get("id") not in indexed
        or item.get("sha256") != indexed[item["id"]]["sha256"] for item in inputs
    ) or len({item["id"] for item in inputs}) != len(indexed):
        fail("graph inputs do not match transport manifest")
    osm = [source for source in sources if source["kind"] == "osm"]
    if len(osm) != 1 or tiles.get("input_sha256") != osm[0]["sha256"]:
        fail("tiles and graph use different OSM inputs")
    if not isinstance(geocoder.get("source"), dict) or geocoder["source"].get("sha256") != osm[0]["sha256"]:
        fail("geocoder and graph use different OSM inputs")
    geocoder_source = geocoder["source"]
    if (not safe_url(geocoder_source.get("source_url"))
            or geocoder_source.get("license") != "ODbL-1.0"
            or geocoder.get("license") != "ODbL-1.0"
            or not known_text(geocoder.get("attribution"))):
        fail("geocoder provenance or ODbL attribution is incomplete")
    timestamp(geocoder_source.get("retrieved_at"))
    require_hash(geocoder.get("index_sha256"), "geocoder index")
    if school.get("distribution") not in (None, "redistributable"):
        fail("school catalog is restricted to local use")
    details = school.get("source_details")
    school_ids = school.get("sources")
    if not isinstance(details, list) or not isinstance(school_ids, list) or not school_ids:
        fail("school catalog lacks source provenance")
    if len(set(school_ids)) != len(school_ids) or any(not isinstance(i, str) or not ID.fullmatch(i) for i in school_ids):
        fail("invalid school source IDs")
    school_sources = {}
    for source in details:
        if not isinstance(source, dict) or source.get("id") not in school_ids or source["id"] in school_sources:
            fail("invalid school source details")
        if source.get("terms_status") != "confirmed" or source.get("distribution") not in (None, "redistributable"):
            fail(f"school source terms not confirmed: {source['id']}")
        if not safe_url(source.get("source_url")):
            fail("school source URL missing")
        if any(not known_text(source.get(key)) for key in ("license", "attribution")):
            fail(f"school source license or attribution missing: {source['id']}")
        timestamp(source.get("retrieved_at"))
        school_sources[source["id"]] = source
    if set(school_sources) != set(school_ids):
        fail("school source details are incomplete")
    reject_restrictions(school)
    documents = {}
    for name in ("schools.json", "classes.json"):
        if sha256(paths[name]) != require_hash(school.get("files", {}).get(name, {}).get("sha256"), name):
            fail(f"school checksum mismatch: {name}")
        document = json_file(paths[name])
        reject_restrictions(document)
        if document.get("schema_version") != 1 or not isinstance(document.get("records"), list):
            fail(f"invalid school artifact: {name}")
        errors = schema_check.validate(document, schema_check.load_schema(name.split(".")[0]))
        if errors:
            fail(f"school schema validation failed: {name}: {errors[0]}")
        declared_sources = document.get("sources")
        if not isinstance(declared_sources, list) or not set(declared_sources).issubset(school_sources):
            fail(f"unreviewed school source: {name}")
        for record in document["records"]:
            # Records backed by several sources join their IDs with "; ".
            parts = ([part.strip() for part in record["source"].split(";")]
                     if isinstance(record, dict) and isinstance(record.get("source"), str) else [])
            if not parts or any(part not in school_sources or part not in declared_sources for part in parts):
                fail(f"unreviewed school record: {name}")
        documents[name] = document
    school_keys = {record["school_id"] for record in documents["schools.json"]["records"]}
    if any(record["school_id"] not in school_keys for record in documents["classes.json"]["records"]):
        fail("class references a missing school")
    if review is None:
        validate_attestation(json_file(paths["attestation.json"]), paths, graph, indexed)
        return graph, transport, tiles, school
    if review.get("schema_version") != 1:
        fail("unsupported review schema")
    if review.get("transport_manifest_sha256") != sha256(paths["transport-manifest.json"]) or \
       review.get("school_manifest_sha256") != sha256(paths["school-manifest.json"]):
        fail("review does not match the exact source manifests")
    if review.get("graph_sha256") != graph["graph_sha256"] or review.get("graph_smoke_verified") is not True:
        fail("review must attest a smoke test of this exact graph")
    if review.get("catalog_excludes_private_data") is not True:
        fail("catalog must be reviewed for private project data")
    reviews = review.get("sources")
    if not isinstance(reviews, list):
        fail("source reviews are missing")
    now = datetime.now(timezone.utc)
    expected = {("transport", key) for key in indexed} | {("school", key) for key in school_sources}
    reviewed = set()
    for entry in reviews:
        if not isinstance(entry, dict):
            fail("invalid source review")
        key = (entry.get("domain"), entry.get("id"))
        if key not in expected or key in reviewed:
            fail("unexpected or duplicate source review")
        if entry.get("redistribution") != "confirmed" or entry.get("conditions_met") is not True:
            fail(f"redistribution not confirmed: {key[1]}")
        if not safe_url(entry.get("evidence_url")) or not isinstance(entry.get("reviewer"), str) or not entry["reviewer"].strip():
            fail(f"review evidence missing: {key[1]}")
        if timestamp(entry.get("reviewed_at")) > now or timestamp(entry.get("expires_at")) <= now:
            fail(f"review is not currently valid: {key[1]}")
        if key[0] == "transport" and indexed[key[1]]["kind"] == "static-gtfs":
            expiry = date.fromisoformat(indexed[key[1]]["service_valid_to"])
            if key[1] == "warsaw" and expiry < now.date():
                fail("expired WTP feed cannot meet the currentness condition")
            if expiry < now.date() and entry.get("expired_service_accepted") is not True:
                fail(f"expired feed not explicitly accepted: {key[1]}")
            if key[1] == "warsaw" and (
                entry.get("currentness_verified") is not True or entry.get("processing_disclosed") is not True
                or not isinstance(entry.get("processing_notice"), str) or not entry["processing_notice"].strip()
                or entry["processing_notice"] not in indexed["warsaw"]["attribution"]
                or not entry.get("information_created_at")
            ):
                fail("WTP currentness, processing and creation time must be reviewed")
            if key[1] == "warsaw":
                timestamp(entry["information_created_at"])
                if entry["information_created_at"] not in indexed["warsaw"]["attribution"]:
                    fail("WTP creation time must appear in the visible attribution")
        reviewed.add(key)
    if reviewed != expected:
        fail("not every source has a redistribution review")
    return graph, transport, tiles, school


ATTESTATION_FIELDS = {
    "schema_version", "transport_manifest_sha256", "school_manifest_sha256",
    "graph_sha256", "validated_at", "expires_at", "expired_gtfs_accepted",
}


def validate_attestation(attestation, paths, graph, indexed):
    if (set(attestation) != ATTESTATION_FIELDS or type(attestation.get("schema_version")) is not int
            or attestation["schema_version"] != 1):
        fail("invalid release attestation schema")
    if (attestation.get("transport_manifest_sha256") != sha256(paths["transport-manifest.json"])
            or attestation.get("school_manifest_sha256") != sha256(paths["school-manifest.json"])
            or attestation.get("graph_sha256") != graph["graph_sha256"]):
        fail("attestation does not match the release data")
    now = datetime.now(timezone.utc)
    if timestamp(attestation.get("validated_at")) > now or timestamp(attestation.get("expires_at")) <= now:
        fail("release attestation is not currently valid")
    accepted = attestation.get("expired_gtfs_accepted")
    if not isinstance(accepted, list) or any(not isinstance(item, str) for item in accepted):
        fail("invalid expired GTFS approvals")
    eligible = {key for key, source in indexed.items() if source["kind"] == "static-gtfs" and key != "warsaw"}
    if len(accepted) != len(set(accepted)) or not set(accepted).issubset(eligible):
        fail("invalid expired GTFS approvals")
    for key, source in indexed.items():
        if source["kind"] == "static-gtfs" and date.fromisoformat(source["service_valid_to"]) < now.date():
            if key == "warsaw":
                fail("expired WTP feed cannot meet the currentness condition")
            if key not in accepted:
                fail(f"expired feed not explicitly accepted: {key}")


def make_attestation(review, transport):
    eligible = {source["id"] for source in transport["sources"]
                if source["kind"] == "static-gtfs" and source["id"] != "warsaw"}
    return {
        "schema_version": 1,
        "transport_manifest_sha256": review["transport_manifest_sha256"],
        "school_manifest_sha256": review["school_manifest_sha256"],
        "graph_sha256": review["graph_sha256"],
        "validated_at": datetime.now(timezone.utc).isoformat(),
        "expires_at": min(timestamp(entry["expires_at"]) for entry in review["sources"]).isoformat(),
        "expired_gtfs_accepted": sorted(entry["id"] for entry in review["sources"]
                                        if entry["domain"] == "transport" and entry["id"] in eligible
                                        and entry.get("expired_service_accepted") is True),
    }


def pack(root, policy, output):
    root = root.resolve(strict=True)
    if not root.is_dir():
        fail("data root must be a directory")
    graph_dir, _ = current(root, "routing", "active", "graphs")
    transport_dir, transport_id = current(root, "transport", "current", "snapshots")
    tile_dir, tile_id = current(root, "tiles", "current", "versions")
    school_dir, school_id = current(root, "school-data", "current", "versions")
    geocoder_dir, geocoder_id = current(root, "geocoder", "current", "versions")
    boundaries_dir, _ = current(root, "boundaries", "current", "versions")
    files = {
        "graph.obj": graph_dir / "graph.obj", "graph-manifest.json": graph_dir / "graph-manifest.json",
        "build-config.json": graph_dir / "build-config.json",
        "pipeline-build-config.json": graph_dir / "pipeline-build-config.json",
        "map.pmtiles": tile_dir / "map.pmtiles", "tiles-manifest.json": tile_dir / "manifest.json",
        "transport-manifest.json": transport_dir / "manifest.json",
        "schools.json": school_dir / "schools.json", "classes.json": school_dir / "classes.json",
        "school-manifest.json": school_dir / "manifest.json",
        "geocoder-manifest.json": geocoder_dir / "manifest.json",
        "coverage.geojson": boundaries_dir / "coverage.geojson",
    }
    files = {name: regular(path) for name, path in files.items()}
    initial_info = {name: {"sha256": sha256(path), "size": path.stat().st_size} for name, path in files.items()}
    review = json_file(regular(policy))
    graph, transport, tiles, school = validate_documents(files, source_root=transport_dir, review=review)
    validate_coverage(files["coverage.geojson"])
    attestation = make_attestation(review, transport)
    validate_attestation(attestation, files, graph, {source["id"]: source for source in transport["sources"]})
    attestation_bytes = json.dumps(attestation, sort_keys=True, separators=(",", ":")).encode("utf-8")
    if (transport.get("snapshot_id") != transport_id or tiles.get("version") != tile_id
            or school.get("version") != school_id or json_file(files["geocoder-manifest.json"]).get("version") != geocoder_id):
        fail("artifact version does not match its current pointer")
    if output.exists() or output.is_symlink():
        fail("refusing to overwrite an existing bundle")
    if output.resolve().is_relative_to(root):
        fail("bundle must be outside the input data root")
    info = {"schema_version": 1, "files": {
        **initial_info,
        "attestation.json": {"sha256": hashlib.sha256(attestation_bytes).hexdigest(),
                             "size": len(attestation_bytes)},
    }}
    fd, temporary = tempfile.mkstemp(prefix=".bundle-", dir=output.parent)
    os.close(fd)
    try:
        with tarfile.open(temporary, "w") as archive:
            for name in DATA_FILES:
                entry = tarfile.TarInfo(name)
                entry.size = initial_info[name]["size"]
                entry.mode = 0o644
                with files[name].open("rb") as source:
                    archive.addfile(entry, source)
            entry = tarfile.TarInfo("attestation.json")
            entry.size = len(attestation_bytes)
            archive.addfile(entry, io.BytesIO(attestation_bytes))
            content = json.dumps(info, sort_keys=True).encode("utf-8")
            metadata = tarfile.TarInfo("bundle.json")
            metadata.size = len(content)
            archive.addfile(metadata, io.BytesIO(content))
        # A concurrent producer must not yield a bundle with inconsistent files.
        with tarfile.open(temporary, "r:") as archive:
            verify_archive(archive, info)
        os.link(temporary, output)
    finally:
        os.unlink(temporary)
    return sha256(output)


def verify_archive(archive, info):
    members = archive.getmembers()
    names = [entry.name for entry in members]
    if len(names) != len(FILES) + 1 or set(names) != set(FILES) | {"bundle.json"}:
        fail("bundle has unexpected or duplicate entries")
    if info.get("schema_version") != 1 or set(info.get("files", {})) != set(FILES):
        fail("invalid bundle manifest")
    for member in members:
        if not member.isfile() or member.size <= 0 or member.size > MAX_FILE or getattr(member, "sparse", None):
            fail(f"invalid bundle entry: {member.name}")
        if member.name == "bundle.json":
            continue
        expected = info["files"][member.name]
        if not isinstance(expected, dict) or expected.get("size") != member.size:
            fail(f"bundle entry size mismatch: {member.name}")
        digest = hashlib.sha256()
        stream = archive.extractfile(member)
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
        if digest.hexdigest() != require_hash(expected.get("sha256"), member.name):
            fail(f"bundle entry checksum mismatch: {member.name}")


def verify_installed(destination, staging):
    if not destination.is_symlink():
        fail("destination already exists; refusing to overwrite")
    target = os.readlink(destination)
    if not re.fullmatch(r"\.restore-[a-zA-Z0-9_-]+", target):
        fail("existing destination has an unsafe target")
    installed = destination.parent / target
    if installed.is_symlink() or not installed.is_dir():
        fail("existing destination has an invalid target")

    def compare(expected, actual):
        expected_entries = {item.name: item for item in os.scandir(expected)}
        actual_entries = {item.name: item for item in os.scandir(actual)}
        if expected_entries.keys() != actual_entries.keys():
            fail("existing release contents differ from the bundle")
        for name, entry in expected_entries.items():
            other = actual_entries[name]
            expected_path, actual_path = Path(entry.path), Path(other.path)
            if entry.is_symlink():
                if not other.is_symlink() or os.readlink(expected_path) != os.readlink(actual_path):
                    fail("existing release pointer differs from the bundle")
            elif entry.is_dir(follow_symlinks=False):
                if not other.is_dir(follow_symlinks=False):
                    fail("existing release directory differs from the bundle")
                compare(expected_path, actual_path)
            elif entry.is_file(follow_symlinks=False):
                if (not other.is_file(follow_symlinks=False)
                        or entry.stat(follow_symlinks=False).st_size != other.stat(follow_symlinks=False).st_size
                        or sha256(expected_path) != sha256(actual_path)):
                    fail("existing release file differs from the bundle")
            else:
                fail("unexpected staging entry")

    compare(staging, installed)


def restore(bundle, destination, expected_sha256):
    require_hash(expected_sha256, "expected bundle")
    regular(bundle)
    if destination.exists() and not destination.is_symlink():
        fail("destination already exists; refusing to overwrite")
    destination.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".restore-", dir=destination.parent))
    published = False
    try:
        private_copy = staging / ".bundle.tar"
        shutil.copyfile(bundle, private_copy)
        if sha256(private_copy) != expected_sha256:
            fail("bundle does not match the externally supplied digest")
        with tarfile.open(private_copy, "r:") as archive:
            members = archive.getmembers()
            manifests = [member for member in members if member.name == "bundle.json"]
            if len(manifests) != 1 or not manifests[0].isfile() or manifests[0].size > MAX_METADATA:
                fail("missing or invalid bundle manifest")
            info = json.load(archive.extractfile(manifests[0]))
            verify_archive(archive, info)
            for name in FILES:
                with archive.extractfile(name) as source, (staging / name).open("xb") as target:
                    shutil.copyfileobj(source, target, 1024 * 1024)
                (staging / name).chmod(0o644)
        private_copy.unlink()
        paths = {name: staging / name for name in FILES}
        graph, transport, tiles, school = validate_documents(paths)
        validate_coverage(paths["coverage.geojson"])
        graph_id = graph["graph_sha256"]
        snapshot_id = transport.get("snapshot_id")
        boundaries_id = sha256(paths["coverage.geojson"])[:32]
        tile_id, school_id = tiles.get("version"), school.get("version")
        if not all(isinstance(value, str) and ID.fullmatch(value) for value in (snapshot_id, tile_id, school_id)):
            fail("invalid restored version ID")
        layout = {
            "routing/graphs/" + graph_id: ("graph.obj", "graph-manifest.json", "build-config.json", "pipeline-build-config.json"),
            "transport/snapshots/" + snapshot_id: ("transport-manifest.json",),
            "tiles/versions/" + tile_id: ("map.pmtiles", "tiles-manifest.json"),
            "school-data/versions/" + school_id: ("schools.json", "classes.json", "school-manifest.json"),
            "boundaries/versions/" + boundaries_id: ("coverage.geojson",),
            "release-metadata": ("attestation.json", "geocoder-manifest.json"),
        }
        for directory, names in layout.items():
            target = staging / directory
            target.mkdir(parents=True)
            for name in names:
                output_name = "manifest.json" if name in ("transport-manifest.json", "tiles-manifest.json", "school-manifest.json") else name
                (staging / name).rename(target / output_name)
        for component, pointer, target in (
            ("routing", "active", "graphs/" + graph_id),
            ("transport", "current", "snapshots/" + snapshot_id),
            ("tiles", "current", "versions/" + tile_id),
            ("school-data", "current", "versions/" + school_id),
            ("boundaries", "current", "versions/" + boundaries_id),
        ):
            (staging / component / pointer).symlink_to(target)
        for directory in (staging, *[path for path in staging.rglob("*") if path.is_dir() and not path.is_symlink()]):
            os.chmod(directory, 0o755)
        try:
            destination.symlink_to(staging.name, target_is_directory=True)
            published = True
        except FileExistsError:
            verify_installed(destination, staging)
    finally:
        if not published and staging.exists():
            shutil.rmtree(staging)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    package = commands.add_parser("pack")
    package.add_argument("--data-root", type=Path, required=True)
    package.add_argument("--policy", type=Path, required=True)
    package.add_argument("--output", type=Path, required=True)
    unpack = commands.add_parser("restore")
    unpack.add_argument("--bundle", type=Path, required=True)
    unpack.add_argument("--data-root", type=Path, required=True)
    unpack.add_argument("--expected-sha256", required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "pack":
            print(pack(args.data_root, args.policy, args.output))
        else:
            restore(args.bundle, args.data_root, args.expected_sha256)
    except (OSError, ValueError, KeyError, TypeError, RecursionError, json.JSONDecodeError, tarfile.TarError) as error:
        print(f"release bundle failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
