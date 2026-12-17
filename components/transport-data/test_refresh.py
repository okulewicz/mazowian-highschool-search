import csv
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import hashlib
from backfill_coverage import backfill
from refresh import _download, _record_coverage, _validate_gtfs, _validate_sources_config, _validate_url, refresh


def fixture_gtfs(end_date="20991231"):
    files = {
        "agency.txt": [["agency_id", "agency_name", "agency_url", "agency_timezone"], ["a", "fixture", "https://example.test", "Europe/Warsaw"]],
        "stops.txt": [["stop_id", "stop_name", "stop_lat", "stop_lon"], ["s1", "one", "52", "21"]],
        "routes.txt": [["route_id", "agency_id", "route_short_name", "route_type"], ["r1", "a", "1", "3"]],
        "trips.txt": [["route_id", "service_id", "trip_id"], ["r1", "wk", "t1"]],
        "stop_times.txt": [["trip_id", "arrival_time", "departure_time", "stop_id", "stop_sequence"], ["t1", "08:00:00", "08:00:00", "s1", "1"]],
        "calendar.txt": [["service_id", "start_date", "end_date"], ["wk", "20200101", end_date]],
    }
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        for name, rows in files.items():
            text = io.StringIO()
            csv.writer(text).writerows(rows)
            archive.writestr(name, text.getvalue())
    return output.getvalue()


class RefreshTests(unittest.TestCase):
    def test_coverage_hull_encloses_stops_and_ignores_interior_and_invalid_rows(self):
        stops = "stop_id,stop_name,stop_lat,stop_lon\n" + "\n".join([
            "a,A,52.0,21.0", "b,B,52.0,22.0", "c,C,53.0,22.0", "d,D,53.0,21.0",
            "e,E,52.5,21.5", "f,F,,", "g,G,0,0"]) + "\n"
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "feed.zip"
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr("stops.txt", stops)
            ring = _record_coverage(path)["coverage_hull"]
            self.assertEqual(ring[0], ring[-1])
            self.assertEqual({tuple(point) for point in ring}, {(21.0, 52.0), (22.0, 52.0), (22.0, 53.0), (21.0, 53.0)})
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr("stops.txt", "stop_id,stop_lat,stop_lon\na,52,21\nb,52,22\n")
            self.assertIsNone(_record_coverage(path)["coverage_hull"])

    def test_backfill_adds_hull_keeping_snapshot_and_rejects_changed_archive(self):
        stops = "stop_id,stop_lat,stop_lon\na,52,21\nb,52,22\nc,53,22\n"
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            snapshot = root / "snapshots" / ("a" * 32)
            snapshot.mkdir(parents=True)
            archive = snapshot / "warsaw.gtfs.zip"
            with zipfile.ZipFile(archive, "w") as zipped:
                zipped.writestr("stops.txt", stops)
            sha = hashlib.sha256(archive.read_bytes()).hexdigest()
            manifest = {"snapshot_id": "a" * 32, "sources": [
                {"id": "osm", "kind": "osm"}, {"id": "warsaw", "kind": "static-gtfs", "sha256": sha}]}
            (snapshot / "manifest.json").write_text(json.dumps(manifest))
            (root / "current").symlink_to(Path("snapshots") / ("a" * 32))
            self.assertEqual(backfill(root), ["warsaw"])
            stored = json.loads((snapshot / "manifest.json").read_text())
            self.assertEqual(stored["snapshot_id"], "a" * 32)
            self.assertEqual(stored["sources"][1]["coverage_hull"][0], stored["sources"][1]["coverage_hull"][-1])
            self.assertNotIn("coverage_hull", stored["sources"][0])
            self.assertEqual(backfill(root), [])
            stored["sources"][1]["sha256"] = "0" * 64
            del stored["sources"][1]["coverage_hull"]
            (snapshot / "manifest.json").chmod(0o644)
            (snapshot / "manifest.json").write_text(json.dumps(stored))
            with self.assertRaises(ValueError):
                backfill(root)
    def test_rejects_bad_columns_and_missing_required_attribution(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "feed.zip"
            with zipfile.ZipFile(io.BytesIO(fixture_gtfs())) as original:
                with zipfile.ZipFile(path, "w") as archive:
                    for name in original.namelist():
                        archive.writestr(name, b"id\n1\n" if name == "routes.txt" else original.read(name))
            with self.assertRaisesRegex(ValueError, "Missing required columns"):
                _validate_gtfs(path)
            path.write_bytes(fixture_gtfs())
            with self.assertRaisesRegex(ValueError, "Missing attributions.txt"):
                _validate_gtfs(path, {"id": "test", "attribution_file": "attributions.txt"})

    def test_retains_complete_feed_attribution(self):
        attribution = "organization_name,attribution_url\nFixture Transit,https://example.test\nFixture Author,https://example.test\n"
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "feed.zip"
            with zipfile.ZipFile(io.BytesIO(fixture_gtfs())) as original:
                with zipfile.ZipFile(path, "w") as archive:
                    for name in original.namelist():
                        archive.writestr(name, original.read(name))
                    archive.writestr("attributions.txt", attribution)
            source = {"id": "city", "attribution_file": "attributions.txt",
                      "required_attributions": ["Fixture Transit", "Fixture Author"]}
            self.assertEqual(_validate_gtfs(path, source)["feed_attributions"], attribution)

    def test_rejects_urls_with_credentials_or_nonstandard_port(self):
        for url in ("https://user@mkuran.pl/feed.zip", "https://mkuran.pl:8443/feed.zip"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                _validate_url(url)

    def test_rejects_archive_with_oversized_nested_member(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "feed.zip"
            with zipfile.ZipFile(io.BytesIO(fixture_gtfs())) as original:
                with zipfile.ZipFile(path, "w") as archive:
                    for name in original.namelist():
                        archive.writestr(name, original.read(name))
                    archive.writestr("nested/extra.txt", b"x" * 4096)
            with patch("refresh.MAX_GTFS_UNCOMPRESSED_BYTES", 2048):
                with self.assertRaisesRegex(ValueError, "expands beyond"):
                    _validate_gtfs(path)

    def test_publishes_manifest_with_checksums(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            config = root / "sources.json"
            config.write_text(json.dumps({
                "schema_version": 1,
                "osm": {"id": "osm", "url": "https://download.geofabrik.de/test.pbf", "source_page": "https://download.geofabrik.de/", "license": "ODbL", "attribution": "OSM"},
                "gtfs": [{"id": "fixture", "url": "https://mkuran.pl/fixture.zip", "license": "CC0", "attribution": "fixture"}],
            }))

            def downloader(url, destination, maximum):
                content = b"\x00\x00\x00\x0b\x0a\x09OSMHeader" if url.endswith(".pbf") else fixture_gtfs()
                destination.write_bytes(content)
                import hashlib
                return {"source_url": url, "final_url": url, "retrieved_at": "2026-01-01T00:00:00+00:00",
                        "size_bytes": len(content), "sha256": hashlib.sha256(content).hexdigest()}

            manifest = refresh(config, root / "published", downloader)
            current = root / "published" / "current"
            self.assertEqual(json.loads((current / "manifest.json").read_text())["snapshot_id"], manifest["snapshot_id"])
            self.assertEqual(len(manifest["sources"]), 2)
            self.assertEqual(current.resolve().stat().st_mode & 0o755, 0o755)
            self.assertEqual((current / "manifest.json").stat().st_mode & 0o444, 0o444)

    def test_expired_feed_is_kept_with_validity_dates(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            config = root / "sources.json"
            config.write_text(json.dumps({
                "schema_version": 1,
                "osm": {"id": "osm", "url": "https://download.geofabrik.de/test.pbf", "source_page": "https://download.geofabrik.de/", "license": "ODbL", "attribution": "OSM"},
                "gtfs": [{"id": "old", "url": "https://mkuran.pl/old.zip", "license": "CC0", "attribution": "fixture"}],
            }))

            def downloader(url, destination, maximum):
                content = b"\x00\x00\x00\x0b\x0a\x09OSMHeader" if url.endswith(".pbf") else fixture_gtfs("20200102")
                destination.write_bytes(content)
                import hashlib
                return {"source_url": url, "final_url": url, "retrieved_at": "2026-01-01T00:00:00+00:00",
                        "size_bytes": len(content), "sha256": hashlib.sha256(content).hexdigest()}

            with patch("sys.stderr", new_callable=io.StringIO) as stderr:
                manifest = refresh(config, root / "published", downloader)
            self.assertIn("old expired on 2020-01-02", stderr.getvalue())
            feed = next(item for item in manifest["sources"] if item["id"] == "old")
            self.assertEqual(feed["service_valid_to"], "2020-01-02")

    def test_failed_refresh_keeps_current_pointer(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            config = root / "sources.json"
            config.write_text(json.dumps({
                "schema_version": 1,
                "osm": {"id": "osm", "url": "https://download.geofabrik.de/test.pbf", "source_page": "https://download.geofabrik.de/", "license": "ODbL", "attribution": "OSM"},
                "gtfs": [{"id": "fixture", "url": "https://mkuran.pl/fixture.zip", "license": "CC0", "attribution": "fixture"}],
            }))
            destination = root / "published"

            def good(url, path, maximum):
                content = b"\x00\x00\x00\x0b\x0a\x09OSMHeader" if url.endswith(".pbf") else fixture_gtfs()
                path.write_bytes(content)
                import hashlib
                return {"source_url": url, "final_url": url, "retrieved_at": "now", "size_bytes": len(content),
                        "sha256": hashlib.sha256(content).hexdigest()}

            refresh(config, destination, good)
            old_target = (destination / "current").resolve()

            def fail(url, path, maximum):
                if url.endswith(".pbf"):
                    path.write_bytes(b"bad")
                else:
                    raise OSError("fixture failure")
                import hashlib
                content = path.read_bytes()
                return {"source_url": url, "final_url": url, "retrieved_at": "now", "size_bytes": len(content),
                        "sha256": hashlib.sha256(content).hexdigest()}

            with self.assertRaises((ValueError, OSError)):
                refresh(config, destination, fail)
            self.assertEqual((destination / "current").resolve(), old_target)


COMPONENT_DIR = Path(__file__).resolve().parent
REGIONAL_IDS = {"radom-mzdik", "siedlce-mpk", "grodzisk-gpa"}


def load_registry(name):
    return json.loads((COMPONENT_DIR / name).read_text(encoding="utf-8"))


class RegionalFeedTests(unittest.TestCase):
    def test_allows_only_the_approved_regional_hosts(self):
        for url in ("https://mzdik.pl/GTFS/GTFS.zip", "https://www.mzdik.pl/GTFS/GTFS.zip",
                    "https://ftp.mpk.siedlce.pl/GTFS-ST/GTFS.zip",
                    "https://api.odt.org.pl/feed/55/google_transit.zip"):
            with self.subTest(url=url):
                _validate_url(url)
        for url in ("http://mzdik.pl/GTFS/GTFS.zip", "https://odt.org.pl/feed.zip",
                    "https://evil.mzdik.pl.example/GTFS.zip", "https://github.com/x/zyrardow.zip"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                _validate_url(url)

    def test_shipped_registries_carry_regional_feeds_with_truthful_notices(self):
        for name in ("sources.json", "sources-local-full.json"):
            config = load_registry(name)
            _validate_sources_config(config)
            feeds = {feed["id"]: feed for feed in config["gtfs"]}
            self.assertTrue(REGIONAL_IDS <= set(feeds), name)
            self.assertNotIn("zyrardow", " ".join(feeds))
            for feed_id in REGIONAL_IDS:
                feed = feeds[feed_id]
                self.assertIn("14 gru 2026", feed["approval_note"])
                self.assertIn("właściciel", feed["approval_note"])
                self.assertIn("przetworz", feed["attribution"])
            radom = feeds["radom-mzdik"]
            self.assertIn("Miejski Zarząd Dróg i Komunikacji w Radomiu", radom["attribution"])
            self.assertIn("aktualizacji", radom["attribution"])
            self.assertTrue(radom["terms_url"].endswith("Regulamin-bazy-rozkladow-2026-07.pdf"))
            self.assertTrue(radom["require_last_modified"])
            self.assertTrue(all(feeds[feed_id]["optional"] for feed_id in REGIONAL_IDS))
            self.assertIn("Siedlcach", feeds["siedlce-mpk"]["attribution"])
            self.assertIn("nie opublikował", feeds["siedlce-mpk"]["license"])
            gpa = feeds["grodzisk-gpa"]
            self.assertIn("gpagrodzisk.pl", gpa["attribution"])
            self.assertNotIn("gpa.grodzisk.pl", gpa["attribution"])
            self.assertIn("kiedyPrzyjedzie.pl", gpa["attribution"])
            self.assertIn("Otwarte Dane Transportowe", gpa["attribution"])

    def test_default_registry_lists_exactly_the_approved_feeds(self):
        ids = {feed["id"] for feed in load_registry("sources.json")["gtfs"]}
        self.assertEqual(ids, {"wkd"} | REGIONAL_IDS)

    def test_manifest_records_terms_note_and_upstream_last_modified(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            config = root / "sources.json"
            config.write_text(json.dumps({
                "schema_version": 1,
                "osm": {"id": "osm", "url": "https://download.geofabrik.de/test.pbf", "source_page": "https://download.geofabrik.de/", "license": "ODbL", "attribution": "OSM"},
                "gtfs": [{"id": "city", "url": "https://mzdik.pl/GTFS/GTFS.zip", "license": "Regulamin", "attribution": "Miasto",
                          "terms_url": "https://example.test/terms.pdf", "approval_note": "Decyzja właściciela"}],
            }))

            def downloader(url, destination, maximum):
                content = b"\x00\x00\x00\x0b\x0a\x09OSMHeader" if url.endswith(".pbf") else fixture_gtfs()
                destination.write_bytes(content)
                import hashlib
                return {"source_url": url, "final_url": url, "retrieved_at": "2026-01-01T00:00:00+00:00",
                        "size_bytes": len(content), "sha256": hashlib.sha256(content).hexdigest(),
                        "source_last_modified": "Wed, 09 Dec 2026 10:00:00 GMT"}

            manifest = refresh(config, root / "published", downloader)
            feed = next(item for item in manifest["sources"] if item["id"] == "city")
            self.assertEqual(feed["terms_url"], "https://example.test/terms.pdf")
            self.assertEqual(feed["approval_note"], "Decyzja właściciela")
            self.assertEqual(feed["source_last_modified"], "Wed, 09 Dec 2026 10:00:00 GMT")

    def test_refresh_fails_when_required_last_modified_is_missing(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            config = root / "sources.json"
            config.write_text(json.dumps({
                "schema_version": 1,
                "osm": {"id": "osm", "url": "https://download.geofabrik.de/test.pbf", "source_page": "https://download.geofabrik.de/", "license": "ODbL", "attribution": "OSM"},
                "gtfs": [{"id": "city", "url": "https://mzdik.pl/GTFS/GTFS.zip", "license": "Regulamin", "attribution": "Miasto",
                          "require_last_modified": True}],
            }))

            def downloader(url, destination, maximum):
                content = b"\x00\x00\x00\x0b\x0a\x09OSMHeader" if url.endswith(".pbf") else fixture_gtfs()
                destination.write_bytes(content)
                import hashlib
                return {"source_url": url, "final_url": url, "retrieved_at": "2026-01-01T00:00:00+00:00",
                        "size_bytes": len(content), "sha256": hashlib.sha256(content).hexdigest()}

            with self.assertRaisesRegex(ValueError, "Last-Modified"):
                refresh(config, root / "published", downloader)
            self.assertFalse((root / "published" / "current").exists())

    def test_failing_optional_feed_does_not_block_other_feeds(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            config = root / "sources.json"
            gtfs = [{"id": "wkd", "url": "https://mkuran.pl/wkd.zip", "license": "CC0", "attribution": "WKD"},
                    {"id": "city", "url": "https://mzdik.pl/GTFS/GTFS.zip", "license": "L", "attribution": "A", "optional": True}]
            config.write_text(json.dumps({
                "schema_version": 1,
                "osm": {"id": "osm", "url": "https://download.geofabrik.de/test.pbf", "source_page": "https://download.geofabrik.de/", "license": "ODbL", "attribution": "OSM"},
                "gtfs": gtfs,
            }))

            def downloader(url, destination, maximum):
                if "mzdik" in url:
                    destination.write_bytes(b"not a zip")
                    content = b"not a zip"
                else:
                    content = b"\x00\x00\x00\x0b\x0a\x09OSMHeader" if url.endswith(".pbf") else fixture_gtfs()
                    destination.write_bytes(content)
                import hashlib
                return {"source_url": url, "final_url": url, "retrieved_at": "now", "size_bytes": len(content),
                        "sha256": hashlib.sha256(content).hexdigest()}

            with patch("sys.stderr", new_callable=io.StringIO) as stderr:
                manifest = refresh(config, root / "published", downloader)
            self.assertEqual({item["id"] for item in manifest["sources"]}, {"osm", "wkd"})
            self.assertIn("optional GTFS feed city skipped", stderr.getvalue())
            self.assertFalse((root / "published" / "current" / "city.gtfs.zip").exists())

            gtfs[1].pop("optional")
            config.write_text(json.dumps({
                "schema_version": 1,
                "osm": {"id": "osm", "url": "https://download.geofabrik.de/test.pbf", "source_page": "https://download.geofabrik.de/", "license": "ODbL", "attribution": "OSM"},
                "gtfs": gtfs,
            }))
            with self.assertRaises(Exception):
                refresh(config, root / "published2", downloader)

    def test_download_reports_last_modified_header(self):
        class Response:
            headers = {"Last-Modified": "Wed, 09 Dec 2026 10:00:00 GMT"}

            def __init__(self):
                self.chunks = [b"data", b""]

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def geturl(self):
                return "https://www.mzdik.pl/GTFS/GTFS.zip"

            def read(self, size):
                return self.chunks.pop(0)

        class Opener:
            def open(self, request, timeout):
                return Response()

        with tempfile.TemporaryDirectory() as temporary, \
                patch("refresh.urllib.request.build_opener", return_value=Opener()):
            result = _download("https://mzdik.pl/GTFS/GTFS.zip", Path(temporary) / "feed.zip", 1024)
        self.assertEqual(result["source_last_modified"], "Wed, 09 Dec 2026 10:00:00 GMT")
        self.assertEqual(result["final_url"], "https://www.mzdik.pl/GTFS/GTFS.zip")


if __name__ == "__main__":
    unittest.main()
