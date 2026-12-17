#!/usr/bin/env python3
"""Download and atomically publish validated static GTFS and OSM inputs."""

import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

from candidate_refresh import RefreshError, _validate_gtfs as validate_feed_tables

MAX_GTFS_BYTES = 500 * 1024 * 1024
MAX_GTFS_UNCOMPRESSED_BYTES = 2 * 1024 * 1024 * 1024
MAX_OSM_BYTES = 2 * 1024 * 1024 * 1024
TIMEOUT_SECONDS = 30
DOWNLOAD_ATTEMPTS = 3
ALLOWED_HOSTS = {
    "mkuran.pl", "download.geofabrik.de",
    "mzdik.pl", "www.mzdik.pl", "ftp.mpk.siedlce.pl", "api.odt.org.pl",
}
REQUIRED_GTFS_FILES = {"agency.txt", "stops.txt", "routes.txt", "trips.txt", "stop_times.txt"}


def _validate_url(url):
    parsed = urllib.parse.urlparse(url)
    if (parsed.scheme != "https" or parsed.hostname not in ALLOWED_HOSTS
            or parsed.username or parsed.password or parsed.port not in (None, 443)):
        raise ValueError(f"Refusing unapproved source URL: {url}")


class SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):
        _validate_url(new_url)
        return super().redirect_request(request, response, code, message, headers, new_url)


def _download(url, destination, maximum):
    _validate_url(url)
    opener = urllib.request.build_opener(SafeRedirectHandler)
    request = urllib.request.Request(url, headers={"User-Agent": "mazowian-highschool-search/transport-data"})
    digest = hashlib.sha256()
    size = 0
    with opener.open(request, timeout=TIMEOUT_SECONDS) as response, destination.open("wb") as output:
        final_url = response.geturl()
        last_modified = response.headers.get("Last-Modified")
        _validate_url(final_url)
        while chunk := response.read(1024 * 1024):
            size += len(chunk)
            if size > maximum:
                raise ValueError(f"Download exceeds {maximum} bytes")
            output.write(chunk)
            digest.update(chunk)
    result = {
        "source_url": url,
        "final_url": final_url,
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "size_bytes": size,
        "sha256": digest.hexdigest(),
    }
    if last_modified:
        result["source_last_modified"] = last_modified
    return result


def _download_with_retry(url, destination, maximum):
    for attempt in range(DOWNLOAD_ATTEMPTS):
        try:
            return _download(url, destination, maximum)
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if attempt + 1 == DOWNLOAD_ATTEMPTS:
                raise
            time.sleep(2**attempt)


def _validate_gtfs(path, source=None):
    with zipfile.ZipFile(path) as archive:
        names = set()
        uncompressed_size = 0
        for info in archive.infolist():
            member = PurePosixPath(info.filename)
            if member.is_absolute() or ".." in member.parts or "\\" in info.filename:
                raise ValueError(f"Unsafe GTFS archive member: {info.filename}")
            if info.is_dir():
                continue
            if info.file_size < 0:
                raise ValueError(f"Invalid GTFS archive member size: {info.filename}")
            uncompressed_size += info.file_size
            if uncompressed_size > MAX_GTFS_UNCOMPRESSED_BYTES:
                raise ValueError("GTFS archive expands beyond the validation size limit")
            if len(member.parts) != 1:
                continue
            if member.name in names:
                raise ValueError(f"Duplicate GTFS file: {member.name}")
            names.add(member.name)
        missing = REQUIRED_GTFS_FILES - names
        if missing:
            raise ValueError(f"GTFS archive is missing required files: {', '.join(sorted(missing))}")
        if not ({"calendar.txt", "calendar_dates.txt"} & names):
            raise ValueError("GTFS archive has no calendar.txt or calendar_dates.txt")
        for info in archive.infolist():
            if not info.is_dir():
                with archive.open(info) as member:
                    while member.read(1024 * 1024):
                        pass
        attributions = None
        if "attributions.txt" in names:
            info = archive.getinfo("attributions.txt")
            if info.file_size > 2 * 1024 * 1024:
                raise ValueError("GTFS attributions.txt is too large")
            attributions = archive.read(info).decode("utf-8-sig")
    try:
        _, _, validated_attributions = validate_feed_tables(path, source or {"id": path.name})
    except RefreshError as error:
        raise ValueError(str(error)) from error
    return {"validation": "valid-gtfs-zip", "feed_attributions": validated_attributions or attributions}


def _validate_sources_config(config):
    if config.get("schema_version") != 1 or not config.get("gtfs"):
        raise ValueError("Source config must contain schema_version 1 and at least one GTFS feed")
    for source in [config["osm"], *config["gtfs"]]:
        _validate_url(source["url"])
        if not all(source.get(key) for key in ("id", "license", "attribution")):
            raise ValueError("Each source requires id, license, and attribution")
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", source["id"]):
            raise ValueError(f"Invalid source ID: {source['id']}")


def _record_validity(path):
    dates = []
    with zipfile.ZipFile(path) as archive:
        for filename, date_columns in (("calendar.txt", ("start_date", "end_date")), ("calendar_dates.txt", ("date",))):
            if filename not in archive.namelist():
                continue
            with archive.open(filename) as raw:
                import io
                import csv

                reader = csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8-sig"))
                for row in reader:
                    for column in date_columns:
                        value = row.get(column, "")
                        if value:
                            try:
                                dates.append(datetime.strptime(value, "%Y%m%d").date().isoformat())
                            except ValueError as error:
                                raise ValueError(f"Invalid GTFS service date in {filename}: {value}") from error
    if dates:
        return {"service_valid_from": min(dates), "service_valid_to": max(dates)}
    return {"service_valid_from": None, "service_valid_to": None}


def _convex_hull(points):
    points = sorted(set(points))
    if len(points) < 3:
        return None

    def half(sequence):
        chain = []
        for point in sequence:
            while len(chain) >= 2 and (
                (chain[-1][0] - chain[-2][0]) * (point[1] - chain[-2][1])
                - (chain[-1][1] - chain[-2][1]) * (point[0] - chain[-2][0])
            ) <= 0:
                chain.pop()
            chain.append(point)
        return chain[:-1]

    hull = half(points) + half(reversed(points))
    return hull if len(hull) >= 3 else None


def _record_coverage(path):
    """Convex hull of the feed's stops as a closed [lon, lat] ring, or None when it cannot be built."""
    import csv
    import io

    points = []
    with zipfile.ZipFile(path) as archive:
        with archive.open("stops.txt") as raw:
            for row in csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8-sig")):
                try:
                    lat, lon = float(row["stop_lat"]), float(row["stop_lon"])
                except (KeyError, TypeError, ValueError):
                    continue
                if -90 <= lat <= 90 and -180 <= lon <= 180 and (lat or lon):
                    points.append((round(lon, 5), round(lat, 5)))
    hull = _convex_hull(points)
    return {"coverage_hull": [list(point) for point in [*hull, hull[0]]] if hull else None}


def _validate_pbf(path):
    with path.open("rb") as source:
        header = source.read(64)
    if len(header) < 15 or b"OSMHeader" not in header:
        raise ValueError("OSM input is not a readable PBF header")
    return {"validation": "valid-osm-pbf-header"}


def publish_snapshot(snapshot_root, snapshot_id):
    snapshot_root = Path(snapshot_root)
    if not re.fullmatch(r"[a-f0-9]{32}", snapshot_id):
        raise ValueError("Invalid snapshot ID")
    if not (snapshot_root / "snapshots" / snapshot_id / "manifest.json").is_file():
        raise ValueError("Snapshot manifest is missing")
    current_tmp = snapshot_root / f".current-{uuid.uuid4().hex}"
    try:
        current_tmp.symlink_to(Path("snapshots") / snapshot_id)
        current_tmp.replace(snapshot_root / "current")
    finally:
        current_tmp.unlink(missing_ok=True)


def refresh(source_config, snapshot_root, downloader=_download_with_retry, publish=True):
    snapshot_root = Path(snapshot_root)
    snapshots = snapshot_root / "snapshots"
    snapshots.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".refresh-", dir=snapshots))
    sources_manifest = []
    try:
        config = json.loads(Path(source_config).read_text(encoding="utf-8"))
        _validate_sources_config(config)
        osm = config["osm"]
        osm_path = staging / "mazowieckie.osm.pbf"
        osm_metadata = downloader(osm["url"], osm_path, MAX_OSM_BYTES)
        osm_metadata.update({"id": osm["id"], "kind": "osm", "license": osm["license"], "attribution": osm["attribution"]})
        osm_metadata.update({"source_page": osm["source_page"], "coverage": "Mazowieckie"})
        osm_metadata.update(_validate_pbf(osm_path))
        sources_manifest.append(osm_metadata)

        for feed in config["gtfs"]:
            gtfs_path = staging / f"{feed['id']}.gtfs.zip"
            try:
                metadata = downloader(feed["url"], gtfs_path, MAX_GTFS_BYTES)
                if feed.get("require_last_modified") and not metadata.get("source_last_modified"):
                    raise ValueError(f"Source {feed['id']} did not report a Last-Modified header, required by its terms")
                metadata.update({"id": feed["id"], "kind": "static-gtfs", "license": feed["license"], "attribution": feed["attribution"]})
                metadata.update({key: feed[key] for key in ("terms_url", "approval_note") if feed.get(key)})
                metadata.update(_validate_gtfs(gtfs_path, feed))
                metadata.update(_record_validity(gtfs_path))
                metadata.update(_record_coverage(gtfs_path))
            except Exception as error:
                if not feed.get("optional"):
                    raise
                # An optional feed must not block updates of the other feeds; it is left out of this snapshot.
                gtfs_path.unlink(missing_ok=True)
                print(f"WARNING: optional GTFS feed {feed['id']} skipped: {error}", file=sys.stderr, flush=True)
                continue
            if metadata["service_valid_to"] and metadata["service_valid_to"] < datetime.now(timezone.utc).date().isoformat():
                # Keep the newest available feed; the manifest's service_valid_to lets the UI warn.
                print(f"WARNING: GTFS feed {feed['id']} expired on {metadata['service_valid_to']}; keeping the latest available version", file=sys.stderr, flush=True)
            sources_manifest.append(metadata)

        manifest = {
            "schema_version": 1,
            "snapshot_id": uuid.uuid4().hex,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "sources": sources_manifest,
        }
        manifest_path = staging / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        for path in staging.iterdir():
            path.chmod(0o444)
        staging.chmod(0o755)
        snapshot = snapshots / manifest["snapshot_id"]
        staging.rename(snapshot)
        if publish:
            publish_snapshot(snapshot_root, manifest["snapshot_id"])
        return manifest
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise


if __name__ == "__main__":
    config = os.environ.get("SOURCES_CONFIG", "/app/sources.json")
    root = os.environ.get("SNAPSHOT_ROOT", "/data/transport")
    try:
        result = refresh(config, root)
    except Exception as error:
        print(f"refresh failed: {error}", file=sys.stderr)
        sys.exit(1)
    print(f"published snapshot {result['snapshot_id']}")
