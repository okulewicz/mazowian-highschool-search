"""Verify the Linux wrapper forwards image overrides without starting Docker."""

import os
from pathlib import Path
import re
import subprocess
import unittest


HERE = Path(__file__).resolve().parent


class LinuxWrapperTests(unittest.TestCase):
    def run_wrapper(self, overrides=None, snapshot=None):
        env = os.environ.copy()
        for key in ("FRONTEND_IMAGE", "E2E_IMAGE", "UPDATE_IMAGE"):
            env.pop(key, None)
        env.update(overrides or {})
        env["BASH_ENV"] = str(HERE / "mock-docker.sh")
        command = ["bash", str(HERE / "run.sh")]
        if snapshot:
            command.append(snapshot)
        result = subprocess.run(command, env=env, capture_output=True, text=True, check=True)
        return [re.findall(r"<([^>]*)>", line) for line in result.stderr.splitlines()]

    def assert_images(self, commands, frontend, e2e, update, scripts):
        runs = [args for args in commands if args[0] == "run"]
        self.assertEqual([args[-1] for args in runs], scripts)
        for args in runs:
            for variable in (f"FRONTEND_IMAGE={frontend}", f"E2E_IMAGE={e2e}"):
                self.assertIn(variable, args)
                self.assertEqual(args[args.index(variable) - 1], "-e")
            self.assertEqual(args[-2], update)

    def test_default_images_for_synthetic_fixture(self):
        self.assert_images(
            self.run_wrapper(),
            "mazowian-highschool-local-frontend:latest",
            "mazowian-highschool-local-e2e:latest",
            "mazowian-highschool-local-update:latest",
            ["/tests/fixture.py", "/tests/run.py", "/tests/otp_reuse.py"],
        )

    def test_custom_images_for_synthetic_and_cached_fixture(self):
        overrides = {
            "FRONTEND_IMAGE": "test-frontend:unique",
            "E2E_IMAGE": "test-e2e:unique",
            "UPDATE_IMAGE": "test-update:unique",
        }
        for snapshot, scripts in (
            (None, ["/tests/fixture.py", "/tests/run.py", "/tests/otp_reuse.py"]),
            ("a" * 32, ["/tests/cached.py"]),
        ):
            with self.subTest(snapshot=snapshot):
                self.assert_images(
                    self.run_wrapper(overrides, snapshot),
                    overrides["FRONTEND_IMAGE"], overrides["E2E_IMAGE"],
                    overrides["UPDATE_IMAGE"], scripts,
                )


if __name__ == "__main__":
    unittest.main()
