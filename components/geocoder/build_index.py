#!/usr/bin/env python3
"""Build and atomically publish a Mazovia-only Photon index.

Imports the Geofabrik snapshot already stored by the transport-data job into a
throw-away Nominatim container, exports it into a Photon index and publishes
the index as a versioned directory. Nominatim is a build-time tool only.
"""

import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from urllib.parse import quote


PHOTON_VERSION = "1.3.0"
PHOTON_JAR_SHA256 = "a89707c0045e4807b2a1180e132e68e108d998709f48b6c94b98a6e281f571a5"
NOMINATIM_IMAGE = (
    "mediagis/nominatim:5.3.3@sha256:"
    "168c30e20fbba0c2e8199fca7a8aa2640e8cc1a62f8b05b1958897796fdb38f1"
)
LANGUAGES = "pl,en"
IMPORT_CONFIG = "nominatim-import-style=full;photon-import-v1"
ATTRIBUTION = (
    "\u00a9 OpenStreetMap contributors (ODbL 1.0, "
    "https://www.openstreetmap.org/copyright); Geofabrik GmbH processing; "
    "search by Photon (komoot, Apache-2.0)"
)
LICENSE = "ODbL-1.0"
KEEP_VERSIONS = 2
NOMINATIM_READY = "Nominatim is ready to accept requests"
POLL_SECONDS = 10


class BuildError(Exception):
    pass


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def tree_digest(directory):
    """Digest of `find . -type f | sort | xargs sha256sum | sha256sum` (serve.sh)."""
    directory = Path(directory)
    entries = sorted(
        "./" + path.relative_to(directory).as_posix()
        for path in directory.rglob("*")
        if path.is_file()
    )
    lines = "".join(f"{sha256_file(directory / name)}  {name}\n" for name in entries)
    size = sum((directory / name).stat().st_size for name in entries)
    return hashlib.sha256(lines.encode("utf-8")).hexdigest(), len(entries), size


def build_id(pbf_sha256):
    identity = "\n".join(
        (pbf_sha256, NOMINATIM_IMAGE, PHOTON_JAR_SHA256, LANGUAGES, IMPORT_CONFIG)
    )
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()


def edition_from_url(url):
    match = re.search(r"-(\d{6})\.osm\.pbf$", url or "")
    return match.group(1) if match else "unknown"


def load_snapshot(snapshot_dir):
    """Return the verified OSM source of a transport-data snapshot."""
    snapshot_dir = Path(snapshot_dir).resolve(strict=True)
    manifest = json.loads((snapshot_dir / "manifest.json").read_text(encoding="utf-8"))
    sources = [item for item in manifest.get("sources", []) if item.get("kind") == "osm"]
    if len(sources) != 1:
        raise BuildError("snapshot manifest must contain exactly one OSM source")
    source = sources[0]
    expected = source.get("sha256", "")
    if not re.fullmatch(r"[0-9a-f]{64}", expected):
        raise BuildError("snapshot manifest lacks a SHA-256 for the OSM source")
    pbf = snapshot_dir / "mazowieckie.osm.pbf"
    if not pbf.is_file():
        raise BuildError(f"OSM snapshot file is missing: {pbf}")
    actual = sha256_file(pbf)
    if actual != expected:
        raise BuildError(f"input checksum mismatch: expected {expected}, got {actual}")
    return {
        "pbf": pbf,
        "snapshot_id": manifest.get("snapshot_id"),
        "source": {
            "id": source.get("id"),
            "source_url": source.get("source_url"),
            "final_url": source.get("final_url"),
            "retrieved_at": source.get("retrieved_at"),
            "sha256": actual,
            "size_bytes": pbf.stat().st_size,
            "coverage": source.get("coverage"),
            "license": source.get("license"),
        },
    }


class Docker:
    def __init__(self, data_root, volume=None):
        self.data_root = Path(data_root).resolve()
        self.volume = volume
        if volume and not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", volume):
            raise ValueError("Invalid Docker data volume name")

    def run(self, *args, capture=False):
        return subprocess.run(
            ["docker", *args], check=True, text=True,
            stdout=subprocess.PIPE if capture else None,
        )

    def mount(self, readonly):
        source = f"source={self.volume}" if self.volume else f"source={self.data_root}"
        kind = "volume" if self.volume else "bind"
        return ["--mount", f"type={kind},{source},target=/data" + (",readonly" if readonly else "")]

    def path(self, path):
        return "/data/" + Path(path).resolve().relative_to(self.data_root).as_posix()

    def remove(self, *names):
        for name in names:
            subprocess.run(["docker", "rm", "-fv", name], check=False, capture_output=True)

    def logs(self, name):
        result = subprocess.run(
            ["docker", "logs", name], check=False, text=True, capture_output=True
        )
        return result.stdout + result.stderr

    def running(self, name):
        result = subprocess.run(
            ["docker", "inspect", "-f", "{{.State.Running}}", name],
            check=False, text=True, capture_output=True,
        )
        return result.stdout.strip() == "true"


def wait_for(docker, name, ready, timeout):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not docker.running(name):
            raise BuildError(f"container {name} exited:\n{docker.logs(name)[-2000:]}")
        if ready(name):
            return
        time.sleep(POLL_SECONDS)
    raise BuildError(f"timed out waiting for container {name}")


def import_nominatim(docker, network, name, pbf, password, timeout):
    docker.run(
        "run", "-d", "--name", name, "--network", network, "--shm-size", "1g",
        "--memory", "12g", *docker.mount(readonly=True),
        "-e", f"PBF_PATH={docker.path(pbf)}", "-e", f"NOMINATIM_PASSWORD={password}",
        "-e", "THREADS=4", NOMINATIM_IMAGE,
    )
    wait_for(docker, name, lambda n: NOMINATIM_READY in docker.logs(n), timeout)


def export_photon(docker, network, nominatim, image, staging, password, threads, timeout):
    command = [
        "run", "--rm", "--network", network, "--user", "0", "--memory", "8g",
        *docker.mount(readonly=False), "--entrypoint", "java", image,
        "-Xmx4g", "-jar", "/opt/photon/photon.jar", "import",
        "-host", nominatim, "-port", "5432", "-user", "nominatim",
        "-password", password, "-database", "nominatim",
        "-languages", LANGUAGES, "-j", str(threads), "-data-dir", docker.path(staging),
    ]
    try:
        subprocess.run(["docker", *command], check=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as error:
        raise BuildError("Photon import timed out") from error


def smoke_check(docker, network, image, staging, query, timeout):
    """Serve the staged index exactly as in production and require a hit."""
    name = f"geocoder-smoke-{secrets.token_hex(4)}"
    try:
        docker.run(
            "run", "-d", "--name", name, "--network", network, "--memory", "4g",
            *docker.mount(readonly=True), "-e", f"GEOCODER_INDEX_DIR={docker.path(staging)}",
            image,
        )

        def ready(container):
            result = subprocess.run(
                ["docker", "exec", container, "/opt/photon/query.sh", "/status"],
                check=False, text=True, capture_output=True,
            )
            return " 200 " in result.stdout.split("\n", 1)[0]

        wait_for(docker, name, ready, timeout)
        path = f"/api?q={quote(query, safe='')}&limit=1&lang=pl"
        response = docker.run("exec", name, "/opt/photon/query.sh", path, capture=True).stdout
        body = re.split(r"\r?\n\r?\n", response, maxsplit=1)[1]
        features = json.loads(body).get("features", [])
        if not features:
            raise BuildError(f"smoke query {query!r} returned no results")
        return {"query": query, "features": len(features)}
    except (ValueError, IndexError) as error:
        raise BuildError(f"smoke query returned an unusable response: {error}") from error
    finally:
        docker.remove(name)


def publish(geocoder_root, version_dir):
    """Swap `current` atomically, keeping the previous version as last known good."""
    versions = version_dir.parent
    current = geocoder_root / "current"
    if current.exists() and not current.is_symlink():
        raise BuildError(f"refusing to replace non-symlink pointer: {current}")
    old = os.readlink(current) if current.is_symlink() else None
    relative = Path("versions") / version_dir.name
    if old is not None and Path(old).name != version_dir.name:
        previous_tmp = geocoder_root / f".previous-{os.getpid()}"
        previous_tmp.unlink(missing_ok=True)
        previous_tmp.symlink_to(old)
        os.replace(previous_tmp, geocoder_root / "previous")
    link = geocoder_root / f".current-{os.getpid()}"
    link.unlink(missing_ok=True)
    link.symlink_to(relative)
    os.replace(link, current)
    keep = {version_dir.name}
    previous = geocoder_root / "previous"
    if previous.is_symlink():
        keep.add(Path(os.readlink(previous)).name)
    for path in versions.iterdir():
        if path.is_dir() and not path.name.startswith(".") and path.name not in keep:
            shutil.rmtree(path)


def verify_version(version_dir, pbf_sha256):
    manifest_path = version_dir / "manifest.json"
    if not manifest_path.is_file() or not (version_dir / "photon_data").is_dir():
        raise BuildError(f"incomplete existing index version: {version_dir}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("source", {}).get("sha256") != pbf_sha256:
        raise BuildError(f"existing index version has conflicting provenance: {version_dir}")
    digest = tree_digest(version_dir / "photon_data")[0]
    if digest != manifest.get("index_sha256"):
        raise BuildError(f"existing index version checksum mismatch: {version_dir}")
    return manifest


def run_build(snapshot_dir, data_root, image, volume=None, query="Warszawa",
              threads=4, timeout=6 * 3600):
    snapshot = load_snapshot(snapshot_dir)
    docker = Docker(data_root, volume)
    docker.path(snapshot["pbf"])
    geocoder_root = Path(data_root).resolve() / "geocoder"
    versions = geocoder_root / "versions"
    versions.mkdir(parents=True, exist_ok=True)
    version = build_id(snapshot["source"]["sha256"])
    version_dir = versions / version

    with (geocoder_root / ".build.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        return build_locked(snapshot, docker, geocoder_root, version_dir, image,
                            query, threads, timeout)


def build_locked(snapshot, docker, geocoder_root, version_dir, image, query, threads, timeout):
    versions = version_dir.parent
    version = version_dir.name
    if version_dir.exists():
        manifest = verify_version(version_dir, snapshot["source"]["sha256"])
        publish(geocoder_root, version_dir)
        return manifest

    staging = Path(tempfile.mkdtemp(prefix=".index-", dir=versions))
    suffix = secrets.token_hex(4)
    network, nominatim = f"geocoder-build-{suffix}", f"geocoder-nominatim-{suffix}"
    password = secrets.token_urlsafe(24)
    try:
        docker.run("network", "create", "--internal", network)
        import_nominatim(docker, network, nominatim, snapshot["pbf"], password, timeout)
        export_photon(docker, network, nominatim, image, staging, password, threads, timeout)
        docker.remove(nominatim)

        photon_data = staging / "photon_data"
        digest, files, size = tree_digest(photon_data) if photon_data.is_dir() else (None, 0, 0)
        if not files or not size:
            raise BuildError("Photon import produced an empty index")
        manifest = {
            "schema_version": 1,
            "version": version,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "snapshot_id": snapshot["snapshot_id"],
            "source": snapshot["source"],
            "edition": edition_from_url(snapshot["source"]["final_url"]),
            "coverage": "Mazowieckie (Geofabrik extract), same snapshot as the map tiles",
            "license": LICENSE,
            "attribution": ATTRIBUTION,
            "photon_version": PHOTON_VERSION,
            "photon_jar_sha256": PHOTON_JAR_SHA256,
            "nominatim_image": NOMINATIM_IMAGE,
            "languages": LANGUAGES.split(","),
            "index_sha256": digest,
            "index_files": files,
            "index_bytes": size,
        }
        (staging / "manifest.json").write_text(
            json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        for path in [staging, *staging.rglob("*")]:
            path.chmod(path.stat().st_mode | 0o444 | (0o111 if path.is_dir() else 0))
        manifest["smoke"] = smoke_check(docker, network, image, staging, query, 600)
        (staging / "manifest.json").write_text(
            json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        os.replace(staging, version_dir)
        publish(geocoder_root, version_dir)
        return manifest
    finally:
        docker.remove(nominatim)
        subprocess.run(["docker", "network", "rm", network], check=False, capture_output=True)
        if staging.exists():
            shutil.rmtree(staging)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, default=Path("/data"))
    parser.add_argument("--snapshot-dir", type=Path,
                        help="transport snapshot (default: DATA_ROOT/transport/current)")
    parser.add_argument("--image", default=os.environ.get(
        "GEOCODER_IMAGE", "mazowian-highschool-geocoder:local"))
    parser.add_argument("--smoke-query", default="Warszawa")
    args = parser.parse_args(argv)
    snapshot_dir = args.snapshot_dir or args.data_root / "transport" / "current"
    try:
        manifest = run_build(
            snapshot_dir, args.data_root, args.image,
            volume=os.environ.get("DATA_VOLUME"), query=args.smoke_query,
        )
    except (OSError, ValueError, KeyError, BuildError, subprocess.CalledProcessError) as error:
        print(f"geocoder index build failed; last known good index kept: {error}", file=sys.stderr)
        return 1
    print(json.dumps(manifest, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
