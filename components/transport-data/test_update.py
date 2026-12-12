import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import update


class UpdateTests(unittest.TestCase):
    def test_schedule_uses_last_success(self):
        now = datetime(2026, 12, 12, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as temporary:
            stamp = Path(temporary) / "stamp.json"
            self.assertTrue(update.due(now, stamp))
            stamp.write_text(json.dumps({"completed_at": (now - timedelta(days=6)).isoformat()}))
            self.assertFalse(update.due(now, stamp))
            self.assertTrue(update.due(now + timedelta(days=1), stamp))

    def test_failed_graph_keeps_old_map_and_does_not_restart(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "tiles/versions/old").mkdir(parents=True)
            (root / "tiles/versions/new").mkdir()
            (root / "tiles/current").symlink_to("versions/old")
            (root / "routing/graphs/old").mkdir(parents=True)
            (root / "routing/active").symlink_to("graphs/old")
            snapshot = {
                "snapshot_id": "a" * 32,
                "sources": [{"kind": "osm", "sha256": "b" * 64,
                             "source_url": "https://example.test/data",
                             "retrieved_at": "2026-01-01T00:00:00Z"}],
            }

            def activate_new_map(*args):
                (root / "tiles/current").unlink()
                (root / "tiles/current").symlink_to("versions/new")

            with patch.object(update, "DATA", root), patch.object(update, "STAMP", root / "last-success.json"), \
                    patch.object(update, "refresh", return_value=snapshot), \
                    patch.object(update, "run_generation", side_effect=activate_new_map), \
                    patch.object(update, "build", side_effect=RuntimeError("failed")), \
                    patch.object(update, "publish_snapshot") as publish, \
                    patch.object(update, "restart_otp") as restart:
                with self.assertRaisesRegex(RuntimeError, "failed"):
                    update.update()
                publish.assert_not_called()
                restart.assert_not_called()
            self.assertEqual(os.readlink(root / "tiles/current"), "versions/old")
            self.assertEqual(os.readlink(root / "routing/active"), "graphs/old")
            self.assertFalse((root / "last-success.json").exists())


if __name__ == "__main__":
    unittest.main()
