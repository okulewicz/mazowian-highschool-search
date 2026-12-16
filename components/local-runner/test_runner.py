import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import uuid
from unittest import mock


HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run_local


class LauncherTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.token_file = self.root / "registration-token"
        self.token_file.write_text("synthetic-one-time-token\n", encoding="utf-8")
        self.token_file.chmod(0o600)

    def test_token_file_requires_private_regular_file(self):
        self.assertEqual(run_local.validate_token_file(self.token_file), self.token_file)

        self.token_file.chmod(0o644)
        with self.assertRaisesRegex(run_local.RunnerLaunchError, "group or other"):
            run_local.validate_token_file(self.token_file)

        self.token_file.chmod(0o600)
        exposed_directory = self.root / "shared"
        exposed_directory.mkdir(mode=0o755)
        exposed_directory.chmod(0o777)
        exposed_token = exposed_directory / "token"
        exposed_token.write_text("synthetic-token", encoding="utf-8")
        exposed_token.chmod(0o600)
        with self.assertRaisesRegex(run_local.RunnerLaunchError, "directory"):
            run_local.validate_token_file(exposed_token)

        with mock.patch.object(Path, "resolve", return_value=exposed_token):
            with self.assertRaisesRegex(run_local.RunnerLaunchError, "directory"):
                run_local.validate_token_file(self.token_file)

        link = self.root / "token-link"
        link.symlink_to(self.token_file)
        with self.assertRaisesRegex(run_local.RunnerLaunchError, "non-symlink"):
            run_local.validate_token_file(link)

    def test_runtime_token_copy_is_private_and_preserves_operator_file(self):
        secret_dir = run_local.create_runtime_token_copy(self.token_file)
        try:
            token_copy = secret_dir / run_local.TOKEN_FILE_NAME
            self.assertEqual(secret_dir.stat().st_mode & 0o777, 0o700)
            self.assertEqual(token_copy.stat().st_mode & 0o777, 0o600)
            self.assertEqual(
                token_copy.read_text(encoding="utf-8"),
                "synthetic-one-time-token\n",
            )
            self.assertTrue(self.token_file.exists())
        finally:
            shutil.rmtree(secret_dir)

    def test_runtime_token_copy_rechecks_file_after_validation(self):
        self.token_file.chmod(0o644)
        with self.assertRaisesRegex(run_local.RunnerLaunchError, "group or other"):
            run_local.create_runtime_token_copy(self.token_file)

        link = self.root / "replacement-link"
        link.symlink_to(self.token_file)
        with self.assertRaises(OSError):
            run_local.create_runtime_token_copy(link)

    def test_runner_container_mounts_only_private_token_directory(self):
        secret_dir = self.root / "secret-copy"
        secret_dir.mkdir(mode=0o700)
        token_copy = secret_dir / run_local.TOKEN_FILE_NAME
        token_copy.write_text("synthetic-one-time-token\n", encoding="utf-8")
        token_copy.chmod(0o600)
        work_dir = self.root / "work"
        work_dir.mkdir()
        args = run_local.build_container_args(
            "sha256:" + "a" * 64,
            secret_dir,
            work_dir,
            socket_gid=998,
            uid=1000,
            gid=1000,
            name="local-release-test",
        )

        self.assertIn("--rm", args)
        self.assertIn("--read-only", args)
        self.assertIn("--cap-drop=ALL", args)
        self.assertIn(
            "/run:rw,exec,nosuid,nodev,size=768m,uid=1000,gid=1000,mode=0755",
            args,
        )
        self.assertEqual(args[args.index("--name") + 1], run_local.CONTAINER_NAME)
        self.assertIn("--group-add", args)
        self.assertEqual(args[args.index("--group-add") + 1], "998")
        self.assertIn(
            f"type=bind,source={run_local.DOCKER_SOCKET},target={run_local.DOCKER_SOCKET}",
            args,
        )
        self.assertIn(
            f"type=bind,source={secret_dir},target={run_local.TOKEN_DIRECTORY_TARGET}",
            args,
        )
        self.assertNotIn(str(self.token_file), args)
        self.assertFalse(any("readonly" in arg and str(secret_dir) in arg for arg in args))
        self.assertTrue(any(
            arg == f"type=bind,source={work_dir},target={work_dir}" for arg in args
        ))
        self.assertNotIn("synthetic-one-time-token", args)
        self.assertFalse(any(arg.startswith("RUNNER_TOKEN=") for arg in args))

    def test_launcher_resolves_image_before_running_and_cleans_work_directory(self):
        image_id = "sha256:" + "b" * 64
        info = subprocess.CompletedProcess([], 0, stdout="linux\n", stderr="")
        labels = {
            "org.opencontainers.image.title": run_local.RUNNER_IMAGE_TITLE,
            "org.opencontainers.image.version": run_local.RUNNER_VERSION,
            "org.opencontainers.image.revision": "c" * 40,
        }
        inspected = subprocess.CompletedProcess(
            [], 0, stdout=image_id + "|" + json.dumps(labels), stderr=""
        )
        launched = subprocess.CompletedProcess([], 0, stdout="", stderr="")
        calls = []
        temp_dirs = []

        def fake_mkdtemp(prefix, dir):
            path = self.root / prefix.rstrip("-")
            path.mkdir(mode=0o700)
            temp_dirs.append(path)
            return str(path)

        def fake_docker(args, *, capture_output=False):
            calls.append(args)
            if "info" in args:
                return info
            if "inspect" in args:
                return inspected
            return launched

        with (
            mock.patch.object(run_local, "docker_call", side_effect=fake_docker),
            mock.patch.object(run_local, "check_local_linux_docker", return_value=998),
            mock.patch.object(run_local, "resolve_local_image", return_value=image_id),
            mock.patch.object(run_local.tempfile, "mkdtemp", side_effect=fake_mkdtemp),
        ):
            self.assertEqual(run_local.run_runner(self.token_file), 0)

        self.assertEqual(len(calls), 1)
        command = calls[0]
        self.assertEqual(command[-1], image_id)
        self.assertIn("--rm", command)
        self.assertEqual(len(temp_dirs), 2)
        self.assertTrue(all(not path.exists() for path in temp_dirs))
        self.assertEqual(
            self.token_file.read_text(encoding="utf-8"),
            "synthetic-one-time-token\n",
        )

    def test_launcher_removes_runtime_token_copy_after_docker_failure(self):
        image_id = "sha256:" + "e" * 64
        temp_dirs = []

        def fake_mkdtemp(prefix, dir):
            path = self.root / prefix.rstrip("-")
            path.mkdir(mode=0o700)
            temp_dirs.append(path)
            return str(path)

        def failed_docker(args, *, capture_output=False):
            mount = next(
                arg for arg in args
                if arg.startswith("type=bind,source=")
                and f",target={run_local.TOKEN_DIRECTORY_TARGET}" in arg
            )
            secret_dir = Path(mount.split("source=", 1)[1].split(",target=", 1)[0])
            self.assertEqual(
                (secret_dir / run_local.TOKEN_FILE_NAME).read_text(encoding="utf-8"),
                "synthetic-one-time-token\n",
            )
            return subprocess.CompletedProcess(args, 1, stdout="", stderr="failed")

        with (
            mock.patch.object(run_local, "docker_call", side_effect=failed_docker),
            mock.patch.object(run_local, "check_local_linux_docker", return_value=998),
            mock.patch.object(run_local, "resolve_local_image", return_value=image_id),
            mock.patch.object(run_local.tempfile, "mkdtemp", side_effect=fake_mkdtemp),
        ):
            self.assertEqual(run_local.run_runner(self.token_file), 1)

        self.assertTrue(self.token_file.exists())
        self.assertEqual(
            self.token_file.read_text(encoding="utf-8"),
            "synthetic-one-time-token\n",
        )
        self.assertEqual(len(temp_dirs), 2)
        self.assertTrue(all(not path.exists() for path in temp_dirs))

    def test_image_id_must_be_immutable_sha256(self):
        self.assertEqual(
            run_local.validate_image_id("sha256:" + "0" * 64),
            "sha256:" + "0" * 64,
        )
        with self.assertRaisesRegex(run_local.RunnerLaunchError, "image ID"):
            run_local.validate_image_id("mazowian-local-runner:latest")

    def test_image_identity_requires_commit_and_omits_source_link_label(self):
        labels = {
            "org.opencontainers.image.title": run_local.RUNNER_IMAGE_TITLE,
            "org.opencontainers.image.version": run_local.RUNNER_VERSION,
            "org.opencontainers.image.revision": "c" * 40,
        }
        image_id = "sha256:" + "d" * 64
        output = image_id + "|" + json.dumps(labels)
        self.assertEqual(run_local.validate_image_inspect(output), image_id)

        labels["org.opencontainers.image.source"] = (
            "https://github.com/okulewicz/mazowian-highschool-search"
        )
        output = image_id + "|" + json.dumps(labels)
        with self.assertRaisesRegex(run_local.RunnerLaunchError, "provenance"):
            run_local.validate_image_inspect(output)

    def test_persistent_contract_image_supports_a_fresh_volume_as_runner_user(self):
        docker = shutil.which("docker")
        if not docker:
            self.skipTest("Docker CLI is unavailable")

        daemon = subprocess.run(
            [docker, "info", "--format", "{{.OSType}}"],
            check=False,
            capture_output=True,
            text=True,
        )
        if daemon.returncode != 0 or daemon.stdout.strip() != "linux":
            self.skipTest("Local Linux Docker daemon is unavailable")

        image = subprocess.run(
            [
                docker,
                "image",
                "inspect",
                "--format={{json .Config.Labels}}",
                run_local.RUNNER_IMAGE,
            ],
            check=False,
            capture_output=True,
            text=True,
        )
        if image.returncode != 0:
            self.skipTest("Build the runner image before testing its volume contract")
        labels = json.loads(image.stdout)
        self.assertEqual(labels.get("org.mazowian.runner.persistent-contract"), "1")

        volume = f"mazowian-runner-state-test-{uuid.uuid4().hex}"
        created = subprocess.run(
            [docker, "volume", "create", volume],
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(created.returncode, 0, created.stderr)
        try:
            result = subprocess.run(
                [
                    docker,
                    "run",
                    "--rm",
                    "--network",
                    "none",
                    "--user",
                    "10001:10001",
                    "--mount",
                    f"type=volume,source={volume},target=/runner-state",
                    "--entrypoint",
                    "/bin/bash",
                    run_local.RUNNER_IMAGE,
                    "-euc",
                    'test "$(stat -c %u:%g /runner-state)" = "10001:10001" '
                    '&& test "$(stat -c %a /runner-state)" = "700" '
                    '&& test -w /runner-state '
                    '&& touch /runner-state/.volume-write-test',
                ],
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
        finally:
            removed = subprocess.run(
                [docker, "volume", "rm", volume],
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertEqual(removed.returncode, 0, removed.stderr)

    def test_docker_cli_ignores_remote_context_environment(self):
        fake_result = subprocess.CompletedProcess([], 0, stdout="", stderr="")
        with (
            mock.patch.dict(os.environ, {
                "DOCKER_CONTEXT": "untrusted-remote",
                "DOCKER_HOST": "tcp://example.invalid:2375",
                "DOCKER_TLS_VERIFY": "1",
                "DOCKER_CERT_PATH": "/tmp/certs",
            }),
            mock.patch.object(run_local.subprocess, "run", return_value=fake_result) as run,
        ):
            run_local.docker_call(["docker", "--host", run_local.DOCKER_HOST, "info"])

        env = run.call_args.kwargs["env"]
        for key in ("DOCKER_CONTEXT", "DOCKER_HOST", "DOCKER_TLS_VERIFY", "DOCKER_CERT_PATH"):
            self.assertNotIn(key, env)


class EntrypointTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.persistent_temp = tempfile.TemporaryDirectory(dir=Path.home())
        self.addCleanup(self.persistent_temp.cleanup)
        self.persistent_root = Path(self.persistent_temp.name)
        self.source = self.root / "runner-source"
        self.source.mkdir()
        (self.source / "runner-image-version").write_text("image-one", encoding="utf-8")
        self.runtime = self.root / "runner-runtime"
        self.work = self.root / "work"
        self.work.mkdir()
        self.entrypoint = self.root / "runner-entrypoint.sh"
        self.entrypoint.write_bytes(
            (HERE / "runner-entrypoint.sh").read_bytes().replace(b"\r\n", b"\n")
        )
        self.secret_dir = self.root / "secrets"
        self.secret_dir.mkdir(mode=0o700)
        self.token = self.secret_dir / run_local.TOKEN_FILE_NAME
        self.token.write_text("synthetic-one-time-token\n", encoding="utf-8")
        self.token.chmod(0o600)
        self.capture = self.root / "config-args"
        self.config_calls = self.root / "config-calls"
        self.run_calls = self.root / "run-calls"

        config = self.source / "config.sh"
        config.write_text(
            '#!/usr/bin/env bash\n'
            'if [[ -e "$TEST_TOKEN_PATH" ]]; then echo "token copy remains" >&2; exit 1; fi\n'
            'if [[ -n "${RUNNER_WINDOWS_TOKEN_DIRECTORY:-}" && '
            '-e "$RUNNER_WINDOWS_TOKEN_DIRECTORY/runner-registration-token" ]]; '
            'then echo "Windows copy remains" >&2; exit 1; fi\n'
            'printf "config\\n" >> "$CONFIG_CALLS_FILE"\n'
            'if [[ "${RUNNER_MODE:-ephemeral}" == persistent ]]; then\n'
            '  printf "{}\\n" > .runner\n'
            '  printf "synthetic-runner-credential\\n" > .credentials\n'
            '  printf "synthetic-rsa-parameters\\n" > .credentials_rsaparams\n'
            'fi\n'
            'printf "%s\\n" "$@" > "$CONFIG_ARGS_FILE"\n',
            encoding="utf-8",
        )
        config.chmod(0o755)
        run = self.source / "run.sh"
        run.write_text(
            "#!/usr/bin/env bash\n"
            'if [[ -e "$TEST_TOKEN_PATH" ]]; then echo "token copy remains" >&2; exit 1; fi\n'
            'if [[ -n "${RUNNER_WINDOWS_TOKEN_DIRECTORY:-}" && '
            '-e "$RUNNER_WINDOWS_TOKEN_DIRECTORY/runner-registration-token" ]]; '
            'then echo "Windows copy remains" >&2; exit 1; fi\n'
            'printf "run\\n" >> "$RUN_CALLS_FILE"\n'
            "printf 'synthetic runner started\\n'\n",
            encoding="utf-8",
        )
        run.chmod(0o755)

    def invoke(
        self,
        repository_url=run_local.PRIVATE_RELEASE_REPOSITORY,
        include_work_dir=True,
        windows_source=None,
        runner_mode="ephemeral",
        runtime_dir=None,
        include_runtime_dir=True,
    ):
        env = os.environ.copy()
        env.update({
            "RUNNER_REPOSITORY_URL": repository_url,
            "RUNNER_NAME": "local-release-test",
            "RUNNER_MODE": runner_mode,
            "RUNNER_APP_SOURCE": str(self.source),
            "RUNNER_RUNTIME_DIR": str(runtime_dir or self.runtime),
            "RUNNER_SECRET_DIRECTORY": str(self.token.parent),
            "TEST_TOKEN_PATH": str(self.token),
            "CONFIG_ARGS_FILE": str(self.capture),
            "CONFIG_CALLS_FILE": str(self.config_calls),
            "RUN_CALLS_FILE": str(self.run_calls),
        })
        if not include_runtime_dir:
            env.pop("RUNNER_RUNTIME_DIR", None)
        if include_work_dir:
            env["RUNNER_WORK_DIR"] = str(self.work)
        else:
            env.pop("RUNNER_WORK_DIR", None)
        if windows_source is not None:
            env["RUNNER_WINDOWS_TOKEN_DIRECTORY"] = str(windows_source)
        return subprocess.run(
            ["bash", str(self.entrypoint)],
            env=env,
            check=False,
            capture_output=True,
            text=True,
        )

    def test_entrypoint_configures_one_ephemeral_runner_without_logging_token(self):
        result = self.invoke()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("synthetic runner started", result.stdout)
        self.assertNotIn("synthetic-one-time-token", result.stdout + result.stderr)

        args = self.capture.read_text(encoding="utf-8").splitlines()
        self.assertFalse(self.token.exists())
        self.assertEqual(args[args.index("--url") + 1], run_local.PRIVATE_RELEASE_REPOSITORY)
        self.assertEqual(args[args.index("--token") + 1], "synthetic-one-time-token")
        self.assertIn("--ephemeral", args)
        self.assertIn("--disableupdate", args)
        self.assertEqual(args[args.index("--labels") + 1], "mazowian-release")

    def test_persistent_runner_reuses_registration_state_after_restart(self):
        state_dir = self.persistent_root / "persistent-state"
        state_dir.mkdir()

        first = self.invoke(runner_mode="persistent", runtime_dir=state_dir)
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertFalse(self.token.exists())
        self.assertTrue((state_dir / ".runner").is_file())
        self.assertTrue((state_dir / ".credentials").is_file())
        self.assertTrue((state_dir / ".credentials_rsaparams").is_file())
        self.assertEqual(state_dir.stat().st_mode & 0o777, 0o700)
        self.assertEqual((state_dir / ".credentials").stat().st_mode & 0o777, 0o600)
        self.assertEqual((state_dir / ".credentials_rsaparams").stat().st_mode & 0o777, 0o600)
        self.assertEqual(
            (state_dir / "runner-image-version").read_text(encoding="utf-8"),
            "image-one",
        )
        first_args = self.capture.read_text(encoding="utf-8").splitlines()
        self.assertNotIn("--ephemeral", first_args)
        self.assertIn("--disableupdate", first_args)
        self.assertNotIn(
            "synthetic-one-time-token",
            first.stdout + first.stderr,
        )

        (self.source / "runner-image-version").write_text("image-two", encoding="utf-8")
        restarted = self.invoke(
            runner_mode="persistent",
            runtime_dir=state_dir,
        )
        self.assertEqual(restarted.returncode, 0, restarted.stderr)
        self.assertEqual(
            (state_dir / "runner-image-version").read_text(encoding="utf-8"),
            "image-two",
        )
        self.assertEqual(self.config_calls.read_text(encoding="utf-8").splitlines(), ["config"])
        self.assertEqual(self.run_calls.read_text(encoding="utf-8").splitlines(), ["run", "run"])
        self.assertFalse(self.token.exists())
        self.assertNotIn(
            "synthetic-one-time-token",
            restarted.stdout + restarted.stderr,
        )

    def test_persistent_runner_rejects_symlinked_private_key(self):
        state_dir = self.persistent_root / "persistent-state"
        state_dir.mkdir()
        (state_dir / ".runner").write_text("{}", encoding="utf-8")
        (state_dir / ".credentials").write_text("synthetic", encoding="utf-8")
        (state_dir / ".credentials_rsaparams").symlink_to(self.capture)
        result = self.invoke(runner_mode="persistent", runtime_dir=state_dir)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("persistent runner state is incomplete or invalid", result.stderr)
        self.assertFalse(self.run_calls.exists())

    def test_persistent_runner_rejects_missing_rsa_parameters(self):
        state_dir = self.persistent_root / "persistent-state"
        state_dir.mkdir()
        (state_dir / ".runner").write_text("{}", encoding="utf-8")
        (state_dir / ".credentials").write_text("synthetic", encoding="utf-8")
        result = self.invoke(runner_mode="persistent", runtime_dir=state_dir)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("persistent runner state is incomplete", result.stderr)
        self.assertFalse(self.run_calls.exists())

    def test_persistent_runner_consumes_windows_token_mount_before_config(self):
        state_dir = self.persistent_root / "persistent-state"
        state_dir.mkdir()
        windows_source = self.root / "windows-secrets"
        windows_source.mkdir()
        windows_token = windows_source / run_local.TOKEN_FILE_NAME
        self.token.rename(windows_token)
        windows_token.chmod(0o777)
        self.secret_dir.rmdir()

        result = self.invoke(
            windows_source=windows_source,
            runner_mode="persistent",
            runtime_dir=state_dir,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(windows_token.exists())
        self.assertTrue((state_dir / ".credentials").is_file())
        args = self.capture.read_text(encoding="utf-8").splitlines()
        self.assertNotIn("--ephemeral", args)
        self.assertNotIn(
            "synthetic-one-time-token",
            result.stdout + result.stderr,
        )

    def test_persistent_runner_requires_an_explicit_state_directory(self):
        result = self.invoke(
            runner_mode="persistent",
            include_runtime_dir=False,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("persistent mode requires RUNNER_RUNTIME_DIR", result.stderr)
        self.assertFalse(self.capture.exists())

        tmpfs_result = self.invoke(
            runner_mode="persistent",
            runtime_dir=Path("/tmp/runner-state"),
        )
        self.assertNotEqual(tmpfs_result.returncode, 0)
        self.assertIn("outside /run and /tmp", tmpfs_result.stderr)
        self.assertFalse(self.capture.exists())

    def test_runner_rejects_unknown_mode_before_registration(self):
        result = self.invoke(runner_mode="always")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("RUNNER_MODE must be ephemeral or persistent", result.stderr)
        self.assertFalse(self.capture.exists())

    def test_persistent_runner_rejects_partial_registration_state(self):
        state_dir = self.persistent_root / "partial-state"
        state_dir.mkdir()
        (state_dir / ".runner").write_text("{}", encoding="utf-8")

        result = self.invoke(
            runner_mode="persistent",
            runtime_dir=state_dir,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("persistent runner state is incomplete", result.stderr)
        self.assertFalse(self.capture.exists())

    def test_entrypoint_removes_token_copy_before_config_failure(self):
        config = self.source / "config.sh"
        config.write_text(
            "#!/usr/bin/env bash\n"
            '[[ ! -e "$TEST_TOKEN_PATH" ]] || exit 21\n'
            "exit 22\n",
            encoding="utf-8",
        )
        config.chmod(0o755)
        result = self.invoke()
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.token.exists())
        self.assertNotIn("synthetic-one-time-token", result.stdout + result.stderr)

    def test_registration_token_rejects_carriage_return(self):
        self.token.write_bytes(b"synthetic-one-time-token\r\n")
        result = self.invoke()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("one non-empty line", result.stderr)
        self.assertFalse(self.capture.exists())
        self.assertFalse(self.token.exists())
        self.assertNotIn("synthetic-one-time-token", result.stdout + result.stderr)

    def test_windows_token_copy_is_removed_before_configuration(self):
        windows_source = self.root / "windows-secrets"
        windows_source.mkdir()
        windows_token = windows_source / run_local.TOKEN_FILE_NAME
        self.token.rename(windows_token)
        windows_token.chmod(0o777)
        self.secret_dir.rmdir()

        result = self.invoke(windows_source=windows_source)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(windows_token.exists())
        self.assertFalse(self.token.exists())
        args = self.capture.read_text(encoding="utf-8").splitlines()
        self.assertEqual(args[args.index("--token") + 1], "synthetic-one-time-token")
        self.assertNotIn("synthetic-one-time-token", result.stdout + result.stderr)

    def test_windows_token_copy_is_removed_if_private_directory_creation_fails(self):
        windows_source = self.root / "windows-secrets"
        windows_source.mkdir()
        windows_token = windows_source / run_local.TOKEN_FILE_NAME
        self.token.rename(windows_token)

        result = self.invoke(windows_source=windows_source)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(windows_token.exists())
        self.assertFalse(self.capture.exists())

    def test_entrypoint_rejects_non_release_repository_before_registration(self):
        result = self.invoke("https://github.com/okulewicz/mazowian-highschool-search")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.capture.exists())
        self.assertNotIn("synthetic-one-time-token", result.stdout + result.stderr)
        self.assertFalse(self.token.exists())

    def test_entrypoint_rejects_missing_work_directory_without_shell_error(self):
        result = self.invoke(include_work_dir=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("RUNNER_WORK_DIR", result.stderr)
        self.assertFalse(self.capture.exists())
        self.assertFalse(self.token.exists())

    def test_image_metadata_does_not_link_private_package_to_public_source(self):
        dockerfile = (HERE / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn("org.opencontainers.image.revision", dockerfile)
        self.assertNotIn("org.opencontainers.image.source", dockerfile)
        self.assertIn(
            "https://github.com/okulewicz/mazowian-highschool-search-release",
            dockerfile,
        )
        self.assertNotIn("RUNNER_TOKEN=", dockerfile)
        self.assertIn('org.mazowian.runner.persistent-contract="1"', dockerfile)
        self.assertIn(
            "COPY --from=docker-cli /usr/local/libexec/docker/cli-plugins/docker-compose",
            dockerfile,
        )
        self.assertIn(
            '&& test "$(docker compose version --short)" = "5.1.4"',
            dockerfile,
        )
        self.assertIn("python3=3.12.3-0ubuntu2.1", dockerfile)
        self.assertIn(
            'RUN test "$(python3 --version)" = "Python 3.12.3"',
            dockerfile,
        )
        self.assertIn("mkdir -p /runner-state", dockerfile)
        self.assertIn("chmod 0700 /runner-state", dockerfile)
        self.assertIn("chown 10001:10001 /runner-state", dockerfile)

    def test_runner_image_uses_archive_mirror_for_noble_security(self):
        dockerfile = (HERE / "Dockerfile").read_text(encoding="utf-8")
        source_rewrite = (
            "sed -i 's|http://security.ubuntu.com/ubuntu/|"
            "http://archive.ubuntu.com/ubuntu/|'"
        )
        self.assertIn(source_rewrite, dockerfile)
        self.assertIn("/etc/apt/sources.list.d/ubuntu.sources", dockerfile)
        self.assertLess(
            dockerfile.index(source_rewrite),
            dockerfile.index("apt-get update"),
        )


if __name__ == "__main__":
    unittest.main()
