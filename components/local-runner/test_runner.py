import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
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

        link = self.root / "token-link"
        link.symlink_to(self.token_file)
        with self.assertRaisesRegex(run_local.RunnerLaunchError, "non-symlink"):
            run_local.validate_token_file(link)

    def test_runner_container_is_ephemeral_and_secret_is_file_mounted(self):
        work_dir = self.root / "work"
        work_dir.mkdir()
        args = run_local.build_container_args(
            "sha256:" + "a" * 64,
            self.token_file,
            work_dir,
            socket_gid=998,
            uid=1000,
            gid=1000,
            name="local-release-test",
        )

        self.assertIn("--rm", args)
        self.assertIn("--read-only", args)
        self.assertIn("--cap-drop=ALL", args)
        self.assertEqual(args[args.index("--name") + 1], run_local.CONTAINER_NAME)
        self.assertIn("--group-add", args)
        self.assertEqual(args[args.index("--group-add") + 1], "998")
        self.assertIn(
            f"type=bind,source={run_local.DOCKER_SOCKET},target={run_local.DOCKER_SOCKET}",
            args,
        )
        self.assertIn(
            f"type=bind,source={self.token_file},target={run_local.TOKEN_TARGET},readonly",
            args,
        )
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
            mock.patch.object(run_local.tempfile, "mkdtemp", return_value=str(self.root / "work")),
        ):
            work_dir = self.root / "work"
            work_dir.mkdir()
            self.assertEqual(run_local.run_runner(self.token_file), 0)

        self.assertEqual(len(calls), 1)
        command = calls[0]
        self.assertEqual(command[-1], image_id)
        self.assertIn("--rm", command)
        self.assertFalse(work_dir.exists())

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
        self.source = self.root / "runner-source"
        self.source.mkdir()
        self.runtime = self.root / "runner-runtime"
        self.work = self.root / "work"
        self.work.mkdir()
        self.entrypoint = self.root / "runner-entrypoint.sh"
        self.entrypoint.write_bytes(
            (HERE / "runner-entrypoint.sh").read_bytes().replace(b"\r\n", b"\n")
        )
        self.token = self.root / "token"
        self.token.write_text("synthetic-one-time-token\n", encoding="utf-8")
        self.token.chmod(0o600)
        self.capture = self.root / "config-args"

        config = self.source / "config.sh"
        config.write_text(
            '#!/usr/bin/env bash\nprintf "%s\\n" "$@" > "$CONFIG_ARGS_FILE"\n',
            encoding="utf-8",
        )
        config.chmod(0o755)
        run = self.source / "run.sh"
        run.write_text("#!/usr/bin/env bash\nprintf 'synthetic runner started\\n'\n", encoding="utf-8")
        run.chmod(0o755)

    def invoke(
        self,
        repository_url=run_local.PRIVATE_RELEASE_REPOSITORY,
        include_work_dir=True,
    ):
        env = os.environ.copy()
        env.update({
            "RUNNER_REPOSITORY_URL": repository_url,
            "RUNNER_NAME": "local-release-test",
            "RUNNER_APP_SOURCE": str(self.source),
            "RUNNER_RUNTIME_DIR": str(self.runtime),
            "RUNNER_TOKEN_FILE": str(self.token),
            "CONFIG_ARGS_FILE": str(self.capture),
        })
        if include_work_dir:
            env["RUNNER_WORK_DIR"] = str(self.work)
        else:
            env.pop("RUNNER_WORK_DIR", None)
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
        self.assertEqual(args[args.index("--url") + 1], run_local.PRIVATE_RELEASE_REPOSITORY)
        self.assertEqual(args[args.index("--token") + 1], "synthetic-one-time-token")
        self.assertIn("--ephemeral", args)
        self.assertIn("--disableupdate", args)
        self.assertEqual(args[args.index("--labels") + 1], "local-docker-release")

    def test_entrypoint_rejects_non_release_repository_before_registration(self):
        result = self.invoke("https://github.com/okulewicz/mazowian-highschool-search")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.capture.exists())
        self.assertNotIn("synthetic-one-time-token", result.stdout + result.stderr)

    def test_entrypoint_rejects_missing_work_directory_without_shell_error(self):
        result = self.invoke(include_work_dir=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("RUNNER_WORK_DIR", result.stderr)
        self.assertFalse(self.capture.exists())

    def test_image_metadata_does_not_link_private_package_to_public_source(self):
        dockerfile = (HERE / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn("org.opencontainers.image.revision", dockerfile)
        self.assertNotIn("org.opencontainers.image.source", dockerfile)
        self.assertIn(
            "https://github.com/okulewicz/mazowian-highschool-search-release",
            dockerfile,
        )
        self.assertNotIn("RUNNER_TOKEN=", dockerfile)


if __name__ == "__main__":
    unittest.main()
