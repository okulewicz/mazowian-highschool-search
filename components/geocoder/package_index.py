#!/usr/bin/env python3
"""Package a verified current Photon index into a local, offline-built image."""

import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from urllib.parse import quote, urlparse
from uuid import uuid4

import build_index as bi


POLL_SECONDS = 5
IMAGE_REPOSITORY = "mazowian-highschool-geocoder"
ODBL_ATTRIBUTION = "OpenStreetMap contributors"
GEOFABRIK_ATTRIBUTION = "Geofabrik GmbH"


class PackageError(Exception):
    pass


def read_json(path):
    try:
        value = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise PackageError(f"cannot read JSON metadata at {path}: {error}") from error
    if not isinstance(value, dict):
        raise PackageError(f"JSON metadata is not an object: {path}")
    return value


def validate_geofabrik_url(value, final=False):
    parsed = urlparse(value or "")
    if parsed.scheme != "https" or parsed.netloc != "download.geofabrik.de":
        raise PackageError("index source must be an HTTPS Geofabrik download URL")
    expected = (
        r"/europe/poland/mazowieckie/mazowieckie-\d{6}\.osm\.pbf"
        if final else r"/europe/poland/mazowieckie-latest\.osm\.pbf"
    )
    if not re.fullmatch(expected, parsed.path):
        raise PackageError("index source URL is not the Mazowieckie Geofabrik extract")
    if parsed.query or parsed.fragment:
        raise PackageError("index source URL contains unexpected URL components")


def validate_timestamp(value, name):
    if not isinstance(value, str):
        raise PackageError(f"{name} must be an ISO 8601 timestamp")
    try:
        timestamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise PackageError(f"{name} must be an ISO 8601 timestamp") from error
    if timestamp.tzinfo is None:
        raise PackageError(f"{name} must include a timezone")


def validate_snapshot(data_root):
    data_root = Path(data_root).resolve(strict=True)
    transport_root = (data_root / "transport").resolve(strict=True)
    if data_root not in transport_root.parents:
        raise PackageError("transport directory resolves outside the data volume")
    transport_dir = (transport_root / "current").resolve(strict=True)
    if transport_root not in transport_dir.parents:
        raise PackageError("transport/current resolves outside the data volume")
    transport_manifest = read_json(transport_dir / "manifest.json")
    if not re.fullmatch(r"[0-9a-f]{32}", str(transport_manifest.get("snapshot_id", ""))):
        raise PackageError("current transport manifest lacks a valid snapshot ID")
    sources = [
        item for item in transport_manifest.get("sources", [])
        if isinstance(item, dict) and item.get("kind") == "osm"
    ]
    if len(sources) != 1:
        raise PackageError("current transport snapshot must contain exactly one OSM source")
    source = sources[0]
    if source.get("id") != "geofabrik-mazowieckie":
        raise PackageError("current OSM source is not the approved Mazowieckie Geofabrik extract")
    if source.get("license") != bi.LICENSE:
        raise PackageError("current OSM source does not declare ODbL-1.0")
    validate_geofabrik_url(source.get("source_url"))
    validate_geofabrik_url(source.get("final_url"), final=True)
    validate_timestamp(source.get("retrieved_at"), "OSM retrieval time")
    expected = source.get("sha256", "")
    if not re.fullmatch(r"[0-9a-f]{64}", expected):
        raise PackageError("transport manifest lacks a valid OSM source SHA-256")
    size = source.get("size_bytes")
    if type(size) is not int or size < 1:
        raise PackageError("transport manifest lacks a valid OSM source size")
    pbf = transport_dir / "mazowieckie.osm.pbf"
    if not pbf.is_file() or pbf.is_symlink():
        raise PackageError("current Mazowieckie OSM PBF is missing or not a regular file")
    if pbf.stat().st_size != size:
        raise PackageError("current Mazowieckie OSM PBF size does not match its manifest")
    if bi.sha256_file(pbf) != expected:
        raise PackageError("current Mazowieckie OSM PBF checksum does not match its manifest")
    return transport_manifest, source


def reject_symlinks(root):
    for path in [root, *root.rglob("*")]:
        if path.is_symlink():
            raise PackageError(f"index must not contain symlinks: {path}")


def validate_index(data_root):
    data_root = Path(data_root).resolve(strict=True)
    _, transport_source = validate_snapshot(data_root)
    geocoder_root = (data_root / "geocoder").resolve(strict=True)
    if data_root not in geocoder_root.parents:
        raise PackageError("geocoder directory resolves outside the data volume")
    current = geocoder_root / "current"
    if not current.is_symlink():
        raise PackageError("geocoder/current must be a versioned symlink")
    target = Path(os.readlink(current))
    if (len(target.parts) != 2 or target.parts[0] != "versions"
            or not re.fullmatch(r"[0-9a-f]{64}", target.parts[1])):
        raise PackageError("geocoder/current points outside the versioned index layout")
    version_dir = current.resolve(strict=True)
    versions_dir = (geocoder_root / "versions").resolve(strict=True)
    if data_root not in versions_dir.parents:
        raise PackageError("geocoder versions directory resolves outside the data volume")
    if version_dir.parent != versions_dir or version_dir.name != target.parts[1]:
        raise PackageError("geocoder/current does not resolve to its declared version")
    if {path.name for path in version_dir.iterdir()} != {"manifest.json", "photon_data"}:
        raise PackageError("versioned index contains unexpected or missing files")

    manifest_path = version_dir / "manifest.json"
    manifest = read_json(manifest_path)
    source = manifest.get("source")
    if not isinstance(source, dict):
        raise PackageError("geocoder index manifest lacks source provenance")
    if manifest.get("schema_version") != 1:
        raise PackageError("unsupported geocoder index manifest schema")
    validate_timestamp(manifest.get("generated_at"), "index generation time")
    if manifest.get("version") != target.parts[1]:
        raise PackageError("current symlink and index manifest version differ")
    if not re.fullmatch(r"[0-9a-f]{32}", str(manifest.get("snapshot_id", ""))):
        raise PackageError("geocoder index manifest lacks a valid snapshot ID")
    if source.get("id") != "geofabrik-mazowieckie":
        raise PackageError("geocoder index was not built from the approved OSM source")
    for key in ("sha256", "size_bytes"):
        if source.get(key) != transport_source.get(key):
            raise PackageError(f"index source provenance differs from transport manifest: {key}")
    validate_geofabrik_url(source.get("source_url"))
    validate_geofabrik_url(source.get("final_url"), final=True)
    validate_timestamp(source.get("retrieved_at"), "index source retrieval time")
    if (source.get("license") != bi.LICENSE or manifest.get("license") != bi.LICENSE
            or source.get("coverage") != "Mazowieckie"):
        raise PackageError("geocoder index must declare ODbL-1.0")
    if manifest.get("edition") != bi.edition_from_url(source.get("final_url")):
        raise PackageError("index edition does not match the Geofabrik source URL")
    if "Mazowieckie" not in str(manifest.get("coverage", "")):
        raise PackageError("index manifest does not declare Mazowieckie coverage")
    attribution = manifest.get("attribution", "")
    if ODBL_ATTRIBUTION not in attribution or GEOFABRIK_ATTRIBUTION not in attribution:
        raise PackageError("index manifest lacks OSM or Geofabrik attribution")
    if "https://www.openstreetmap.org/copyright" not in attribution:
        raise PackageError("index manifest lacks the OSM copyright URL")
    if manifest.get("photon_version") != bi.PHOTON_VERSION:
        raise PackageError("index was not built with the pinned Photon version")
    if manifest.get("photon_jar_sha256") != bi.PHOTON_JAR_SHA256:
        raise PackageError("Photon release checksum does not match the pinned build")
    if manifest.get("nominatim_image") != bi.NOMINATIM_IMAGE:
        raise PackageError("index was not built with the pinned Nominatim image")
    if manifest.get("languages") != bi.LANGUAGES.split(","):
        raise PackageError("index language set does not match the pinned build")
    if manifest.get("version") != bi.build_id(source["sha256"]):
        raise PackageError("index version does not match its pinned input identity")

    smoke = manifest.get("smoke")
    if (not isinstance(smoke, dict) or not smoke.get("query")
            or type(smoke.get("features")) is not int or smoke["features"] < 1):
        raise PackageError("index manifest lacks a successful smoke result")
    index_dir = version_dir / "photon_data"
    if not index_dir.is_dir():
        raise PackageError("Photon index directory is missing")
    reject_symlinks(version_dir)
    digest, files, size = bi.tree_digest(index_dir)
    if not files or not size:
        raise PackageError("Photon index is empty")
    if (digest != manifest.get("index_sha256")
            or files != manifest.get("index_files")
            or size != manifest.get("index_bytes")):
        raise PackageError("Photon index checksum, file count, or size does not match manifest")
    return version_dir, manifest


def docker_call(args, capture=False, check=True, env=None):
    try:
        result = subprocess.run(
            ["docker", *args], check=False, text=True, env=env,
            stdout=subprocess.PIPE if capture else None,
            stderr=subprocess.PIPE if capture or not check else None,
        )
    except OSError as error:
        raise PackageError(f"cannot run Docker CLI: {error}") from error
    if check and result.returncode:
        details = result.stderr.strip() if result.stderr else f"exit status {result.returncode}"
        raise PackageError(f"docker {' '.join(args[:3])} failed: {details}")
    return result


def validate_image_ref(value, name):
    prefix = IMAGE_REPOSITORY + ":"
    if not value or not value.startswith(prefix):
        raise PackageError(f"{name} must use the local {IMAGE_REPOSITORY} image name")
    tag = value[len(prefix):]
    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}", tag):
        raise PackageError(f"{name} must include a valid explicit image tag")
    if tag == "latest":
        raise PackageError(f"{name} must not use the mutable latest tag")
    return value


def inspect_image_config(image):
    result = docker_call(["image", "inspect", "--format", "{{json .Config}}", image],
                         capture=True)
    try:
        config = json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise PackageError(f"invalid Docker image configuration for {image}") from error
    return config


def validate_base_image(image, revision):
    config = inspect_image_config(image)
    labels = config.get("Labels") or {}
    if labels.get("org.opencontainers.image.revision") != revision:
        raise PackageError("base image revision label does not match the requested full commit")
    if config.get("Entrypoint") != ["/opt/photon/serve.sh"]:
        raise PackageError("base image does not use the expected Photon serving entrypoint")
    if config.get("User") != "ubuntu":
        raise PackageError("base image does not run Photon as the expected unprivileged user")
    if "2322/tcp" not in (config.get("ExposedPorts") or {}):
        raise PackageError("base image does not expose the expected Photon port")


def resolve_base_image(image):
    result = docker_call(["image", "inspect", "--format", "{{.Id}}", image], capture=True)
    image_id = result.stdout.strip()
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", image_id):
        raise PackageError("Docker did not return a full immutable base image ID")
    return image_id


def image_exists(image):
    result = docker_call(["image", "inspect", "--format", "{{.Id}}", image],
                         capture=True, check=False)
    if result.returncode == 0:
        return True
    message = (result.stderr or "").lower()
    if "no such image" in message or "no such object" in message:
        return False
    raise PackageError(f"cannot check whether output image exists: {result.stderr.strip()}")


@contextmanager
def output_tag_lock(image, base_image):
    name = "geocoder-package-lock-" + hashlib.sha256(image.encode("utf-8")).hexdigest()
    result = docker_call([
        "create", "--name", name, "--pull=never", "--network", "none",
        "--entrypoint", "/bin/true", base_image,
    ], capture=True)
    container_id = result.stdout.strip()
    if not re.fullmatch(r"[0-9a-f]{64}", container_id):
        raise PackageError(
            f"Docker did not confirm the lock container ID; inspect lock {name} manually"
        )
    try:
        yield
    except BaseException as error:
        try:
            docker_call(["rm", container_id], capture=True)
        except PackageError as cleanup_error:
            raise PackageError(f"{error}; lock cleanup failed: {cleanup_error}") from error
        raise
    else:
        docker_call(["rm", container_id], capture=True)


def stage_context(version_dir, manifest_path, target):
    (target / "photon_data").mkdir(parents=True)
    for source in (version_dir / "photon_data").rglob("*"):
        relative = source.relative_to(version_dir / "photon_data")
        destination = target / "photon_data" / relative
        if source.is_dir():
            destination.mkdir(exist_ok=True)
        elif source.is_file():
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, destination)
        else:
            raise PackageError(f"unsupported file in Photon index: {source}")
    shutil.copyfile(manifest_path, target / "manifest.json")
    notice = Path(__file__).with_name("ODbL-NOTICE.txt")
    shutil.copyfile(notice, target / "ODbL-NOTICE.txt")
    for path in [*target.rglob("*"), target]:
        path.chmod(0o555 if path.is_dir() else 0o444)


def smoke_check(image, query, timeout):
    name = f"geocoder-package-smoke-{uuid4().hex[:12]}"
    docker_call(["run", "--detach", "--rm", "--name", name, "--network", "none",
                 "--memory", "3g", image], capture=True)
    deadline = time.monotonic() + timeout
    try:
        while time.monotonic() < deadline:
            running = docker_call(
                ["inspect", "--format", "{{.State.Running}}", name],
                capture=True, check=False,
            )
            if running.returncode or running.stdout.strip() != "true":
                logs = docker_call(["logs", name], capture=True, check=False)
                raise PackageError(
                    f"bundled Photon container exited before becoming ready: "
                    f"{(logs.stdout + logs.stderr)[-2000:]}"
                )
            status = docker_call(
                ["exec", name, "/opt/photon/query.sh", "/status"],
                capture=True, check=False,
            )
            first_line = status.stdout.splitlines()[0] if status.stdout else ""
            if status.returncode == 0 and re.match(r"HTTP/\d(?:\.\d)? 200 ", first_line):
                break
            time.sleep(POLL_SECONDS)
        else:
            raise PackageError("timed out waiting for the bundled Photon service")

        path = f"/api?q={quote(query, safe='')}&limit=1&lang=pl"
        response = docker_call(
            ["exec", name, "/opt/photon/query.sh", path], capture=True
        ).stdout
        parts = re.split(r"\r?\n\r?\n", response, maxsplit=1)
        if len(parts) != 2:
            raise PackageError("bundled Photon smoke query returned an invalid HTTP response")
        features = json.loads(parts[1]).get("features", [])
        if not features:
            raise PackageError(f"bundled Photon smoke query {query!r} returned no results")
        return {"query": query, "features": len(features)}
    finally:
        docker_call(["rm", "-f", name], capture=True, check=False)


def run_package(data_root, base_image, output_image, revision, query="Warszawa",
                timeout=600, dockerfile=None):
    if not re.fullmatch(r"[0-9a-f]{40}", revision or ""):
        raise PackageError("revision must be a full 40-character lowercase Git commit SHA")
    base_image = validate_image_ref(base_image, "base image")
    output_image = validate_image_ref(output_image, "output image")
    if base_image == output_image:
        raise PackageError("base image and output image must differ")

    version_dir, manifest = validate_index(data_root)
    base_image_id = resolve_base_image(base_image)
    validate_base_image(base_image_id, revision)
    with output_tag_lock(output_image, base_image_id):
        return package_locked(version_dir, manifest, base_image_id, output_image,
                              revision, query, timeout, dockerfile)


def package_locked(version_dir, manifest, base_image, output_image, revision,
                   query, timeout, dockerfile):
    if image_exists(output_image):
        raise PackageError(f"refusing to overwrite existing output image: {output_image}")
    dockerfile = Path(dockerfile or Path(__file__).with_name("Dockerfile.indexed"))
    if not dockerfile.is_file():
        raise PackageError(f"indexed-image Dockerfile is missing: {dockerfile}")

    staging_image = output_image.rpartition(":")[0] + f":validation-{uuid4().hex}"
    if image_exists(staging_image):
        raise PackageError(f"refusing to overwrite staging image: {staging_image}")
    with tempfile.TemporaryDirectory(prefix="geocoder-package-") as directory:
        context = Path(directory)
        stage_context(version_dir, version_dir / "manifest.json", context)
        docker_call([
            "build", "--pull=false", "--network=none", "--tag", staging_image,
            "--file", str(dockerfile),
            "--build-arg", f"GEOCODER_BASE_IMAGE={base_image}",
            "--build-arg", f"GEOCODER_REVISION={revision}",
            "--build-arg", f"GEOCODER_INDEX_VERSION={manifest['version']}",
            "--build-arg", f"GEOCODER_SNAPSHOT_ID={manifest['snapshot_id']}",
            "--build-arg", f"GEOCODER_INDEX_SHA256={manifest['index_sha256']}",
            str(context),
        ], env={**os.environ, "DOCKER_BUILDKIT": "0"})
        try:
            smoke = smoke_check(staging_image, query, timeout)
            config = inspect_image_config(staging_image)
            labels = config.get("Labels") or {}
            expected_labels = {
                "org.opencontainers.image.revision": revision,
                "org.mazowian.source_repository": "https://github.com/okulewicz/mazowian-highschool-search",
                "org.mazowian.geocoder.index.version": manifest["version"],
                "org.mazowian.geocoder.snapshot.id": manifest["snapshot_id"],
                "org.mazowian.geocoder.index.sha256": manifest["index_sha256"],
            }
            if any(labels.get(key) != value for key, value in expected_labels.items()):
                raise PackageError("bundled image labels do not match the verified index manifest")
            if labels.get("org.opencontainers.image.source"):
                raise PackageError("bundled image must not link its private package to a source repository")
            if image_exists(output_image):
                raise PackageError(f"refusing to overwrite existing output image: {output_image}")
            docker_call(["image", "tag", staging_image, output_image])
        finally:
            docker_call(["image", "rm", staging_image], capture=True, check=False)

    return {
        "image": output_image,
        "revision": revision,
        "snapshot_id": manifest["snapshot_id"],
        "index_version": manifest["version"],
        "index_sha256": manifest["index_sha256"],
        "index_files": manifest["index_files"],
        "index_bytes": manifest["index_bytes"],
        "license": manifest["license"],
        "attribution": manifest["attribution"],
        "smoke": smoke,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, default=Path("/data"))
    parser.add_argument("--base-image", default=os.environ.get("GEOCODER_BASE_IMAGE", ""))
    parser.add_argument("--image", default=os.environ.get("GEOCODER_BUNDLED_IMAGE", ""))
    parser.add_argument("--revision", default=os.environ.get("GEOCODER_REVISION", ""))
    parser.add_argument("--smoke-query", default="Warszawa")
    parser.add_argument("--timeout", type=int, default=600)
    args = parser.parse_args(argv)
    try:
        result = run_package(
            args.data_root, args.base_image, args.image, args.revision,
            query=args.smoke_query, timeout=args.timeout,
        )
    except (OSError, ValueError, KeyError, PackageError, subprocess.CalledProcessError) as error:
        print(f"geocoder image packaging failed: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
