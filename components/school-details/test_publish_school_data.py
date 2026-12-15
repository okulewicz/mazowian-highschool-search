import json
import os
import tempfile
import unittest

import publish_school_data as pub
import test_warsaw_artifacts as fx
import warsaw_artifacts as wa


def write_inputs(directory, plan=True, points=True):
    for name, data, wanted in (("plan.json", fx.parsed_plan(), plan), ("points.json", fx.parsed_points(), points)):
        if wanted:
            with open(os.path.join(directory, name), "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)


def make_source(directory):
    schools, classes, _ = fx.build()
    wa.write_json(os.path.join(directory, "schools.json"), schools)
    wa.write_json(os.path.join(directory, "classes.json"), classes)
    return schools, classes


class PublishTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.source = os.path.join(self.tmp.name, "src")
        self.root = os.path.join(self.tmp.name, "data")
        os.makedirs(self.source)
        os.makedirs(self.root)
        make_source(self.source)
        self.current = os.path.join(self.root, "school-data", "current")

    def test_refuses_without_the_local_use_flag(self):
        with self.assertRaises(PermissionError):
            pub.publish(self.source, self.root, local_use_only=False)
        self.assertFalse(os.path.exists(self.current))

    def test_publishes_atomically_with_manifest(self):
        version = pub.publish(self.source, self.root, local_use_only=True)
        self.assertEqual(os.readlink(self.current), os.path.join("versions", version))
        with open(os.path.join(self.current, "manifest.json"), encoding="utf-8") as f:
            manifest = json.load(f)
        self.assertIsNone(manifest["distribution"])
        self.assertEqual(manifest["files"]["schools.json"]["records"], 5)
        self.assertIn("warsaw-plan-2026-2027", manifest["sources"])
        self.assertTrue(os.path.exists(os.path.join(self.current, "classes.json")))
        self.assertEqual(os.stat(self.current).st_mode & 0o755, 0o755)
        self.assertFalse([n for n in os.listdir(os.path.join(self.root, "school-data")) if n.startswith(".")])

    def test_unchanged_content_publishes_nothing_new(self):
        first = pub.publish(self.source, self.root, local_use_only=True)
        self.assertEqual(pub.publish(self.source, self.root, local_use_only=True), first)
        self.assertEqual(len(os.listdir(os.path.join(self.root, "school-data", "versions"))), 1)

    def test_new_version_keeps_previous_and_prunes_older(self):
        versions = []
        for index in range(3):
            schools, _ = make_source(self.source)
            schools["records"][0]["name"] = "Zmieniona nazwa %d" % index
            wa.write_json(os.path.join(self.source, "schools.json"), schools)
            versions.append(pub.publish(self.source, self.root, local_use_only=True))
        base = os.path.join(self.root, "school-data")
        self.assertEqual(os.readlink(os.path.join(base, "current")), os.path.join("versions", versions[2]))
        self.assertEqual(os.readlink(os.path.join(base, "previous")), os.path.join("versions", versions[1]))
        self.assertEqual(sorted(os.listdir(os.path.join(base, "versions"))), sorted(versions[1:]))

    def test_invalid_data_leaves_current_untouched(self):
        good = pub.publish(self.source, self.root, local_use_only=True)
        classes = wa.read_json(os.path.join(self.source, "classes.json"))
        classes["records"][0]["school_year"] = "bad"
        wa.write_json(os.path.join(self.source, "classes.json"), classes)
        with self.assertRaises(ValueError):
            pub.publish(self.source, self.root, local_use_only=True)
        self.assertEqual(os.readlink(self.current), os.path.join("versions", good))
        self.assertEqual(os.listdir(os.path.join(self.root, "school-data", "versions")), [good])
        self.assertFalse([n for n in os.listdir(os.path.join(self.root, "school-data")) if n.startswith(".")])

    def test_missing_file_is_an_error(self):
        os.remove(os.path.join(self.source, "classes.json"))
        with self.assertRaises(FileNotFoundError):
            pub.publish(self.source, self.root, local_use_only=True)

    def test_refuses_source_restrictions_instead_of_discarding_them(self):
        classes = wa.read_json(os.path.join(self.source, "classes.json"))
        classes["records"][0]["distribution"] = "local-only"
        wa.write_json(os.path.join(self.source, "classes.json"), classes)
        with self.assertRaisesRegex(ValueError, "unsupported source metadata distribution"):
            pub.publish(self.source, self.root, local_use_only=True)
        self.assertFalse(os.path.exists(self.current))

    def test_refuses_previous_manifest_restrictions(self):
        pub.publish(self.source, self.root, local_use_only=True)
        path = os.path.join(self.current, "manifest.json")
        manifest = wa.read_json(path)
        manifest["source_details"][0]["distribution"] = "local-only"
        wa.write_json(path, manifest)
        with self.assertRaisesRegex(ValueError, "unsupported current source terms"):
            pub.publish(self.source, self.root, local_use_only=True)
        self.assertEqual(wa.read_json(path), manifest)

    def test_manifest_describes_every_source(self):
        pub.publish(self.source, self.root, local_use_only=True)
        with open(os.path.join(self.current, "manifest.json"), encoding="utf-8") as f:
            details = {d["id"]: d for d in json.load(f)["source_details"]}
        plan, points = details["warsaw-plan-2026-2027"], details["warsaw-min-points-2026-2027"]
        self.assertEqual(plan["publisher"], "m.st. Warszawa")
        self.assertEqual(plan["edition"], "2026/2027")
        self.assertEqual(plan["kind"], "official_public")
        self.assertEqual(plan["terms_status"], "unconfirmed")
        self.assertIsNone(plan["distribution"])
        self.assertEqual(plan["processing"], pub.PROCESSING)
        self.assertEqual(plan["label"], "planu naboru m.st. Warszawy 2026/27")
        self.assertEqual(points["points_kind"], "zakwalifikowani")
        self.assertIn("source_url", plan)
        self.assertIn("retrieved_at", plan)

    def demo_dir(self):
        return os.path.join(os.path.dirname(os.path.abspath(__file__)), "demo")

    def test_demo_sources_are_marked_synthetic(self):
        pub.publish(self.demo_dir(), self.root, local_use_only=True, demo=True)
        with open(os.path.join(self.current, "manifest.json"), encoding="utf-8") as f:
            details = json.load(f)["source_details"]
        self.assertTrue(details)
        self.assertEqual({d["terms_status"] for d in details}, {"synthetic"})

    def test_demo_publication_is_flagged_in_the_manifest(self):
        pub.publish(self.demo_dir(), self.root, local_use_only=True, demo=True)
        with open(os.path.join(self.current, "manifest.json"), encoding="utf-8") as f:
            manifest = json.load(f)
        self.assertIs(manifest["demo"], True)
        self.assertIn("syntetyczne", manifest["notice"])

    def test_demo_refuses_non_synthetic_records(self):
        with self.assertRaises(ValueError):
            pub.publish(self.source, self.root, local_use_only=True, demo=True)
        self.assertFalse(os.path.exists(self.current))

    def test_real_publication_has_no_demo_flag(self):
        pub.publish(self.source, self.root, local_use_only=True)
        with open(os.path.join(self.current, "manifest.json"), encoding="utf-8") as f:
            self.assertNotIn("demo", json.load(f))

    def test_cli_publishes_ready_artifacts_only_as_demo(self):
        with self.assertRaises(SystemExit):
            pub.main(["--artifacts", self.demo_dir(), "--data-root", self.root, "--local-use-only"])
        pub.main(["--artifacts", self.demo_dir(), "--demo", "--data-root", self.root, "--local-use-only"])
        self.assertTrue(os.path.exists(os.path.join(self.current, "manifest.json")))


class RunLocalTest(unittest.TestCase):
    def test_refuses_restrictions_in_parser_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_inputs(tmp)
            plan = wa.read_json(os.path.join(tmp, "plan.json"))
            plan["metadata"]["terms_status"] = "confirmed"
            wa.write_json(os.path.join(tmp, "plan.json"), plan)
            with self.assertRaisesRegex(ValueError, "unsupported source metadata terms_status"):
                pub.run_local(tmp, tmp)

    def test_builds_from_parser_output_geocodes_and_publishes(self):
        with tempfile.TemporaryDirectory() as tmp:
            inputs, root = os.path.join(tmp, "in"), os.path.join(tmp, "data")
            os.makedirs(inputs)
            os.makedirs(root)
            write_inputs(inputs)

            def fetch(query):
                return {"features": [{"geometry": {"coordinates": [20.95, 52.23]}, "properties": {
                    "name": "Testowe Liceum nr 1", "osm_key": "amenity", "osm_value": "school",
                    "osm_type": "N", "osm_id": 5, "city": "Warszawa"}}]}

            version = pub.run_local(inputs, root, fetch=fetch)
            current = os.path.join(root, "school-data", "current")
            schools = {s["school_id"]: s for s in wa.read_json(os.path.join(current, "schools.json"))["records"]}
            self.assertEqual(schools["wola-testowe-liceum-nr-1"]["geocode_status"], "matched")
            self.assertEqual(schools["wola-technikum-testowe-nr-2"]["geocode_status"], "unknown")
            self.assertTrue(os.readlink(current).endswith(version))
            # second run: ids and coordinates are reused from the published version
            again = pub.run_local(inputs, root, fetch=None)
            reread = {s["school_id"]: s for s in wa.read_json(os.path.join(root, "school-data", "current", "schools.json"))["records"]}
            self.assertEqual(reread["wola-testowe-liceum-nr-1"]["lat"], 52.23)
            self.assertTrue(again)

    def test_no_parser_output_is_an_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(FileNotFoundError):
                pub.run_local(tmp, tmp, fetch=None)

    def test_cli_requires_the_local_use_flag(self):
        with self.assertRaises(SystemExit):
            pub.main(["--input", "x", "--data-root", "y"])


if __name__ == "__main__":
    unittest.main()
