import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock

import build_index as bi
import package_index as pi


REVISION = "1" * 40
PBF = b"synthetic mazowieckie osm snapshot"
PBF_SHA = hashlib.sha256(PBF).hexdigest()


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
        self.staging_image = None
        self.bundle_labels = None

    def __call__(self, command, **kwargs):
        self.calls.append(command)
        args = command[1:]
        stdout = ""
        stderr = ""
        returncode = 0
        if args[:2] == ["image", "inspect"]:
            image = args[-1]
            if image == "mazowian-highschool-geocoder:runtime-test":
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
            self.staging_image = args[args.index("--tag") + 1]
            build_args = [
                args[index + 1] for index, value in enumerate(args[:-1])
                if value == "--build-arg"
            ]
            values = dict(item.split("=", 1) for item in build_args)
            self.bundle_labels = {
                "org.opencontainers.image.revision": values["GEOCODER_REVISION"],
                "org.mazowian.geocoder.index.version": values["GEOCODER_INDEX_VERSION"],
                "org.mazowian.geocoder.snapshot.id": values["GEOCODER_SNAPSHOT_ID"],
                "org.mazowian.geocoder.index.sha256": values["GEOCODER_INDEX_SHA256"],
            }
            context = Path(args[-1])
            self.context_files = {
                path.relative_to(context).as_posix()
                for path in context.rglob("*")
            }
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

    def test_rejects_source_checksum_mismatch_before_running_docker(self):
        pbf = self.root / "transport" / "current" / "mazowieckie.osm.pbf"
        pbf.write_bytes(b"X" + PBF[1:])

        with self.assertRaisesRegex(pi.PackageError, "checksum does not match"):
            self.package()

        self.assertEqual(self.docker.calls, [])

    def test_rejects_transport_symlink_outside_data_volume(self):
        current = self.root / "transport" / "current"
        current.rename(self.root / "transport" / "snapshot")
        current.symlink_to(self.root.parent, target_is_directory=True)

        with self.assertRaisesRegex(pi.PackageError, "outside the data volume"):
            self.package()

        self.assertEqual(self.docker.calls, [])

    def test_refuses_existing_output_image(self):
        self.docker.existing.add("mazowian-highschool-geocoder:bundle-test")

        with self.assertRaisesRegex(pi.PackageError, "refusing to overwrite"):
            self.package()

        self.assertFalse(any(call[1:2] == ["build"] for call in self.docker.calls))
        self.assertFalse(any(call[1:3] == ["image", "tag"] for call in self.docker.calls))

    def test_failed_image_smoke_never_assigns_output_tag(self):
        self.docker.features = 0

        with self.assertRaisesRegex(pi.PackageError, "returned no results"):
            self.package()

        self.assertFalse(any(call[1:3] == ["image", "tag"] for call in self.docker.calls))


if __name__ == "__main__":
    unittest.main()
