from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest
from unittest import mock

import build_index as bi

HERE = Path(__file__).resolve().parent
PBF = b"synthetic pbf"
PBF_SHA = bi.hashlib.sha256(PBF).hexdigest()
HTTP_OK = "HTTP/1.0 200 OK\n\n{\"status\":\"Ok\"}"


def http(body):
    # subprocess text mode turns CRLF into LF, as in the real docker exec output
    return "HTTP/1.0 200 OK\nContent-Type: application/json\n\n" + json.dumps(body)


class FakeDocker:
    """Stands in for the docker CLI: no containers, no network, no regional data."""

    def __init__(self, root, features=1, index_files=None, fail_import=False):
        self.root = Path(root)
        self.features = features
        self.index_files = {"nodes/0/index": "synthetic index"} if index_files is None else index_files
        self.fail_import = fail_import
        self.calls = []

    def __call__(self, command, **kwargs):
        self.calls.append(command)
        args = command[1:]
        out = ""
        if args[0] == "logs":
            out = bi.NOMINATIM_READY
        elif args[0] == "inspect":
            out = "true\n"
        elif args[0] == "exec" and args[-1] == "/status":
            out = HTTP_OK
        elif args[0] == "exec":
            out = http({"features": [{"properties": {"name": "Warszawa"}}] * self.features})
        elif args[0] == "run" and "import" in args:
            if self.fail_import:
                raise subprocess.CalledProcessError(1, command)
            target = self.root / args[args.index("-data-dir") + 1].removeprefix("/data/")
            for name, text in self.index_files.items():
                (target / "photon_data" / name).parent.mkdir(parents=True, exist_ok=True)
                (target / "photon_data" / name).write_text(text)
        return subprocess.CompletedProcess(command, 0, stdout=out, stderr="")

    def removed(self):
        return [c[-1] for c in self.calls if c[1:3] == ["rm", "-fv"]]


def write_snapshot(root, sha=PBF_SHA, pbf=PBF, snapshot_id="a" * 32):
    snapshot = Path(root) / "transport" / "snapshots" / snapshot_id
    snapshot.mkdir(parents=True)
    (snapshot / "mazowieckie.osm.pbf").write_bytes(pbf)
    manifest = {
        "snapshot_id": snapshot_id,
        "sources": [{
            "id": "geofabrik-mazowieckie", "kind": "osm", "sha256": sha,
            "source_url": "https://download.geofabrik.de/europe/poland/mazowieckie-latest.osm.pbf",
            "final_url": "https://download.geofabrik.de/europe/poland/mazowieckie/mazowieckie-261211.osm.pbf",
            "retrieved_at": "2026-12-12T19:04:54+00:00", "coverage": "Mazowieckie",
            "license": "ODbL-1.0",
        }],
    }
    (snapshot / "manifest.json").write_text(json.dumps(manifest))
    return snapshot


class BuildIndexTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.snapshot = write_snapshot(self.root)
        patcher = mock.patch.object(bi, "POLL_SECONDS", 0)
        patcher.start()
        self.addCleanup(patcher.stop)

    def build(self, **fake_options):
        fake = FakeDocker(self.root, **fake_options)
        with mock.patch.object(bi.subprocess, "run", fake):
            return bi.run_build(self.snapshot, self.root, "geocoder:test"), fake

    def current(self):
        return self.root / "geocoder" / "current"

    def test_build_publishes_manifest_with_provenance(self):
        manifest, fake = self.build()
        self.assertEqual(manifest["source"]["sha256"], PBF_SHA)
        self.assertEqual(manifest["edition"], "261211")
        self.assertEqual(manifest["snapshot_id"], "a" * 32)
        self.assertEqual(manifest["source"]["retrieved_at"], "2026-12-12T19:04:54+00:00")
        self.assertEqual(manifest["license"], "ODbL-1.0")
        self.assertIn("OpenStreetMap contributors", manifest["attribution"])
        self.assertEqual(manifest["photon_version"], "1.3.0")
        self.assertEqual(manifest["smoke"]["features"], 1)
        self.assertTrue(self.current().is_symlink())
        stored = json.loads((self.current() / "manifest.json").read_text())
        self.assertEqual(stored["index_sha256"], bi.tree_digest(self.current() / "photon_data")[0])
        self.assertTrue(any(name.startswith("geocoder-nominatim-") for name in fake.removed()))
        self.assertEqual([p.name for p in (self.root / "geocoder" / "versions").iterdir()],
                         [manifest["version"]])

    def test_tree_digest_matches_shell_verification(self):
        self.build()
        index = self.current() / "photon_data"
        digest = bi.tree_digest(index)[0]
        sums = subprocess.run(
            "find . -type f | LC_ALL=C sort | xargs sha256sum | sha256sum | cut -d' ' -f1",
            shell=True, cwd=index, capture_output=True, text=True,
        )
        if sums.returncode == 0 and sums.stdout.strip():
            self.assertEqual(sums.stdout.strip(), digest)

    def test_checksum_mismatch_changes_nothing(self):
        write_snapshot(self.root / "x", sha="0" * 64)
        with self.assertRaisesRegex(bi.BuildError, "checksum mismatch"):
            bi.run_build(self.root / "x" / "transport" / "snapshots" / ("a" * 32),
                         self.root, "geocoder:test")
        self.assertFalse((self.root / "geocoder").exists())

    def test_failed_import_keeps_last_known_good(self):
        first, _ = self.build()
        newer = write_snapshot(self.root, pbf=b"newer", sha=bi.hashlib.sha256(b"newer").hexdigest(),
                               snapshot_id="b" * 32)
        fake = FakeDocker(self.root, fail_import=True)
        with mock.patch.object(bi.subprocess, "run", fake):
            with self.assertRaises(subprocess.CalledProcessError):
                bi.run_build(newer, self.root, "geocoder:test")
        self.assertEqual(self.current().resolve().name, first["version"])
        versions = self.root / "geocoder" / "versions"
        self.assertEqual([p.name for p in versions.iterdir()], [first["version"]])
        self.assertTrue(any(c[1:3] == ["network", "rm"] for c in fake.calls))

    def test_empty_index_is_never_published(self):
        with self.assertRaisesRegex(bi.BuildError, "empty index"):
            self.build(index_files={})
        self.assertFalse(self.current().exists())

    def test_smoke_without_results_is_never_published(self):
        with self.assertRaisesRegex(bi.BuildError, "no results"):
            self.build(features=0)
        self.assertFalse(self.current().exists())
        self.assertEqual(list((self.root / "geocoder" / "versions").iterdir()), [])

    def test_new_version_keeps_previous_and_prunes_older(self):
        versions = []
        for index, content in enumerate((b"one", b"two", b"three")):
            snapshot = write_snapshot(
                self.root, pbf=content, sha=bi.hashlib.sha256(content).hexdigest(),
                snapshot_id=f"{index:032d}")
            fake = FakeDocker(self.root)
            with mock.patch.object(bi.subprocess, "run", fake):
                versions.append(bi.run_build(snapshot, self.root, "geocoder:test")["version"])
        geocoder = self.root / "geocoder"
        self.assertEqual(geocoder.joinpath("current").resolve().name, versions[2])
        self.assertEqual(geocoder.joinpath("previous").resolve().name, versions[1])
        self.assertEqual(sorted(p.name for p in (geocoder / "versions").iterdir()),
                         sorted(versions[1:]))

    def test_rebuild_of_same_snapshot_reuses_verified_version(self):
        first, _ = self.build()
        fake = FakeDocker(self.root)
        with mock.patch.object(bi.subprocess, "run", fake):
            again = bi.run_build(self.snapshot, self.root, "geocoder:test")
        self.assertEqual(again["version"], first["version"])
        self.assertEqual(fake.calls, [])

    def test_corrupted_existing_version_is_rejected(self):
        self.build()
        target = next((self.current() / "photon_data").rglob("index"))
        target.chmod(0o644)
        target.write_text("tampered")
        with self.assertRaisesRegex(bi.BuildError, "checksum mismatch"):
            self.build()

    def test_builds_serialize_verification_publication_and_pruning(self):
        first, _ = self.build()
        second_snapshot = write_snapshot(
            self.root, pbf=b"second", sha=bi.hashlib.sha256(b"second").hexdigest(),
            snapshot_id="b" * 32)
        third_snapshot = write_snapshot(
            self.root, pbf=b"third", sha=bi.hashlib.sha256(b"third").hexdigest(),
            snapshot_id="c" * 32)
        fake = FakeDocker(self.root)
        with mock.patch.object(bi.subprocess, "run", fake):
            bi.run_build(second_snapshot, self.root, "geocoder:test")

        verifying = threading.Event()
        resume = threading.Event()
        second_started = threading.Event()
        importing = threading.Event()
        verify = bi.verify_version

        def wait_in_verify(*args):
            verifying.set()
            if not resume.wait(5):
                raise TimeoutError("test did not release verification")
            return verify(*args)

        def build_third():
            second_started.set()
            return bi.run_build(third_snapshot, self.root, "geocoder:test")

        def docker_call(command, **kwargs):
            if command[1:3] == ["network", "create"]:
                importing.set()
            return fake(command, **kwargs)

        with mock.patch.object(bi, "verify_version", side_effect=wait_in_verify), \
             mock.patch.object(bi.subprocess, "run", side_effect=docker_call), \
             ThreadPoolExecutor(max_workers=2) as pool:
            try:
                reuse = pool.submit(bi.run_build, self.snapshot, self.root, "geocoder:test")
                self.assertTrue(verifying.wait(5))
                new = pool.submit(build_third)
                self.assertTrue(second_started.wait(5))
                self.assertFalse(importing.wait(0.2))
            finally:
                resume.set()
            self.assertEqual(reuse.result(timeout=5)["version"], first["version"])
            third = new.result(timeout=5)

        self.assertEqual(self.current().resolve().name, third["version"])
        self.assertEqual((self.root / "geocoder" / "previous").resolve().name, first["version"])
        bi.verify_version(self.current(), third["source"]["sha256"])
        bi.verify_version(self.root / "geocoder" / "previous", PBF_SHA)

    def test_main_reports_failure_visibly(self):
        write_snapshot(self.root / "bad", sha="0" * 64)
        code = bi.main(["--data-root", str(self.root),
                        "--snapshot-dir", str(self.root / "bad/transport/snapshots" / ("a" * 32))])
        self.assertEqual(code, 1)

    def test_edition_is_unknown_when_url_has_none(self):
        self.assertEqual(bi.edition_from_url("https://example.test/latest.osm.pbf"), "unknown")


class ServeScriptTest(unittest.TestCase):
    def test_release_manifest_match_checks_index_and_refreshes_existing_work(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            index, work = root / "index", root / "work"
            data = index / "photon_data"
            data.mkdir(parents=True)
            work.mkdir()
            (data / "file").write_text("verified source")
            manifest = json.dumps({"version": "v1", "index_sha256": bi.tree_digest(data)[0]}, indent=2)
            (index / "manifest.json").write_text(manifest)
            expected = root / "release-manifest.json"
            expected.write_text(manifest)
            (work / "photon_data").mkdir()
            (work / "photon_data" / "file").write_text("stale working copy")
            (work / ".version").write_text("v1\n")
            java = root / "java"
            java.write_text("#!/bin/sh\nexit 0\n")
            java.chmod(0o755)
            env = {**os.environ, "GEOCODER_INDEX_DIR": str(index), "GEOCODER_WORK_DIR": str(work),
                   "GEOCODER_EXPECTED_MANIFEST": str(expected), "PATH": f"{root}:{os.environ['PATH']}"}
            result = subprocess.run(["sh", str(HERE / "serve.sh")], capture_output=True, text=True, env=env)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual((work / "photon_data" / "file").read_text(), "verified source")
            (data / "file").write_text("tampered image index")
            result = subprocess.run(["sh", str(HERE / "serve.sh")], capture_output=True, text=True, env=env)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("index checksum mismatch", result.stderr)

    def test_release_manifest_mismatch_or_missing_fails_before_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            index, work = root / "index", root / "work"
            (index / "photon_data").mkdir(parents=True)
            work.mkdir()
            (index / "manifest.json").write_text('{"version":"image"}')
            expected = root / "release-manifest.json"
            env = {**os.environ, "GEOCODER_INDEX_DIR": str(index), "GEOCODER_WORK_DIR": str(work),
                   "GEOCODER_EXPECTED_MANIFEST": str(expected)}
            for content in (None, '{"version":"other"}'):
                if content is not None:
                    expected.write_text(content)
                result = subprocess.run(["sh", str(HERE / "serve.sh")], capture_output=True, text=True, env=env)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("does not match", result.stderr)
                self.assertFalse((work / "photon_data").exists())

    def test_copied_and_existing_work_trees_are_writable(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            index = root / "index"
            work = root / "work"
            data = index / "photon_data" / "nodes"
            data.mkdir(parents=True)
            work.mkdir()
            (data / "file").write_text("data")
            (data / "file").chmod(0o444)
            data.chmod(0o555)
            data.parent.chmod(0o555)
            manifest = {"version": "v1", "index_sha256": bi.tree_digest(data.parent)[0]}
            (index / "manifest.json").write_text(json.dumps(manifest, indent=2))
            java = root / "java"
            java.write_text("#!/bin/sh\nexit 0\n")
            java.chmod(0o755)
            env = {**os.environ, "GEOCODER_INDEX_DIR": str(index),
                   "GEOCODER_WORK_DIR": str(work), "PATH": f"{root}:{os.environ['PATH']}"}

            for attempt in range(2):
                result = subprocess.run(["sh", str(HERE / "serve.sh")],
                                        capture_output=True, text=True, env=env)
                self.assertEqual(result.returncode, 0, result.stderr)
                copied = work / "photon_data" / "nodes"
                self.assertTrue(copied.stat().st_mode & 0o200)
                self.assertTrue((copied / "file").stat().st_mode & 0o200)
                if attempt == 0:
                    copied.chmod(0o555)
                    (copied / "file").chmod(0o444)

            self.assertFalse((data / "file").stat().st_mode & 0o200)

    def test_refuses_to_start_without_published_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run(
                ["sh", str(HERE / "serve.sh")], capture_output=True, text=True,
                env={**os.environ, "GEOCODER_INDEX_DIR": tmp, "GEOCODER_WORK_DIR": tmp},
            )
        self.assertEqual(result.returncode, 1)
        self.assertIn("no published index", result.stderr)

    def test_refuses_tampered_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            index = Path(tmp) / "index"
            (index / "photon_data").mkdir(parents=True)
            (index / "photon_data" / "f").write_text("data")
            digest = bi.tree_digest(index / "photon_data")[0]
            manifest = {"version": "v1", "index_sha256": digest}
            (index / "manifest.json").write_text(json.dumps(manifest, indent=2))
            (index / "photon_data" / "f").write_text("tampered")
            result = subprocess.run(
                ["sh", str(HERE / "serve.sh")], capture_output=True, text=True,
                env={**os.environ, "GEOCODER_INDEX_DIR": str(index), "GEOCODER_WORK_DIR": tmp},
            )
        self.assertEqual(result.returncode, 1)
        self.assertIn("checksum mismatch", result.stderr)


if __name__ == "__main__":
    unittest.main()
