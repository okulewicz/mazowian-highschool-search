from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import threading
import unittest
from unittest import mock

import release_bundle as bundle


def digest(data):
    return hashlib.sha256(data).hexdigest()


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, dict):
        data = json.dumps(data).encode()
    path.write_bytes(data)
    return path


class BundleTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.root = self.base / "source"
        graph = self.root / "routing" / "graphs" / "graph1"
        transport = self.root / "transport" / "snapshots" / "snapshot1"
        tiles = self.root / "tiles" / "versions" / ("a" * 64)
        school = self.root / "school-data" / "versions" / "school1"
        geocoder = self.root / "geocoder" / "versions" / "geocoder1"
        for component, pointer, target in (
            ("routing", "active", "graphs/graph1"),
            ("transport", "current", "snapshots/snapshot1"),
            ("tiles", "current", "versions/" + "a" * 64),
            ("school-data", "current", "versions/school1"),
            ("geocoder", "current", "versions/geocoder1"),
            ("boundaries", "current", "versions/boundaries1"),
        ):
            base = self.root / component
            base.mkdir(parents=True)
            (base / pointer).symlink_to(target)
        osm, feed = b"synthetic osm", b"synthetic gtfs"
        write(transport / "mazowieckie.osm.pbf", osm)
        write(transport / "wkd.gtfs.zip", feed)
        source_common = {
            "source_url": "https://example.test/data", "license": "synthetic",
            "attribution": "synthetic fixture", "retrieved_at": "2026-01-01T00:00:00Z",
        }
        sources = [
            dict(source_common, id="osm", kind="osm", sha256=digest(osm), size_bytes=len(osm)),
            dict(source_common, id="wkd", kind="static-gtfs", sha256=digest(feed), size_bytes=len(feed),
                 service_valid_to="2099-12-31"),
        ]
        self.transport_manifest = write(transport / "manifest.json", {
            "schema_version": 1, "snapshot_id": "snapshot1", "sources": sources,
        })
        graph_obj = b"synthetic graph"
        build = b"{}"
        pipeline = b'{"fixture":true}'
        write(graph / "graph.obj", graph_obj)
        write(graph / "build-config.json", build)
        write(graph / "pipeline-build-config.json", pipeline)
        write(graph / "graph-manifest.json", {
            "schema_version": 1, "transport_snapshot_id": "snapshot1", "otp_version": "2.10.0",
            "otp_image": bundle.OTP_IMAGE, "graph_sha256": digest(graph_obj),
            "otp_build_configuration_sha256": digest(build), "build_configuration_sha256": digest(pipeline),
            "inputs": [{"id": source["id"], "sha256": source["sha256"]} for source in sources],
        })
        tile_bytes = b"PMTiles\x03synthetic"
        write(tiles / "map.pmtiles", tile_bytes)
        write(tiles / "manifest.json", {
            "schema_version": 1, "version": "a" * 64, "input_sha256": digest(osm),
            "tiles_sha256": digest(tile_bytes), "tiles_bytes": len(tile_bytes),
            "attribution": "synthetic fixture", "source_url": "https://example.test/data",
            "retrieved_at": "2026-01-01T00:00:00Z",
        })
        write(geocoder / "manifest.json", {
            "schema_version": 1, "version": "geocoder1",
            "source": {"sha256": digest(osm), "source_url": "https://example.test/osm",
                       "retrieved_at": "2026-01-01T00:00:00Z", "license": "ODbL-1.0"},
            "license": "ODbL-1.0", "attribution": "OpenStreetMap contributors",
            "index_sha256": digest(b"synthetic index"),
        })
        write(self.root / "boundaries" / "versions" / "boundaries1" / "coverage.geojson", {
            "type": "FeatureCollection", "schema_version": 1, "features": [], "powiaty": [],
            "source": {"service_url": "https://example.test/wfs", "retrieved_at": "2026-01-01T00:00:00Z",
                       "attribution": "synthetic boundaries"},
        })
        schools = json.dumps({"schema_version": 1, "sources": ["school"],
                              "records": [{"school_id": "s1", "name": "Fixture", "source": "school"}]}).encode()
        classes = json.dumps({"schema_version": 1, "sources": ["school"], "records": [{
            "source": "school", "class_id": "c1", "school_id": "s1", "school_year": "2026/2027",
            "id_status": "confirmed", "class_label_raw": "fixture",
        }]}).encode()
        write(school / "schools.json", schools)
        write(school / "classes.json", classes)
        self.school_manifest = write(school / "manifest.json", {
            "schema_version": 1, "version": "school1", "sources": ["school"],
            "source_details": [{"id": "school", "terms_status": "confirmed",
                                "source_url": "https://example.test/school",
                                "license": "synthetic", "attribution": "synthetic source",
                                "retrieved_at": "2026-01-01T00:00:00Z"}],
            "files": {"schools.json": {"sha256": digest(schools)}, "classes.json": {"sha256": digest(classes)}},
        })
        self.policy = self.base / "review.json"
        self.review = {
            "schema_version": 1,
            "transport_manifest_sha256": bundle.sha256(self.transport_manifest),
            "school_manifest_sha256": bundle.sha256(self.school_manifest),
            "graph_sha256": digest(graph_obj),
            "graph_smoke_verified": True,
            "catalog_excludes_private_data": True,
            "sources": [
                {"domain": domain, "id": name, "redistribution": "confirmed", "conditions_met": True,
                 "reviewer": "fixture reviewer", "evidence_url": "https://example.test/terms",
                 "reviewed_at": "2020-01-01T00:00:00Z", "expires_at": "2099-01-01T00:00:00Z"}
                for domain, name in (("transport", "osm"), ("transport", "wkd"), ("school", "school"))
            ],
        }
        self.save_review()
        self.output = self.base / "bundle.tar"

    def save_review(self):
        write(self.policy, self.review)

    def test_round_trip_has_only_approved_files_and_no_raw_inputs(self):
        expected = bundle.pack(self.root, self.policy, self.output)
        with tarfile.open(self.output) as archive:
            self.assertEqual(set(archive.getnames()), set(bundle.FILES) | {"bundle.json"})
        target = self.base / "restored"
        bundle.restore(self.output, target, expected)
        self.assertEqual((target / "routing" / "active" / "graph.obj").read_bytes(), b"synthetic graph")
        self.assertEqual((target / "tiles" / "current" / "map.pmtiles").read_bytes(), b"PMTiles\x03synthetic")
        self.assertTrue((target / "school-data" / "current" / "classes.json").is_file())
        self.assertEqual(json.loads((target / "boundaries" / "current" / "coverage.geojson").read_text())["type"], "FeatureCollection")
        self.assertEqual(json.loads((target / "transport" / "current" / "manifest.json").read_text())["snapshot_id"], "snapshot1")
        self.assertFalse((target / "transport" / "current" / "wkd.gtfs.zip").exists())

    def test_coverage_outline_requires_source_and_attribution(self):
        path = self.root / "boundaries" / "current" / "coverage.geojson"
        document = json.loads(path.read_text())
        document["source"]["attribution"] = "unknown"
        write(path, document)
        with self.assertRaisesRegex(ValueError, "coverage outline"):
            bundle.pack(self.root, self.policy, self.output)

    def test_policy_fields_and_secrets_never_enter_bundle_or_restored_tree(self):
        private_values = ("private-reviewer-sentinel", "private-token-sentinel", "private-extra-sentinel")
        self.review["sources"][0]["reviewer"] = private_values[0]
        self.review["sources"][0]["evidence_url"] = "https://example.test/terms?token=" + private_values[1]
        self.review["private_extra"] = {"unrecognized": private_values[2]}
        self.save_review()
        expected = bundle.pack(self.root, self.policy, self.output)
        with tarfile.open(self.output) as archive:
            self.assertNotIn("review.json", archive.getnames())
            attestation = json.load(archive.extractfile("attestation.json"))
            self.assertEqual(set(attestation), bundle.ATTESTATION_FIELDS)
            for entry in archive:
                self.assertEqual((entry.uid, entry.gid, entry.uname, entry.gname, entry.mtime),
                                 (0, 0, "", "", 0))
                data = archive.extractfile(entry).read()
                for value in private_values:
                    self.assertNotIn(value.encode(), data)
        target = self.base / "restored"
        bundle.restore(self.output, target, expected)
        self.assertFalse((target / "release-metadata" / "review.json").exists())
        self.assertEqual(json.loads((target / "release-metadata" / "attestation.json").read_text()), attestation)
        for path in target.resolve().rglob("*"):
            if path.is_file() and not path.is_symlink():
                for value in private_values:
                    self.assertNotIn(value.encode(), path.read_bytes())

    def test_restore_refuses_invalid_or_expired_public_attestation(self):
        bundle.pack(self.root, self.policy, self.output)
        with tarfile.open(self.output) as archive:
            entries = {entry.name: archive.extractfile(entry).read() for entry in archive}
        original = json.loads(entries["attestation.json"])
        for index, (field, value, error) in enumerate((
            ("private_extra", "must not be accepted", "attestation schema"),
            ("expires_at", "2020-01-01T00:00:00Z", "not currently valid"),
            ("expired_gtfs_accepted", ["not-a-source"], "expired GTFS approvals"),
            ("graph_sha256", "0" * 64, "does not match"),
        )):
            attestation = dict(original, **{field: value})
            changed = dict(entries)
            changed["attestation.json"] = json.dumps(attestation).encode()
            info = json.loads(changed["bundle.json"])
            info["files"]["attestation.json"] = {
                "sha256": digest(changed["attestation.json"]),
                "size": len(changed["attestation.json"]),
            }
            changed["bundle.json"] = json.dumps(info).encode()
            archive_path = self.base / f"changed-{index}.tar"
            with tarfile.open(archive_path, "w") as archive:
                for name, content in changed.items():
                    entry = tarfile.TarInfo(name)
                    entry.size = len(content)
                    archive.addfile(entry, io.BytesIO(content))
            with self.assertRaisesRegex(ValueError, error):
                bundle.restore(archive_path, self.base / f"restored-{index}", bundle.sha256(archive_path))

    def test_cli_pack_and_restore(self):
        executable = Path(bundle.__file__)
        packed = subprocess.run(
            [sys.executable, str(executable), "pack", "--data-root", str(self.root),
             "--policy", str(self.policy), "--output", str(self.output)],
            text=True, capture_output=True, check=True,
        )
        target = self.base / "new-parent" / "cli-restored"
        subprocess.run(
            [sys.executable, str(executable), "restore", "--bundle", str(self.output),
             "--data-root", str(target), "--expected-sha256", packed.stdout.strip()],
            text=True, capture_output=True, check=True,
        )
        self.assertEqual((target / "routing" / "active" / "graph.obj").read_bytes(), b"synthetic graph")

    def test_unconfirmed_or_missing_review_stops_before_packaging(self):
        self.review["sources"].pop()
        self.save_review()
        with self.assertRaisesRegex(ValueError, "not every source"):
            bundle.pack(self.root, self.policy, self.output)
        self.assertFalse(self.output.exists())
        self.review["sources"][0]["conditions_met"] = False
        self.save_review()
        with self.assertRaisesRegex(ValueError, "redistribution not confirmed"):
            bundle.pack(self.root, self.policy, self.output)

    def test_school_restriction_cannot_be_overridden_by_review(self):
        manifest = json.loads(self.school_manifest.read_text())
        manifest["distribution"] = "local-only"
        write(self.school_manifest, manifest)
        self.review["school_manifest_sha256"] = bundle.sha256(self.school_manifest)
        self.save_review()
        with self.assertRaisesRegex(ValueError, "restricted to local"):
            bundle.pack(self.root, self.policy, self.output)

    def test_school_source_requires_known_license_and_attribution(self):
        original = json.loads(self.school_manifest.read_text())
        for field in ("license", "attribution"):
            for value in (None, "", "   ", "unknown"):
                manifest = json.loads(json.dumps(original))
                if value is None:
                    del manifest["source_details"][0][field]
                else:
                    manifest["source_details"][0][field] = value
                write(self.school_manifest, manifest)
                self.review["school_manifest_sha256"] = bundle.sha256(self.school_manifest)
                self.save_review()
                with self.subTest(field=field, value=value):
                    with self.assertRaisesRegex(ValueError, "license or attribution missing"):
                        bundle.pack(self.root, self.policy, self.output)

    def test_each_school_and_class_record_requires_declared_reviewed_source(self):
        for filename in ("schools.json", "classes.json"):
            path = self.root / "school-data" / "current" / filename
            original = json.loads(path.read_text())
            manifest = json.loads(self.school_manifest.read_text())
            for value in ("missing", None, "", "unreviewed", "not-declared", "school; unreviewed", "school;"):
                document = json.loads(json.dumps(original))
                if value == "missing":
                    document["records"][0].pop("source", None)
                elif value == "not-declared":
                    document["sources"] = []
                else:
                    document["records"][0]["source"] = value
                write(path, document)
                manifest["files"][filename]["sha256"] = bundle.sha256(path)
                write(self.school_manifest, manifest)
                self.review["school_manifest_sha256"] = bundle.sha256(self.school_manifest)
                self.save_review()
                with self.subTest(filename=filename, source=value):
                    with self.assertRaisesRegex(ValueError, "unreviewed school record"):
                        bundle.pack(self.root, self.policy, self.output)
            write(path, original)
            manifest["files"][filename]["sha256"] = bundle.sha256(path)
            write(self.school_manifest, manifest)

    def test_school_record_may_join_several_reviewed_sources(self):
        path = self.root / "school-data" / "current" / "schools.json"
        document = json.loads(path.read_text())
        document["records"][0]["source"] = "school; school"
        write(path, document)
        manifest = json.loads(self.school_manifest.read_text())
        manifest["files"]["schools.json"]["sha256"] = bundle.sha256(path)
        write(self.school_manifest, manifest)
        self.review["school_manifest_sha256"] = bundle.sha256(self.school_manifest)
        self.save_review()
        bundle.pack(self.root, self.policy, self.output)

    def test_restore_rejects_missing_school_attribution_or_record_source(self):
        bundle.pack(self.root, self.policy, self.output)
        with tarfile.open(self.output) as archive:
            original = {entry.name: archive.extractfile(entry).read() for entry in archive}
        for case in ("attribution", "record-source"):
            entries = dict(original)
            manifest = json.loads(entries["school-manifest.json"])
            if case == "attribution":
                del manifest["source_details"][0]["attribution"]
                error = "license or attribution missing"
            else:
                schools = json.loads(entries["schools.json"])
                schools["records"][0].pop("source")
                entries["schools.json"] = json.dumps(schools).encode()
                manifest["files"]["schools.json"]["sha256"] = digest(entries["schools.json"])
                error = "unreviewed school record"
            entries["school-manifest.json"] = json.dumps(manifest).encode()
            attestation = json.loads(entries["attestation.json"])
            attestation["school_manifest_sha256"] = digest(entries["school-manifest.json"])
            entries["attestation.json"] = json.dumps(attestation).encode()
            info = json.loads(entries["bundle.json"])
            for name in ("schools.json", "school-manifest.json", "attestation.json"):
                info["files"][name] = {"sha256": digest(entries[name]), "size": len(entries[name])}
            entries["bundle.json"] = json.dumps(info).encode()
            modified = self.base / (case + ".tar")
            with tarfile.open(modified, "w") as archive:
                for name, content in entries.items():
                    entry = tarfile.TarInfo(name)
                    entry.size = len(content)
                    archive.addfile(entry, io.BytesIO(content))
            with self.subTest(case=case):
                with self.assertRaisesRegex(ValueError, error):
                    bundle.restore(modified, self.base / (case + "-restore"), bundle.sha256(modified))

    def test_geocoder_must_match_osm_and_reviews_must_not_expire(self):
        manifest_path = self.root / "geocoder" / "current" / "manifest.json"
        manifest = json.loads(manifest_path.read_text())
        manifest["source"]["sha256"] = "0" * 64
        write(manifest_path, manifest)
        with self.assertRaisesRegex(ValueError, "geocoder and graph"):
            bundle.pack(self.root, self.policy, self.output)
        manifest["source"]["sha256"] = digest(b"synthetic osm")
        write(manifest_path, manifest)
        self.review["sources"][0]["expires_at"] = "2021-01-01T00:00:00Z"
        self.save_review()
        with self.assertRaisesRegex(ValueError, "not currently valid"):
            bundle.pack(self.root, self.policy, self.output)

    def test_transport_requires_known_license_and_attribution(self):
        original = json.loads(self.transport_manifest.read_text())
        for field in ("license", "attribution"):
            for value in (None, "", "  ", "unknown"):
                manifest = json.loads(json.dumps(original))
                manifest["sources"][0][field] = value
                write(self.transport_manifest, manifest)
                self.review["transport_manifest_sha256"] = bundle.sha256(self.transport_manifest)
                self.save_review()
                with self.subTest(field=field, value=value):
                    with self.assertRaisesRegex(ValueError, "incomplete provenance"):
                        bundle.pack(self.root, self.policy, self.output)

    def test_geocoder_requires_source_provenance_and_odbl_metadata(self):
        path = self.root / "geocoder" / "current" / "manifest.json"
        original = json.loads(path.read_text())
        for section, field, value, error in (
            ("source", "source_url", None, "geocoder provenance"),
            ("source", "retrieved_at", None, "timezone-aware"),
            ("source", "license", "unknown", "geocoder provenance"),
            ("manifest", "license", "unknown", "geocoder provenance"),
            ("manifest", "attribution", "  ", "geocoder provenance"),
        ):
            manifest = json.loads(json.dumps(original))
            target = manifest["source"] if section == "source" else manifest
            target[field] = value
            write(path, manifest)
            with self.subTest(section=section, field=field):
                with self.assertRaisesRegex(ValueError, error):
                    bundle.pack(self.root, self.policy, self.output)

    def test_expired_service_requires_explicit_acceptance(self):
        manifest = json.loads(self.transport_manifest.read_text())
        manifest["sources"][1]["service_valid_to"] = "2020-12-31"
        write(self.transport_manifest, manifest)
        self.review["transport_manifest_sha256"] = bundle.sha256(self.transport_manifest)
        self.save_review()
        with self.assertRaisesRegex(ValueError, "expired feed not explicitly accepted"):
            bundle.pack(self.root, self.policy, self.output)
        self.review["sources"][1]["expired_service_accepted"] = True
        self.save_review()
        expected = bundle.pack(self.root, self.policy, self.output)
        bundle.restore(self.output, self.base / "restored-expired", expected)

    def test_restore_rechecks_feeds_that_expired_after_pack(self):
        manifest = json.loads(self.transport_manifest.read_text())
        manifest["sources"][1]["service_valid_to"] = "2030-01-01"
        write(self.transport_manifest, manifest)
        self.review["transport_manifest_sha256"] = bundle.sha256(self.transport_manifest)
        self.save_review()
        expected = bundle.pack(self.root, self.policy, self.output)

        class FutureDatetime(datetime):
            @classmethod
            def now(cls, tz=None):
                return cls(2040, 1, 1, tzinfo=timezone.utc)

        with mock.patch.object(bundle, "datetime", FutureDatetime):
            with self.assertRaisesRegex(ValueError, "expired feed not explicitly accepted"):
                bundle.restore(self.output, self.base / "future", expected)
        self.review["sources"][1]["expired_service_accepted"] = True
        self.save_review()
        accepted = self.base / "accepted.tar"
        accepted_digest = bundle.pack(self.root, self.policy, accepted)
        with mock.patch.object(bundle, "datetime", FutureDatetime):
            bundle.restore(accepted, self.base / "future", accepted_digest)

    def test_warsaw_requires_currentness_and_visible_processing(self):
        source_file = self.root / "transport" / "current" / "wkd.gtfs.zip"
        source_file.rename(source_file.parent / "warsaw.gtfs.zip")
        manifest = json.loads(self.transport_manifest.read_text())
        manifest["sources"][1]["id"] = "warsaw"
        write(self.transport_manifest, manifest)
        graph_path = self.root / "routing" / "active" / "graph-manifest.json"
        graph = json.loads(graph_path.read_text())
        graph["inputs"][1]["id"] = "warsaw"
        write(graph_path, graph)
        self.review["transport_manifest_sha256"] = bundle.sha256(self.transport_manifest)
        review = self.review["sources"][1]
        review["id"] = "warsaw"
        self.save_review()
        with self.assertRaisesRegex(ValueError, "WTP currentness"):
            bundle.pack(self.root, self.policy, self.output)
        review.update(currentness_verified=True, processing_disclosed=True,
                      processing_notice="Przetworzone", information_created_at="2026-01-01T00:00:00Z")
        manifest["sources"][1]["attribution"] = "Przetworzone 2026-01-01T00:00:00Z"
        write(self.transport_manifest, manifest)
        self.review["transport_manifest_sha256"] = bundle.sha256(self.transport_manifest)
        self.save_review()
        expected = bundle.pack(self.root, self.policy, self.output)
        bundle.restore(self.output, self.base / "restored-warsaw", expected)

    def test_unconfirmed_school_source_and_unsafe_evidence_are_rejected(self):
        manifest = json.loads(self.school_manifest.read_text())
        manifest["source_details"][0]["terms_status"] = "unconfirmed"
        write(self.school_manifest, manifest)
        self.review["school_manifest_sha256"] = bundle.sha256(self.school_manifest)
        self.save_review()
        with self.assertRaisesRegex(ValueError, "terms not confirmed"):
            bundle.pack(self.root, self.policy, self.output)
        manifest["source_details"][0]["terms_status"] = "confirmed"
        write(self.school_manifest, manifest)
        self.review["school_manifest_sha256"] = bundle.sha256(self.school_manifest)
        self.review["sources"][0]["evidence_url"] = "file:///etc/passwd"
        self.save_review()
        with self.assertRaisesRegex(ValueError, "review evidence missing"):
            bundle.pack(self.root, self.policy, self.output)

    def test_tampered_source_and_mismatched_review_are_rejected(self):
        write(self.root / "transport" / "current" / "wkd.gtfs.zip", b"changed")
        with self.assertRaisesRegex(ValueError, "input checksum"):
            bundle.pack(self.root, self.policy, self.output)
        write(self.root / "transport" / "current" / "wkd.gtfs.zip", b"synthetic gtfs")
        self.review["school_manifest_sha256"] = "0" * 64
        self.save_review()
        with self.assertRaisesRegex(ValueError, "exact source manifests"):
            bundle.pack(self.root, self.policy, self.output)

    def test_wrong_digest_and_existing_destination_never_replace_data(self):
        expected = bundle.pack(self.root, self.policy, self.output)
        target = self.base / "restored"
        with self.assertRaisesRegex(ValueError, "externally supplied digest"):
            bundle.restore(self.output, target, "0" * 64)
        self.assertFalse(target.exists())
        target.mkdir()
        write(target / "keep", b"untouched")
        with self.assertRaisesRegex(ValueError, "already exists"):
            bundle.restore(self.output, target, expected)
        self.assertEqual((target / "keep").read_bytes(), b"untouched")

    def test_existing_identical_release_is_verified_without_replacement(self):
        expected = bundle.pack(self.root, self.policy, self.output)
        target = self.base / "restored"
        bundle.restore(self.output, target, expected)
        original_target = target.readlink()
        bundle.restore(self.output, target, expected)
        self.assertEqual(target.readlink(), original_target)
        with self.assertRaisesRegex(ValueError, "externally supplied digest"):
            bundle.restore(self.output, target, "0" * 64)
        self.assertEqual(target.readlink(), original_target)
        self.review["sources"][0]["expires_at"] = "2098-01-01T00:00:00Z"
        self.save_review()
        other = self.base / "other.tar"
        other_digest = bundle.pack(self.root, self.policy, other)
        with self.assertRaisesRegex(ValueError, "release file differs"):
            bundle.restore(other, target, other_digest)
        self.assertEqual(target.readlink(), original_target)

    def test_existing_release_rejects_modified_extra_or_replaced_content(self):
        expected = bundle.pack(self.root, self.policy, self.output)
        target = self.base / "restored"
        bundle.restore(self.output, target, expected)
        original_target = target.readlink()
        graph = target / "routing" / "active" / "graph.obj"
        graph.write_bytes(b"tampered graph!")
        with self.assertRaisesRegex(ValueError, "release file differs"):
            bundle.restore(self.output, target, expected)
        self.assertEqual(graph.read_bytes(), b"tampered graph!")
        graph.write_bytes(b"synthetic graph")
        extra = target / "release-metadata" / "unexpected"
        extra.write_text("extra")
        with self.assertRaisesRegex(ValueError, "release contents differ"):
            bundle.restore(self.output, target, expected)
        extra.unlink()
        pointer = target / "routing" / "active"
        pointer.unlink()
        pointer.symlink_to("../other")
        with self.assertRaisesRegex(ValueError, "release pointer differs"):
            bundle.restore(self.output, target, expected)
        self.assertEqual(target.readlink(), original_target)

    def test_concurrent_restores_verify_the_single_winner(self):
        expected = bundle.pack(self.root, self.policy, self.output)
        target = self.base / "restored"
        barrier = threading.Barrier(2)
        original = Path.symlink_to

        def simultaneous_publish(path, *args, **kwargs):
            if path == target:
                barrier.wait(timeout=10)
            return original(path, *args, **kwargs)

        with mock.patch.object(Path, "symlink_to", simultaneous_publish):
            with ThreadPoolExecutor(max_workers=2) as pool:
                futures = [pool.submit(bundle.restore, self.output, target, expected) for _ in range(2)]
                for future in futures:
                    future.result(timeout=30)
        self.assertEqual((target / "routing" / "active" / "graph.obj").read_bytes(), b"synthetic graph")
        self.assertEqual(len(list(self.base.glob(".restore-*"))), 1)

    def test_interruption_before_or_after_publish_is_recoverable(self):
        expected = bundle.pack(self.root, self.policy, self.output)
        script = """
import os
from pathlib import Path
import release_bundle as bundle
original = Path.symlink_to
target = Path(os.environ["TARGET"])
def interrupt(path, *args, **kwargs):
    if path == target:
        if os.environ["AFTER"] == "1":
            original(path, *args, **kwargs)
        os._exit(73)
    return original(path, *args, **kwargs)
Path.symlink_to = interrupt
bundle.restore(Path(os.environ["BUNDLE"]), target, os.environ["EXPECTED"])
"""
        for after in ("0", "1"):
            target = self.base / ("restored-" + after)
            result = subprocess.run(
                [sys.executable, "-c", script],
                cwd=Path(bundle.__file__).parent,
                env={**os.environ, "TARGET": str(target), "BUNDLE": str(self.output),
                     "EXPECTED": expected, "AFTER": after},
            )
            self.assertEqual(result.returncode, 73)
            self.assertEqual(target.is_symlink(), after == "1")
            bundle.restore(self.output, target, expected)
            self.assertEqual((target / "routing" / "active" / "graph.obj").read_bytes(), b"synthetic graph")

    def test_existing_destination_rejects_unsafe_link(self):
        expected = bundle.pack(self.root, self.policy, self.output)
        target = self.base / "restored"
        target.symlink_to("source")
        with self.assertRaisesRegex(ValueError, "unsafe target"):
            bundle.restore(self.output, target, expected)
        self.assertEqual(target.readlink(), Path("source"))

    def test_unsafe_archive_and_mismatched_content_are_rejected(self):
        expected = bundle.pack(self.root, self.policy, self.output)
        with tarfile.open(self.output, "a") as archive:
            entry = tarfile.TarInfo("../escape")
            entry.size = 1
            archive.addfile(entry, io.BytesIO(b"x"))
        with self.assertRaisesRegex(ValueError, "unexpected or duplicate"):
            bundle.restore(self.output, self.base / "restored", bundle.sha256(self.output))
        self.assertFalse((self.base / "escape").exists())
        with self.assertRaisesRegex(ValueError, "externally supplied digest"):
            bundle.restore(self.output, self.base / "restored", expected)

    def test_internal_checksum_rejects_modified_file_even_with_matching_outer_digest(self):
        bundle.pack(self.root, self.policy, self.output)
        with tarfile.open(self.output) as archive:
            offset = archive.getmember("graph.obj").offset_data
        with self.output.open("r+b") as output:
            output.seek(offset)
            output.write(b"X")
        with self.assertRaisesRegex(ValueError, "bundle entry checksum mismatch"):
            bundle.restore(self.output, self.base / "restored", bundle.sha256(self.output))
        self.assertFalse((self.base / "restored").exists())

    def test_unsafe_pointer_is_rejected(self):
        link = self.root / "tiles" / "current"
        link.unlink()
        link.symlink_to("../../outside")
        with self.assertRaisesRegex(ValueError, "unsafe"):
            bundle.pack(self.root, self.policy, self.output)


if __name__ == "__main__":
    unittest.main()
