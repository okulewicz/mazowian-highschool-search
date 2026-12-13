import contextlib
import hashlib
import io
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from unittest.mock import patch

from health import check, main

NOW = datetime(2026, 12, 13, 12, 0, tzinfo=timezone.utc)
MAX_AGE = timedelta(days=7)


class GraphHealthTests(unittest.TestCase):
    def _publish(self, root, built_at=NOW - timedelta(days=1), **overrides):
        graph = root / "graphs" / "g1"
        graph.mkdir(parents=True)
        content = b"synthetic-graph"
        (graph / "graph.obj").write_bytes(content)
        manifest = {
            "schema_version": 1, "built_at": built_at.isoformat(), "otp_version": "2.10.0",
            "transport_snapshot_id": "fixture", "inputs": [{"id": "osm", "sha256": "0" * 64}],
            "graph_sha256": hashlib.sha256(content).hexdigest(),
        }
        manifest.update(overrides)
        (graph / "graph-manifest.json").write_text(json.dumps(manifest))
        (root / "active").symlink_to(Path("graphs") / "g1")
        return graph

    def test_missing_without_active_pointer(self):
        with tempfile.TemporaryDirectory() as temporary:
            self.assertEqual(check(Path(temporary), NOW, MAX_AGE)[0], "missing")

    def test_ok_for_fresh_matching_graph(self):
        with tempfile.TemporaryDirectory() as temporary:
            self._publish(Path(temporary))
            self.assertEqual(check(Path(temporary), NOW, MAX_AGE)[0], "ok")

    def test_stale_graph_is_distinct_from_invalid(self):
        with tempfile.TemporaryDirectory() as temporary:
            self._publish(Path(temporary), built_at=NOW - timedelta(days=8))
            self.assertEqual(check(Path(temporary), NOW, MAX_AGE)[0], "stale")

    def test_invalid_when_graph_or_manifest_is_unusable(self):
        cases = {
            "checksum": lambda graph: (graph / "graph.obj").write_bytes(b"tampered"),
            "manifest": lambda graph: (graph / "graph-manifest.json").write_text("{"),
            "graph file": lambda graph: (graph / "graph.obj").unlink(),
        }
        for name, damage in cases.items():
            with self.subTest(name), tempfile.TemporaryDirectory() as temporary:
                damage(self._publish(Path(temporary)))
                self.assertEqual(check(Path(temporary), NOW, MAX_AGE)[0], "invalid")

    def test_invalid_for_naive_timestamp_and_dangling_pointer(self):
        with tempfile.TemporaryDirectory() as temporary:
            self._publish(Path(temporary), built_at=datetime(2026, 12, 12))
            self.assertEqual(check(Path(temporary), NOW, MAX_AGE)[0], "invalid")
        with tempfile.TemporaryDirectory() as temporary:
            (Path(temporary) / "active").symlink_to("graphs/gone")
            self.assertEqual(check(Path(temporary), NOW, MAX_AGE)[0], "invalid")

    def test_command_reports_unavailable_graph_as_json_with_distinct_exit_code(self):
        with tempfile.TemporaryDirectory() as temporary:
            arguments = ["health", "--routing-root", temporary, "--max-age-days", "7"]
            output = io.StringIO()
            with patch("sys.argv", arguments), contextlib.redirect_stdout(output):
                with self.assertRaises(SystemExit) as raised:
                    main()
            self.assertEqual(raised.exception.code, 2)
            result = json.loads(output.getvalue())
            self.assertEqual(result["status"], "missing")
            self.assertIn("No active graph", result["detail"])


if __name__ == "__main__":
    unittest.main()
