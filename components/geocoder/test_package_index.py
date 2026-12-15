from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import unittest
from unittest import mock

import build_index as bi
import package_index as pi


REVISION = "1" * 40
PBF = b"synthetic mazowieckie osm snapshot"
PBF_SHA = hashlib.sha256(PBF).hexdigest()
BASE_IMAGE_ID = "sha256:" + "a" * 64


def write_fixture(root):
    root = Path(root)
    transport = root / "transport" / "current"
    transport.mkdir(parents=True)
    pbf = transport / "mazowieckie.osm.pbf"
    pbf.write_bytes(PBF)
    source = {
        "id": "geofabrik-mazowieckie",
        "kind": "osm",
        "source_url": "https://download.geofabrik.de/europe/poland/mazowieckie-latest.osm.pbf",
        "final_url": "https://download.geofabrik.de/europe/poland/mazowieckie/mazowieckie-261211.osm.pbf",
        "retrieved_at": "2026-12-12T19:04:54+00:00",
        "size_bytes": len(PBF),
        "sha256": PBF_SHA,
        "coverage": "Mazowieckie",
        "license": bi.LICENSE,
        "attribution": "© OpenStreetMap contributors; Geofabrik GmbH",
    }
    snapshot_id = "a" * 32
    (transport / "manifest.json").write_text(json.dumps({
        "schema_version": 1,
        "snapshot_id": snapshot_id,
        "sources": [source],
    }))

    version = bi.build_id(PBF_SHA)
    version_dir = root / "geocoder" / "versions" / version
    index = version_dir / "photon_data" / "nodes" / "0"
    index.mkdir(parents=True)
    (index / "index").write_text("synthetic photon index")
    digest, files, size = bi.tree_digest(version_dir / "photon_data")
    manifest = {
        "schema_version": 1,
        "version": version,
        "generated_at": "2026-12-13T01:50:54+00:00",
        "snapshot_id": snapshot_id,
        "source": {
            key: source[key]
            for key in ("id", "source_url", "final_url", "retrieved_at",
                        "sha256", "size_bytes", "coverage", "license")
        },
        "edition": "261211",
        "coverage": "Mazowieckie (Geofabrik extract), same snapshot as the map tiles",
        "license": bi.LICENSE,
        "attribution": bi.ATTRIBUTION,
        "photon_version": bi.PHOTON_VERSION,
        "photon_jar_sha256": bi.PHOTON_JAR_SHA256,
        "nominatim_image": bi.NOMINATIM_IMAGE,
        "languages": bi.LANGUAGES.split(","),
        "index_sha256": digest,
        "index_files": files,
        "index_bytes": size,
        "smoke": {"query": "Warszawa", "features": 1},
    }
    (version_dir / "manifest.json").write_text(json.dumps(manifest))
    (root / "geocoder" / "current").symlink_to(
        Path("versions") / version, target_is_directory=True
    )
    return root, version_dir, manifest


class FakeDocker:
    def __init__(self, features=1, existing=()):
        self.features = features
        self.existing = set(existing)
        self.calls = []
        self.context_files = None
        self.context_manifest = None
        self.staging_image = None
        self.bundle_labels = None
        self.extra_labels = {}
        self.locks = {}
        self.lock_guard = threading.Lock()
        self.output_appears_after_build = False
        self.fail_lock_removal = False
        self.base_image_id = BASE_IMAGE_ID

    def __call__(self, command, **kwargs):
        self.calls.append(command)
        args = command[1:]
        stdout = ""
        stderr = ""
        returncode = 0
        if args[:2] == ["image", "inspect"]:
            image = args[-1]
            if image == "mazowian-highschool-geocoder:runtime-test":
                stdout = self.base_image_id
            elif image == BASE_IMAGE_ID:
                config = {
                    "Entrypoint": ["/opt/photon/serve.sh"],
                    "ExposedPorts": {"2322/tcp": {}},
                    "User": "ubuntu",
                    "Labels": {"org.opencontainers.image.revision": REVISION},
                }
                stdout = json.dumps(config)
            elif image in self.existing:
                stdout = "sha256:existing"
            elif image == self.staging_image and self.bundle_labels is not None:
                config = {
                    "Entrypoint": ["/opt/photon/serve.sh"],
                    "ExposedPorts": {"2322/tcp": {}},
                    "User": "ubuntu",
                    "Labels": self.bundle_labels,
                }
                stdout = json.dumps(config)
            else:
                returncode = 1
                stderr = f"No such image: {image}"
        elif args[0] == "build":
            self.build_env = kwargs.get("env")
            self.staging_image = args[args.index("--tag") + 1]
            build_args = [
                args[index + 1] for index, value in enumerate(args[:-1])
                if value == "--build-arg"
            ]
            values = dict(item.split("=", 1) for item in build_args)
            self.bundle_labels = {
                "org.opencontainers.image.revision": values["GEOCODER_REVISION"],
                "org.mazowian.source_repository": "https://github.com/okulewicz/mazowian-highschool-search",
                "org.mazowian.geocoder.index.version": values["GEOCODER_INDEX_VERSION"],
                "org.mazowian.geocoder.snapshot.id": values["GEOCODER_SNAPSHOT_ID"],
                "org.mazowian.geocoder.index.sha256": values["GEOCODER_INDEX_SHA256"],
            }
            self.bundle_labels.update(self.extra_labels)
            context = Path(args[-1])
            self.context_files = {
                path.relative_to(context).as_posix()
                for path in context.rglob("*")
            }
            self.context_manifest = (context / "manifest.json").read_bytes()
            if self.output_appears_after_build:
                self.existing.add("mazowian-highschool-geocoder:bundle-test")
        elif args[0] == "create":
            name = args[args.index("--name") + 1]
            with self.lock_guard:
                if name in self.locks:
                    returncode = 1
                    stderr = f"Conflict: container name {name} is already in use"
                else:
                    stdout = hashlib.sha256(name.encode()).hexdigest()
                    self.locks[name] = stdout
        elif args[0] == "rm" and len(args) == 2:
            with self.lock_guard:
                owned = [name for name, value in self.locks.items() if value == args[1]]
                if self.fail_lock_removal:
                    returncode = 1
                    stderr = "daemon refused to remove lock"
                elif not owned:
                    returncode = 1
                    stderr = "No such container"
                else:
                    del self.locks[owned[0]]
        elif args[0] == "run":
            pass
        elif args[0] == "inspect":
            stdout = "true\n"
        elif args[0] == "exec":
            if args[-1] == "/status":
                stdout = "HTTP/1.0 200 OK\nContent-Type: text/plain\n\nOK"
            else:
                body = {"features": [{"properties": {"name": "Warszawa"}}]
                        * self.features}
                stdout = "HTTP/1.0 200 OK\nContent-Type: application/json\n\n"
                stdout += json.dumps(body)

        return subprocess.CompletedProcess(
            command, returncode, stdout=stdout, stderr=stderr
        )


class PackageIndexTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root, self.version_dir, self.manifest = write_fixture(self.temp.name)
        self.docker = FakeDocker()
        self.patcher = mock.patch.object(pi.subprocess, "run", self.docker)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)

    def package(self, **kwargs):
        return pi.run_package(
            self.root, "mazowian-highschool-geocoder:runtime-test",
            "mazowian-highschool-geocoder:bundle-test",
            REVISION, dockerfile=Path(pi.__file__).with_name("Dockerfile.indexed"),
            **kwargs,
        )

    def test_packages_only_verified_index_and_smoke_tests_before_tagging(self):
        before = bi.sha256_file(self.root / "transport" / "current" / "mazowieckie.osm.pbf")
        report = self.package()

        self.assertEqual(report["snapshot_id"], "a" * 32)
        self.assertEqual(report["index_sha256"], self.manifest["index_sha256"])
        self.assertEqual(report["smoke"]["query"], "Warszawa")
        self.assertIn("photon_data/nodes/0/index", self.docker.context_files)
        self.assertEqual(
            self.docker.context_files,
            {"ODbL-NOTICE.txt", "manifest.json", "photon_data",
             "photon_data/nodes", "photon_data/nodes/0",
             "photon_data/nodes/0/index"},
        )
        self.assertFalse(any("mazowieckie.osm.pbf" in path
                             for path in self.docker.context_files))
        build = next(call for call in self.docker.calls if call[1:2] == ["build"])
        self.assertIn("--pull=false", build)
        self.assertIn("--network=none", build)
        self.assertIn(f"GEOCODER_BASE_IMAGE={BASE_IMAGE_ID}", build)
        self.assertEqual(self.docker.build_env["DOCKER_BUILDKIT"], "0")
        self.assertTrue(any(
            call[1:3] == ["image", "inspect"]
            and call[-1] == BASE_IMAGE_ID and "{{json .Config}}" in call
            for call in self.docker.calls
        ))
        self.assertTrue(any(call[1:3] == ["image", "tag"] for call in self.docker.calls))
        self.assertFalse(any(call[1:2] == ["push"] for call in self.docker.calls))
        self.assertEqual(
            before,
            bi.sha256_file(self.root / "transport" / "current" / "mazowieckie.osm.pbf"),
        )

    def test_rejects_corrupted_index_before_running_docker(self):
        index_file = self.version_dir / "photon_data" / "nodes" / "0" / "index"
        index_file.write_text("tampered")

        with self.assertRaisesRegex(pi.PackageError, "does not match manifest"):
            self.package()

        self.assertEqual(self.docker.calls, [])

    def test_refreshed_snapshot_keeps_original_index_provenance(self):
        transport = self.root / "transport" / "current" / "manifest.json"
        refreshed = json.loads(transport.read_text())
        refreshed["snapshot_id"] = "b" * 32
        refreshed["sources"][0]["retrieved_at"] = "2026-12-15T12:30:00+00:00"
        refreshed["sources"][0]["final_url"] = (
            "https://download.geofabrik.de/europe/poland/mazowieckie/"
            "mazowieckie-261214.osm.pbf"
        )
        transport.write_text(json.dumps(refreshed))
        original = (self.version_dir / "manifest.json").read_bytes()

        report = self.package()

        self.assertEqual(report["snapshot_id"], "a" * 32)
        self.assertEqual((self.version_dir / "manifest.json").read_bytes(), original)
        self.assertEqual(self.docker.context_manifest, original)
        self.assertEqual(json.loads(original)["source"]["retrieved_at"],
                         "2026-12-12T19:04:54+00:00")

    def test_rejects_source_checksum_mismatch_before_running_docker(self):
        pbf = self.root / "transport" / "current" / "mazowieckie.osm.pbf"
        pbf.write_bytes(b"X" + PBF[1:])

        with self.assertRaisesRegex(pi.PackageError, "checksum does not match"):
            self.package()

        self.assertEqual(self.docker.calls, [])

    def test_rejects_different_valid_transport_pbf(self):
        transport = self.root / "transport" / "current"
        changed = b"X" + PBF[1:]
        (transport / "mazowieckie.osm.pbf").write_bytes(changed)
        path = transport / "manifest.json"
        manifest = json.loads(path.read_text())
        manifest["sources"][0]["sha256"] = hashlib.sha256(changed).hexdigest()
        path.write_text(json.dumps(manifest))

        with self.assertRaisesRegex(pi.PackageError, "provenance differs.*sha256"):
            self.package()

        self.assertEqual(self.docker.calls, [])

    def test_rejects_transport_symlink_outside_data_volume(self):
        current = self.root / "transport" / "current"
        current.rename(self.root / "transport" / "snapshot")
        current.symlink_to(self.root.parent, target_is_directory=True)

        with self.assertRaisesRegex(pi.PackageError, "outside the data volume"):
            self.package()

        self.assertEqual(self.docker.calls, [])

    def test_rejects_transport_root_symlink_outside_data_volume(self):
        with tempfile.TemporaryDirectory() as external:
            transport = self.root / "transport"
            outside = Path(external) / "transport"
            shutil.move(str(transport), str(outside))
            transport.symlink_to(outside, target_is_directory=True)

            with self.assertRaisesRegex(pi.PackageError, "outside the data volume"):
                self.package()

        self.assertEqual(self.docker.calls, [])

    def test_refuses_existing_output_image(self):
        self.docker.existing.add("mazowian-highschool-geocoder:bundle-test")

        with self.assertRaisesRegex(pi.PackageError, "refusing to overwrite"):
            self.package()

        self.assertFalse(any(call[1:2] == ["build"] for call in self.docker.calls))
        self.assertFalse(any(call[1:3] == ["image", "tag"] for call in self.docker.calls))

    def test_rejects_malformed_base_image_id(self):
        self.docker.base_image_id = "sha256:not-a-full-image-id"

        with self.assertRaisesRegex(pi.PackageError, "full immutable base image ID"):
            self.package()

        self.assertFalse(any(call[1:2] == ["build"] for call in self.docker.calls))

    def test_failed_image_smoke_never_assigns_output_tag(self):
        self.docker.features = 0

        with self.assertRaisesRegex(pi.PackageError, "returned no results"):
            self.package()

        self.assertFalse(any(call[1:3] == ["image", "tag"] for call in self.docker.calls))

    def test_refuses_source_label_that_could_link_a_public_repository(self):
        self.docker.extra_labels["org.opencontainers.image.source"] = (
            "https://github.com/okulewicz/mazowian-highschool-search"
        )

        with self.assertRaisesRegex(pi.PackageError, "must not link"):
            self.package()

        self.assertFalse(any(call[1:3] == ["image", "tag"] for call in self.docker.calls))

    def test_rechecks_output_after_build_before_tagging(self):
        self.docker.output_appears_after_build = True

        with self.assertRaisesRegex(pi.PackageError, "refusing to overwrite"):
            self.package()

        self.assertFalse(any(call[1:3] == ["image", "tag"] for call in self.docker.calls))
        self.assertEqual(self.docker.locks, {})
        self.assertTrue(any(call[1:3] == ["image", "rm"] for call in self.docker.calls))

    def test_competing_packagers_do_not_remove_another_lock(self):
        image = "mazowian-highschool-geocoder:bundle-test"
        base = "mazowian-highschool-geocoder:runtime-test"
        acquired = threading.Event()
        release = threading.Event()

        def holder():
            with pi.output_tag_lock(image, base):
                acquired.set()
                if not release.wait(5):
                    raise TimeoutError("test failed to release lock")

        with ThreadPoolExecutor(max_workers=1) as pool:
            task = pool.submit(holder)
            try:
                self.assertTrue(acquired.wait(5))
                with self.assertRaisesRegex(pi.PackageError, "Conflict"):
                    self.package()
                self.assertEqual(len(self.docker.locks), 1)
                self.assertFalse(any(call[1:2] == ["rm"] and len(call) == 3
                                     for call in self.docker.calls))
                self.assertFalse(any(call[1:3] == ["image", "tag"]
                                     for call in self.docker.calls))
            finally:
                release.set()
            task.result(timeout=5)

        self.assertEqual(self.docker.locks, {})
        self.assertEqual(sum(call[1:2] == ["rm"] and len(call) == 3
                             for call in self.docker.calls), 1)

    def test_owned_lock_removed_after_failure(self):
        with self.assertRaisesRegex(RuntimeError, "failure"):
            with pi.output_tag_lock("mazowian-highschool-geocoder:bundle-test",
                                    "mazowian-highschool-geocoder:runtime-test"):
                raise RuntimeError("failure")
        self.assertEqual(self.docker.locks, {})

    def test_lock_cleanup_failure_reports_original_error_and_cleanup_error(self):
        self.docker.fail_lock_removal = True
        with self.assertRaisesRegex(pi.PackageError, "original failure; lock cleanup failed"):
            with pi.output_tag_lock("mazowian-highschool-geocoder:bundle-test",
                                    "mazowian-highschool-geocoder:runtime-test"):
                raise RuntimeError("original failure")
        self.assertEqual(len(self.docker.locks), 1)


if __name__ == "__main__":
    unittest.main()
