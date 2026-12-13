import csv
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from refresh import _validate_gtfs, _validate_url, refresh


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


if __name__ == "__main__":
    unittest.main()
