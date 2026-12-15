#!/usr/bin/env python3
"""Launch one disposable runner container against the private release repo."""

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import uuid


PRIVATE_RELEASE_REPOSITORY = (
    "https://github.com/okulewicz/mazowian-highschool-search-release"
)
RUNNER_IMAGE = "mazowian-local-runner:2.339.0"
RUNNER_IMAGE_TITLE = "Mazowian local release runner"
RUNNER_VERSION = "2.339.0"
DOCKER_SOCKET = Path("/var/run/docker.sock")
DOCKER_HOST = "unix:///var/run/docker.sock"
TOKEN_DIRECTORY_TARGET = "/run/secrets"
TOKEN_FILE_NAME = "runner-registration-token"
CONTAINER_NAME = "mazowian-local-release-runner"


class RunnerLaunchError(Exception):
    """A safe local runner precondition or launch failed."""


def validate_token_stat(token_stat):
    if not stat.S_ISREG(token_stat.st_mode):
        raise RunnerLaunchError("token file must be a regular, non-symlink file")
    if stat.S_IMODE(token_stat.st_mode) & 0o077:
        raise RunnerLaunchError("token file must not grant group or other access")
    if token_stat.st_uid != os.getuid():
        raise RunnerLaunchError("token file must be owned by the current user")
    if token_stat.st_size == 0:
        raise RunnerLaunchError("token file must be non-empty and readable")


def validate_token_file(token_file):
    path = Path(token_file).expanduser()
    if not path.is_absolute():
        raise RunnerLaunchError("token file path must be absolute")
    if path.is_symlink():
        raise RunnerLaunchError("token file must be a regular, non-symlink file")
    resolved_path = path.resolve()
    if not resolved_path.is_file():
        raise RunnerLaunchError("token file must be a regular, non-symlink file")

    validate_token_stat(resolved_path.stat())
    parent_stat = resolved_path.parent.stat()
    if parent_stat.st_uid != os.getuid() or stat.S_IMODE(parent_stat.st_mode) & 0o022:
        raise RunnerLaunchError("token file directory must be user-owned and not group/world writable")
    if not os.access(resolved_path, os.R_OK):
        raise RunnerLaunchError("token file must be non-empty and readable")
    if any(char in str(resolved_path) for char in (",", "\n", "\r")):
        raise RunnerLaunchError("token file path cannot contain commas or newlines")
    return resolved_path


def create_runtime_token_copy(token_file):
    secret_dir = Path(tempfile.mkdtemp(prefix="local-release-token-", dir="/tmp"))
    try:
        token_copy = secret_dir / TOKEN_FILE_NAME
        source_fd = os.open(token_file, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(source_fd, "rb") as source:
            validate_token_stat(os.fstat(source.fileno()))
            descriptor = os.open(
                token_copy,
                os.O_WRONLY | os.O_CREAT | os.O_EXCL,
                0o600,
            )
            with os.fdopen(descriptor, "wb") as destination:
                shutil.copyfileobj(source, destination)
        os.chmod(secret_dir, 0o700)
        os.chmod(token_copy, 0o600)
        if token_copy.stat().st_size == 0:
            raise RunnerLaunchError("runtime token copy is empty")
        return secret_dir
    except BaseException:
        shutil.rmtree(secret_dir, ignore_errors=False)
        raise


def validate_image_id(image_id):
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", image_id):
        raise RunnerLaunchError("local runner image did not resolve to an image ID")
    return image_id


def validate_image_inspect(output):
    try:
        image_id, labels_json = output.split("|", 1)
        labels = json.loads(labels_json)
    except (ValueError, json.JSONDecodeError) as exc:
        raise RunnerLaunchError("local runner image metadata is invalid") from exc

    validate_image_id(image_id)
    if not isinstance(labels, dict):
        raise RunnerLaunchError("local runner image labels are missing")
    revision = labels.get("org.opencontainers.image.revision")
    if (
        labels.get("org.opencontainers.image.title") != RUNNER_IMAGE_TITLE
        or labels.get("org.opencontainers.image.version") != RUNNER_VERSION
        or not isinstance(revision, str)
        or not re.fullmatch(r"[0-9a-f]{40}", revision)
        or "org.opencontainers.image.source" in labels
    ):
        raise RunnerLaunchError("local runner image identity or provenance labels are invalid")
    return image_id


def build_container_args(image_id, secret_dir, work_dir, socket_gid, uid, gid, name):
    secret_dir = Path(secret_dir).resolve()
    work_dir = Path(work_dir).resolve()
    if "," in str(secret_dir) or "," in str(work_dir):
        raise RunnerLaunchError("temporary mount paths cannot contain commas")

    return [
        "docker", "--host", DOCKER_HOST, "run",
        "--rm",
        "--init",
        "--read-only",
        "--name", CONTAINER_NAME,
        "--user", f"{uid}:{gid}",
        "--group-add", str(socket_gid),
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--tmpfs", f"/run:rw,exec,nosuid,nodev,size=768m,uid={uid},gid={gid},mode=0755",
        "--tmpfs", "/tmp:rw,nosuid,nodev,mode=1777,size=64m",
        "--mount",
        f"type=bind,source={secret_dir},target={TOKEN_DIRECTORY_TARGET}",
        "--mount",
        f"type=bind,source={DOCKER_SOCKET},target={DOCKER_SOCKET}",
        "--mount",
        f"type=bind,source={work_dir},target={work_dir}",
        "--env", f"RUNNER_NAME={name}",
        "--env", f"RUNNER_WORK_DIR={work_dir}",
        image_id,
    ]


def docker_call(args, *, capture_output=False):
    env = os.environ.copy()
    for key in ("DOCKER_CONTEXT", "DOCKER_HOST", "DOCKER_TLS_VERIFY", "DOCKER_CERT_PATH"):
        env.pop(key, None)
    try:
        return subprocess.run(
            args,
            check=False,
            capture_output=capture_output,
            text=True,
            env=env,
        )
    except FileNotFoundError as exc:
        raise RunnerLaunchError("Docker CLI is not installed or not on PATH") from exc


def resolve_local_image():
    result = docker_call([
        "docker", "--host", DOCKER_HOST,
        "image", "inspect",
        "--format={{.Id}}|{{json .Config.Labels}}",
        RUNNER_IMAGE,
    ], capture_output=True)
    if result.returncode != 0:
        raise RunnerLaunchError(
            f"build the pinned local image first: {RUNNER_IMAGE}"
        )
    return validate_image_inspect(result.stdout.strip())


def check_local_linux_docker():
    if os.name != "posix" or not hasattr(os, "geteuid"):
        raise RunnerLaunchError(
            "run from Linux or WSL2 with Docker Desktop Linux integration"
        )
    if os.geteuid() == 0:
        raise RunnerLaunchError("run as a non-root local user")

    try:
        socket_stat = DOCKER_SOCKET.stat()
    except OSError as exc:
        raise RunnerLaunchError(
            "local Docker socket is unavailable; use a Linux host or WSL2 integration"
        ) from exc
    if not stat.S_ISSOCK(socket_stat.st_mode) or not os.access(DOCKER_SOCKET, os.W_OK):
        raise RunnerLaunchError("local Docker socket must be writable by this user")

    result = docker_call([
        "docker", "--host", DOCKER_HOST, "info", "--format={{.OSType}}",
    ], capture_output=True)
    if result.returncode != 0 or result.stdout.strip() != "linux":
        raise RunnerLaunchError("Docker daemon must be the local Linux engine")
    return socket_stat.st_gid


def run_runner(token_file):
    token_path = validate_token_file(token_file)
    socket_gid = check_local_linux_docker()
    image_id = resolve_local_image()
    uid = os.getuid()
    gid = os.getgid()
    name = f"local-release-{uuid.uuid4().hex[:12]}"
    work_dir = None
    secret_dir = None
    try:
        work_dir = Path(tempfile.mkdtemp(prefix="local-release-runner-", dir="/tmp"))
        os.chmod(work_dir, 0o700)
        secret_dir = create_runtime_token_copy(token_path)
        command = build_container_args(
            image_id, secret_dir, work_dir, socket_gid, uid, gid, name
        )
        result = docker_call(command)
        return result.returncode
    finally:
        try:
            if secret_dir is not None:
                shutil.rmtree(secret_dir, ignore_errors=False)
        finally:
            if work_dir is not None:
                shutil.rmtree(work_dir, ignore_errors=False)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--token-file",
        required=True,
        help="absolute path to a private, short-lived repository registration-token file",
    )
    args = parser.parse_args(argv)
    try:
        return run_runner(args.token_file)
    except RunnerLaunchError as exc:
        print(f"local-runner: {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"local-runner: temporary file handling failed: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
