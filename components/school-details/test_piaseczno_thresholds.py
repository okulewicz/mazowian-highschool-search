import os
import tempfile
import unittest

import piaseczno_thresholds as pts
import publish_school_data as pub
import test_warsaw_artifacts as fx
from warsaw_artifacts import read_json, write_json

STAMP = "2026-12-15T12:00:00Z"
COUNTY = [
    ["Punktacja w rekrutacji zasadniczej na rok szkolny 2024/2025"],
    ["do szkół ponadpodstawowych prowadzonych przez powiat piaseczyński"],
    ["Miejscowość", "Typ szkoły", "Szkoła", "Ulica", "Typ oddziału", "Zawód / klasa",
     "minimalna liczba punktów ", "średnia liczba punktów", "maksymalna liczba punktów"],
    ["Piaseczno", "LO", "Nazwa archiwalna", "ul.Testowa 12", "O", "profil X", 111.05, 131.3, 144.8],
    ["Piaseczno", "LO", "Nazwa archiwalna", "ul.Testowa 12", "O", "profil X", 116, 132, 145],
]


class ThresholdsTest(unittest.TestCase):
    def test_county_preserves_duplicate_labels_and_never_uses_mean_as_median(self):
        archive = pts.import_thresholds("county", COUNTY, STAMP)
        school = {"school_id": "frozen-id", "powiat": pts.POWIAT, "name": "Nazwa aktualna",
                  "city": "Piaseczno", "street": "ul. Testowa", "number": "12", "school_type": "LO"}
        other = {**school, "school_id": "same-complex-technikum", "school_type": "technikum"}
        schools = {"records": [school, other]}
        classes = {"records": [], "sources": []}
        merged = pts.merge(archive, schools, classes)
        first, second = merged["records"]
        self.assertEqual((first["school_id"], first["school_year"], first["points_kind"]),
                         ("frozen-id", "2024/2025", "zakwalifikowani"))
        self.assertEqual((first["min_points"], first["median_points"], first["max_points"]), (111.05, None, 144.8))
        self.assertIsNone(first["points_scale"])
        self.assertNotEqual(first["class_id"], second["class_id"])
        self.assertEqual(pts.merge(archive, schools, merged), merged)
        with self.assertRaisesRegex(ValueError, "missing or ambiguous"):
            pts.merge(archive, {"records": [school, {**school, "school_id": "other-lo"}]}, classes)
        for flag in ("ambiguous_key", "possible_rename"):
            with self.subTest(flag=flag), self.assertRaisesRegex(ValueError, f"unresolved school identity.*{flag}"):
                pts.merge(archive, {"records": [{**school, "flags": [flag]}]}, classes)

    def test_county_rejects_unexpected_columns_and_reports_bad_rows(self):
        with self.assertRaisesRegex(ValueError, "worksheet"):
            pts.county_rows([*COUNTY[:2], ["niepoprawny nagłówek"], COUNTY[3]])
        bad = [*COUNTY[3][:6], 150, 100, 120]
        archive = pts.import_thresholds("county", [*COUNTY[:4], bad, bad[:-1], [*bad, ""], COUNTY[4]], STAMP)
        self.assertEqual(archive["unparsed"], [
            {"source_row": 5, "reason": "min/mean/max out of order"},
            {"source_row": 6, "reason": "expected 9 cells, got 8"},
            {"source_row": 7, "reason": "expected 9 cells, got 10"},
        ])
        self.assertEqual(len(archive["records"]), 2)
        with self.assertRaisesRegex(ValueError, "unparsed"):
            pts.merge(archive, {"records": []}, {"records": [], "sources": []})

    def test_school_reads_only_admitted_minima_and_keeps_languages_separate(self):
        html = ("<p>Minimalna liczba punktów kandydatów przyjętychdo klas w roku <strong>2025/2026</strong></p>"
                "<p>Technik testowy – 121,2<br>Technik drugi: klasa z&nbsp;językiem czeskim - 119,05, "
                "z językiem włoskim: 131,30\u200b</p><p>Przedmioty punktowane 2026/2027: 181</p>")
        archive = pts.import_thresholds("school", html, STAMP)
        self.assertFalse(archive["unparsed"])
        values = [row["class"] for row in archive["records"]]
        self.assertEqual([(r["min_points"], r["language_track_raw"]) for r in values],
                         [(121.2, None), (119.05, "z językiem czeskim"), (131.3, "z językiem włoskim")])
        self.assertEqual({(r["points_year"], r["points_kind"]) for r in values}, {(2025, "przyjeci")})
        with self.assertRaisesRegex(ValueError, "heading"):
            pts.school_rows(html.replace("przyjętych", "zakwalifikowanych"))

    def test_school_reports_invalid_number_without_publishing_partial_language_group(self):
        html = ("<p>Minimalna liczba punktów kandydatów przyjętych do klas w roku 2025/2026</p>"
                "<p>Technik pierwszy: klasa z językiem czeskim - 119,05, z językiem włoskim - "
                + "9" * 320 + "<br>Technik drugi - 122</p>")
        rows, unparsed = pts.school_rows(html)
        self.assertEqual([row["class"]["profession_raw"] for row in rows], ["Technik drugi"])
        self.assertEqual(unparsed[0]["source_row"], 1)
        self.assertIn("invalid points", unparsed[0]["reason"])

    def test_threshold_only_publication_preserves_current_classes_and_is_atomic(self):
        schools, classes, _ = fx.build()
        schools["records"].append({**schools["records"][0], "school_id": "frozen-id", "city": "Piaseczno",
                                   "district": None, "powiat": pts.POWIAT, "street": "Testowa",
                                   "number": "12", "school_type": "LO"})
        with tempfile.TemporaryDirectory() as root:
            seed = os.path.join(root, "seed")
            inputs = os.path.join(root, "inputs")
            os.makedirs(seed)
            os.makedirs(os.path.join(inputs, "thresholds"))
            write_json(os.path.join(seed, "schools.json"), schools)
            write_json(os.path.join(seed, "classes.json"), classes)
            pub.publish(seed, root, local_use_only=True)
            archive = pts.import_thresholds("county", COUNTY, STAMP)
            path = os.path.join(inputs, "thresholds", "county.json")
            write_json(path, archive)
            version = pub.run_local(inputs, root)
            current = os.path.join(root, "school-data", "current")
            published = read_json(os.path.join(current, "classes.json"))
            self.assertEqual(published["records"][:len(classes["records"])], classes["records"])
            self.assertEqual(len(published["records"]), len(classes["records"]) + 2)
            write_json(path, {**archive, "records": []})
            with self.assertRaises(ValueError):
                pub.run_local(inputs, root)
            self.assertTrue(os.readlink(current).endswith(version))
