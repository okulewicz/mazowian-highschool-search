import json
import os
import tempfile
import unittest

import schema_check
import warsaw_artifacts as wa
import warsaw_plan as wp
import warsaw_thresholds as wt

TITLE = ("Plan naboru do klas pierwszych szkol ponadpodstawowych na rok szkolny 2026/2027",) + (None,) * 7
HEADER = (
    "Dzielnica", "Typ szkoły", "Nazwa szkoły", "Ulica", "Typ oddziału",
    "Zawód lub język w oddziałach dwujęzycznych", "Plan naboru na rok szkolny 2026/2027", None,
)
HEADER2 = (None, "typ", None, None, None, None, "Liczba oddziałów", "liczba miejsc")
PLAN_ROWS = [
    TITLE, HEADER, HEADER2,
    ("Wola", "LO", "Testowe Liceum nr 1", "Przykładowa", "O", None, 1, 32),
    ("Wola", "LO", "Testowe Liceum nr 1", "Przykładowa", "D", "angielski", 0.5, 16),
    ("Wola", "T", "Technikum Testowe nr 2", "Druga", "O", "Technik programista", 2, 60),
    ("Wola", "T", "Technikum Testowe nr 2", "Druga", "PW", "Technik programista", 1, None),
    ("Ursynów", "BS I st.", "Branżowa Testowa nr 3", None, "O", "Kucharz", 1, 28),
    ("Ursynów", "LO", "Liceum Tylko w Planie", "Trzecia", "O", None, 1, 30),
]
POINTS_TEXT = """1 Wola Testowe Liceum nr 1 1A - (O) - mat, geo, ang (ang - niem) ogólnodostępny 150,50 190,00 171,25
2 Wola Testowe Liceum nr 1 1B - (S) - mat, fiz, ang sportowy 140,00 Laureat 150,00
3 Wola Technikum Testowe nr 2 1T - (T) - Technik programista - mat (ang - niem) ogólnodostępny 0 130,00 125,00
4 Ursynów Liceum Tylko w Punktach 1A - (O) - pol, hist, ang (ang - niem) ogólnodostępny 100,00 110,00 105,00
5 Ursynów Liceum Tylko w Punktach 1A - (O) - pol, hist, ang (ang - niem) ogólnodostępny 101,00 111,00 106,00
 Minimalna liczba punktów, z jaką kandydaci zostali zakwalifikowani do przyjęcia na rok szk. 2026/2027
Data przygotowania raportu: 20.07.2026
"""
NOW = "2026-12-14T10:00:00Z"


def parsed_plan():
    records, unparsed, meta = wp.parse_rows(PLAN_ROWS)
    meta.update(source_url="https://example.invalid/plan.xlsx", retrieved_at="2026-12-13T10:00:00Z")
    return {"metadata": meta, "records": records, "unparsed": unparsed}


def parsed_points():
    records, unparsed = wt.parse_text(POINTS_TEXT)
    return {"metadata": wt.extract_metadata(POINTS_TEXT), "records": records, "unparsed": unparsed}


def build(**kwargs):
    return wa.build(parsed_plan(), parsed_points(), generated_at=NOW, **kwargs)


class BuildTest(unittest.TestCase):
    def setUp(self):
        self.schools_doc, self.classes_doc, self.report = build()
        self.schools = {s["school_id"]: s for s in self.schools_doc["records"]}
        self.classes = self.classes_doc["records"]

    def test_output_validates_against_the_contract_schemas(self):
        self.assertEqual(schema_check.validate(self.schools_doc, schema_check.load_schema("schools")), [])
        self.assertEqual(schema_check.validate(self.classes_doc, schema_check.load_schema("classes")), [])

    def test_envelope(self):
        for doc in (self.schools_doc, self.classes_doc):
            self.assertEqual(doc["schema_version"], 1)
            self.assertEqual(doc["generated_at"], NOW)
            self.assertEqual(doc["sources"], ["warsaw-plan-2026-2027", "warsaw-min-points-2026-2027"])

    def test_school_ids_and_plan_fields(self):
        school = self.schools["wola-testowe-liceum-nr-1"]
        self.assertEqual((school["street"], school["school_type"], school["district"], school["city"]),
                         ("Przykładowa", "LO", "Wola", "Warszawa"))
        self.assertIsNone(school["rspo_id"])
        self.assertIsNone(school["lat"])
        self.assertEqual(school["geocode_status"], "unknown")
        self.assertEqual(school["aliases"], [])

    def test_points_only_school_is_created_without_street_or_type(self):
        school = self.schools["ursynow-liceum-tylko-w-punktach"]
        self.assertIsNone(school["street"])
        self.assertIsNone(school["school_type"])

    def test_points_only_school_with_several_classes_is_not_flagged_against_itself(self):
        self.assertEqual(self.schools["ursynow-liceum-tylko-w-punktach"]["flags"], [])

    def test_unique_name_match_without_address_is_not_flagged(self):
        self.assertEqual(self.schools["wola-testowe-liceum-nr-1"]["flags"], [])
        self.assertEqual(self.schools["ursynow-liceum-tylko-w-planie"]["flags"], [])

    def test_stale_ambiguous_key_from_the_previous_publication_is_dropped(self):
        stale = [dict(s, flags=["ambiguous_key"]) for s in self.schools_doc["records"]]
        schools_doc, _, report = build(previous_schools=stale, previous_classes=self.classes)
        self.assertEqual({s["school_id"]: s["flags"] for s in schools_doc["records"]}["wola-testowe-liceum-nr-1"], [])
        self.assertEqual(report["ambiguous_key"], [])

    def test_stale_ambiguous_key_of_a_carried_forward_school_is_dropped(self):
        gone = dict(self.schools["wola-testowe-liceum-nr-1"], school_id="wola-zamknieta-szkola", name="Zamknięta Szkoła",
                    source="warsaw-plan-2025-2026", flags=["ambiguous_key", "possible_rename"])
        other = dict(gone, school_id="piaseczno-szkola", source="omikron-powiat-piaseczynski-2026-2027")
        schools_doc, _, _ = build(previous_schools=[gone, other])
        flags = {s["school_id"]: s["flags"] for s in schools_doc["records"]}
        self.assertEqual(flags["wola-zamknieta-szkola"], ["possible_rename"])
        self.assertEqual(flags["piaseczno-szkola"], ["ambiguous_key", "possible_rename"])

    def test_points_record_values_and_kind(self):
        first = next(c for c in self.classes if c["class_label_raw"].startswith("1A - (O) - mat"))
        self.assertEqual((first["min_points"], first["max_points"], first["median_points"]), (150.5, 190, 171.25))
        self.assertEqual((first["points_kind"], first["points_year"], first["points_scale"]), ("zakwalifikowani", 2026, 200))
        self.assertEqual(first["extended_subjects"], ["mat", "geo", "ang"])
        self.assertEqual((first["language_track_raw"], first["languages"]), ("ang - niem", ["ang", "niem"]))
        self.assertEqual((first["class_type"], first["school_year"], first["parse_status"]), ("ogolnodostepny", "2026/2027", "parsed"))
        self.assertIsNone(first["seats"])
        self.assertEqual(first["source_kind"], "official_public")

    def test_laureat_is_a_note_not_a_number(self):
        laureate = next(c for c in self.classes if c["class_label_raw"].startswith("1B - (S)"))
        self.assertIsNone(laureate["max_points"])
        self.assertEqual(laureate["points_note"], "max: Laureat")
        self.assertEqual(laureate["parse_status"], "partial")

    def test_zero_threshold_becomes_null_never_zero(self):
        technikum = next(c for c in self.classes if c["class_label_raw"].startswith("1T - (T)"))
        self.assertIsNone(technikum["min_points"])
        self.assertEqual(technikum["max_points"], 130)
        self.assertEqual(technikum["parse_status"], "partial")
        self.assertEqual(technikum["extended_subjects"], ["mat"])
        self.assertEqual((technikum["profession_raw"], technikum["language_track_raw"]), ("Technik programista", "ang - niem"))
        for record in self.classes:
            for name in ("min_points", "max_points", "median_points", "seats", "groups_count"):
                self.assertNotEqual(record.get(name), 0)

    def test_points_name_with_complex_and_patron_matches_the_plan_school(self):
        points = parsed_points()
        points["records"][2]["school"] = "Technikum Testowe nr 2 w Zespole Szkół nr 7 im. Jana Testowego"
        points["records"][3]["school"] = points["records"][4]["school"] = "Liceum Tylko w Planie w Zespole Szkół nr 8"
        schools, classes, report = wa.build(parsed_plan(), points, generated_at=NOW)
        technikum = next(c for c in classes["records"] if c["class_label_raw"].startswith("1T - (T)"))
        self.assertEqual(technikum["school_id"], "wola-technikum-testowe-nr-2")
        self.assertEqual(report["points_names_matched"], [
            ["Ursynów", "Liceum Tylko w Planie w Zespole Szkół nr 8", "Liceum Tylko w Planie"],
            ["Wola", "Technikum Testowe nr 2 w Zespole Szkół nr 7 im. Jana Testowego", "Technikum Testowe nr 2"],
        ])
        self.assertEqual(len(schools["records"]), 4)

    def test_points_name_is_not_mapped_when_two_plan_schools_share_the_short_name(self):
        plan = {"records": [{"district": "Wola", "name": "Liceum im. A"}, {"district": "Wola", "name": "Liceum im. B"}]}
        points = [{"district": "Wola", "school": "Liceum w Zespole Szkół nr 1"}]
        self.assertEqual(wa.points_names(points, plan["records"]), {})
        self.assertEqual(wa.points_names(points, plan["records"][:1]), {("Wola", "Liceum w Zespole Szkół nr 1"): "Liceum im. A"})

    def test_points_above_200_have_no_scale(self):
        points = parsed_points()
        points["records"][0]["max_points"] = 250.5
        _, classes, _ = wa.build(parsed_plan(), points, generated_at=NOW)
        first = next(c for c in classes["records"] if c["class_label_raw"].startswith("1A - (O) - mat"))
        self.assertEqual((first["max_points"], first["points_scale"]), (250.5, None))
        self.assertEqual(first["points_note"], "powyżej 200 pkt: skala nieznana")

    def test_more_than_three_listed_subjects_are_a_pool_not_extended_subjects(self):
        points = parsed_points()
        points["records"][0]["extended_subjects"] = ["pol", "biol", "fra", "hisz", "niem"]
        _, classes, _ = wa.build(parsed_plan(), points, generated_at=NOW)
        self.assertEqual(schema_check.validate(classes, schema_check.load_schema("classes")), [])
        first = next(c for c in classes["records"] if c["class_label_raw"].startswith("1A - (O) - mat"))
        self.assertIsNone(first["extended_subjects"])
        self.assertEqual(first["parse_status"], "partial")

    def test_plan_record_values(self):
        plan = [c for c in self.classes if c["source"] == "warsaw-plan-2026-2027"]
        self.assertEqual(len(plan), 6)
        bilingual = next(c for c in plan if c["class_type"] == "dwujezyczny")
        self.assertEqual((bilingual["groups_count"], bilingual["seats"]), (0.5, 16))
        self.assertEqual((bilingual["bilingual_language"], bilingual["language_track_raw"]), ("angielski", "angielski"))
        self.assertEqual(bilingual["class_label_raw"], "D - angielski")
        self.assertIsNone(bilingual["min_points"])
        self.assertIsNone(bilingual["points_kind"])
        self.assertEqual(bilingual["source_url"], "https://example.invalid/plan.xlsx")
        self.assertEqual(bilingual["id_status"], "confirmed")

    def test_class_type_outside_the_schema_enum_is_null_with_code_kept(self):
        military = next(c for c in self.classes if c.get("class_type_code") == "PW")
        self.assertIsNone(military["class_type"])
        self.assertEqual(military["parse_status"], "partial")
        self.assertIsNone(military["seats"])

    def test_profession_is_kept_raw_for_technikum_and_branzowa(self):
        kucharz = next(c for c in self.classes if c["class_label_raw"] == "O - Kucharz")
        self.assertEqual(kucharz["profession_raw"], "Kucharz")
        self.assertIsNone(kucharz["profession"])

    def test_provisional_only_when_school_has_no_address_or_is_ambiguous(self):
        status = {c["school_id"] + ":" + c["source"]: c["id_status"] for c in self.classes}
        self.assertEqual(status["wola-testowe-liceum-nr-1:warsaw-plan-2026-2027"], "confirmed")
        self.assertEqual(status["wola-testowe-liceum-nr-1:warsaw-min-points-2026-2027"], "confirmed")
        self.assertEqual(status["ursynow-liceum-tylko-w-punktach:warsaw-min-points-2026-2027"], "provisional")

    def test_branzowa_without_street_gets_provisional_status(self):
        kucharz = next(c for c in self.classes if c["class_label_raw"] == "O - Kucharz")
        self.assertEqual(kucharz["id_status"], "provisional")

    def test_plan_class_ids_do_not_depend_on_row_order(self):
        reordered = PLAN_ROWS[:3] + PLAN_ROWS[3:][::-1]
        records, unparsed, meta = wp.parse_rows(reordered)
        _, classes, _ = wa.build({"metadata": meta, "records": records, "unparsed": unparsed}, parsed_points(), generated_at=NOW)
        self.assertEqual({c["class_id"] for c in classes["records"]}, {c["class_id"] for c in self.classes})
        self.assertIn("wola-testowe-liceum-nr-1-2026-2027-plan-d-angielski", {c["class_id"] for c in self.classes})

    def test_class_ids_are_unique_and_stable(self):
        ids = [c["class_id"] for c in self.classes]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertIn("ursynow-liceum-tylko-w-punktach-2026-2027-1A", ids)
        self.assertIn("ursynow-liceum-tylko-w-punktach-2026-2027-1A-2", ids)
        self.assertEqual(ids, [c["class_id"] for c in build()[1]["records"]])

    def test_report_counts_unparsed_rows_without_losing_them(self):
        plan = parsed_plan()
        plan["unparsed"] = [{"row": 99, "reason": "x", "cells": []}]
        points = parsed_points()
        points["unparsed"] = ["12 Wola nieczytelny wiersz"]
        _, _, report = wa.build(plan, points, generated_at=NOW)
        self.assertEqual(report["plan_unparsed"], plan["unparsed"])
        self.assertEqual(report["points_unparsed"], points["unparsed"])
        self.assertEqual(report["schools"], 5)

    def test_points_need_exactly_one_cycle(self):
        points = parsed_points()
        points["metadata"]["admission_cycles"] = []
        with self.assertRaises(ValueError):
            wa.build(None, points, generated_at=NOW)


class HistoryAndIdentityTest(unittest.TestCase):
    def test_second_run_keeps_ids_aliases_geocodes_and_older_years(self):
        schools_doc, classes_doc, _ = build()
        school = next(s for s in schools_doc["records"] if s["school_id"] == "wola-testowe-liceum-nr-1")
        school.update(lat=52.2, lon=20.9, geocode_status="matched", aliases=["Dawna nazwa"], rspo_id="123")
        old = {"class_id": "old", "school_id": school["school_id"], "school_year": "2025/2026", "id_status": "confirmed",
               "class_label_raw": "1A", "source": "warsaw-min-points-2025-2026"}
        classes_doc["records"].append(old)
        again_schools, again_classes, report = wa.build(
            parsed_plan(), parsed_points(), generated_at=NOW,
            previous_schools=schools_doc["records"], previous_classes=classes_doc["records"])
        by_id = {s["school_id"]: s for s in again_schools["records"]}
        self.assertEqual(set(by_id), {s["school_id"] for s in schools_doc["records"]})
        kept = by_id["wola-testowe-liceum-nr-1"]
        self.assertEqual((kept["lat"], kept["lon"], kept["geocode_status"]), (52.2, 20.9, "matched"))
        self.assertEqual((kept["aliases"], kept["rspo_id"]), (["Dawna nazwa"], "123"))
        self.assertIn(old, again_classes["records"])
        self.assertEqual(len(again_classes["records"]), len(classes_doc["records"]))
        self.assertEqual(report["possible_rename"], [])

    def test_new_school_in_known_registry_is_possible_rename(self):
        schools_doc, classes_doc, _ = build()
        rows = PLAN_ROWS + [("Wola", "LO", "Zupelnie Nowa Nazwa", "Czwarta", "O", None, 1, 30)]
        records, unparsed, meta = wp.parse_rows(rows)
        plan = {"metadata": meta, "records": records, "unparsed": unparsed}
        out, _, report = wa.build(plan, parsed_points(), generated_at=NOW,
                                  previous_schools=schools_doc["records"], previous_classes=classes_doc["records"])
        new = next(s for s in out["records"] if s["school_id"] == "wola-zupelnie-nowa-nazwa")
        self.assertEqual(new["flags"], ["possible_rename"])
        self.assertEqual(report["possible_rename"], ["wola-zupelnie-nowa-nazwa"])


class SchemaEnumTest(unittest.TestCase):
    def test_class_type_set_matches_the_schema(self):
        schema = schema_check.load_schema("classes")
        enum = schema["$defs"]["class"]["properties"]["class_type"]["enum"]
        self.assertEqual(set(enum) - {None}, wa.CLASS_TYPE_ENUM)


class CliTest(unittest.TestCase):
    def test_main_writes_both_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name, data in (("plan.json", parsed_plan()), ("points.json", parsed_points())):
                with open(os.path.join(tmp, name), "w", encoding="utf-8") as f:
                    json.dump(data, f, ensure_ascii=False)
            out = os.path.join(tmp, "out")
            wa.main(["--plan", os.path.join(tmp, "plan.json"), "--points", os.path.join(tmp, "points.json"), "--out", out])
            with open(os.path.join(out, "schools.json"), encoding="utf-8") as f:
                self.assertEqual(len(json.load(f)["records"]), 5)
            self.assertTrue(os.path.exists(os.path.join(out, "classes.json")))
            self.assertTrue(os.path.exists(os.path.join(out, "report.json")))


if __name__ == "__main__":
    unittest.main()
