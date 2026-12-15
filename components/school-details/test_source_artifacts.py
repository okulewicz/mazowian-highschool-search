import json
import os
import tempfile
import unittest

import omikron_offer as om
import publish_school_data as pub
import schema_check
import source_artifacts as sa
import test_publish_school_data as pubfx
import warsaw_artifacts as wa

SEP = om.LIST_SEPARATOR


def offer_value(label, value):
    return {"offer": {"publicDisplayLabel": label}, "offerValue": value}


def point(name, kind="ogólnodostępny", subjects=("matematyka", "fizyka"), groups="1", threshold=0, code="1A"):
    return {
        "id": 1000 + len(name), "name": name, "treshold": threshold,
        "admissionPointType": {"name": kind}, "qualificationGroup": {"name": "Rekrutacja podstawowa"},
        "admissionPointOffersForPublic": [
            offer_value("Identyfikator grupy rekrutacyjnej", code),
            offer_value("Przedmioty rozszerzone", SEP.join(subjects)),
            offer_value("Pierwszy język obcy", "język angielski"),
            offer_value("Liczba oddziałów", groups),
        ],
    }


def search(*ids, lat=52.07, lon=21.02):
    return {"schoolOfferList": [{
        "schoolShort": {"id": i, "name": "Liceum Testowe %d" % i, "latitude": lat, "longitude": lon},
        "address": {"city": "Piaseczno", "street": "Testowa", "house": str(i), "zipcode": "05-500"},
    } for i in ids]}


def details(*points):
    return {"schoolOffer": {"fullName": "Liceum Ogólnokształcące Testowe", "address": {}}, "admissionPointList": list(points)}


def offer(search_doc=None, by_school=None, year="2026/2027"):
    area = om.AREAS["powiat-piaseczynski"]
    document = om.parse_api(area, search_doc or search(1), by_school or {1: details(point("a"))}, year)
    document["metadata"]["source_url"] = "https://%s/omikron-public/offer/search" % area.host
    document["metadata"]["retrieved_at"] = "2026-12-14T00:00:00Z"
    return document


class ParseApiTest(unittest.TestCase):
    def test_zero_threshold_is_null_and_the_source_is_official(self):
        document = offer()
        row = document["records"][0]["class"]
        self.assertIsNone(row["min_points"])
        self.assertIn("treshold: 0", row["points_note"])
        self.assertEqual(document["metadata"]["source_kind"], "official_public")
        self.assertEqual(row["extended_subjects"], ["matematyka", "fizyka"])

    def test_more_than_three_subjects_are_kept_raw_and_partial(self):
        row = offer(by_school={1: details(point("a", subjects=("a", "b", "c", "d")))})["records"][0]["class"]
        self.assertIsNone(row["extended_subjects"])
        self.assertEqual(row["parse_status"], "partial")
        self.assertEqual(row["extra"]["extended_subjects_raw"], "a, b, c, d")

    def test_half_a_class_and_unreadable_counts(self):
        self.assertEqual(om.api_number("0,5"), 0.5)
        self.assertEqual(om.api_number("2"), 2)
        self.assertIsNone(om.api_number("dużo"))
        self.assertIsNone(om.api_number("0"))

    def test_school_without_details_is_unparsed_with_a_reason(self):
        document = offer(search(1, 2), {1: details(point("a"))})
        self.assertEqual(len(document["records"]), 1)
        self.assertEqual(document["unparsed"][0]["school_id"], 2)

    def test_invalid_coordinates_are_dropped(self):
        self.assertIsNone(om.api_school(search(1, lat=0, lon=0)["schoolOfferList"][0], details())["lat"])

    def test_layout_change_and_missing_year_raise(self):
        area = om.AREAS["powiat-piaseczynski"]
        with self.assertRaises(ValueError):
            om.parse_api(area, {"items": []}, {}, "2026/2027")
        with self.assertRaises(ValueError):
            om.parse_api(area, search(1), {}, None)


    def test_malformed_nested_values_are_unparsed_not_fatal(self):
        bad = point("bad")
        bad["admissionPointOffersForPublic"] = 5
        worse = point("worse")
        worse["admissionPointOffersForPublic"] = ["text"]
        document = offer(by_school={1: details(point("a"), bad, worse)})
        self.assertEqual(len(document["records"]), 1)
        self.assertEqual(len(document["unparsed"]), 2)


class WriterTest(unittest.TestCase):
    def test_extra_cannot_overwrite_contract_fields(self):
        document = offer()
        document["records"][0]["class"]["extra"].update({"class_id": "x", "source": "y", "parse_status": "z", "free_field": 1})
        row = sa.build(document)[1]["records"][0]
        self.assertNotEqual(row["class_id"], "x")
        self.assertEqual(row["source"], "omikron-powiat-piaseczynski-2026-2027")
        self.assertIn(row["parse_status"], ("parsed", "partial"))
        self.assertEqual(row["free_field"], 1)
    def test_outputs_follow_the_schemas(self):
        schools, classes, report = sa.build(offer())
        self.assertEqual(schema_check.validate(schools, schema_check.load_schema("schools")), [])
        self.assertEqual(schema_check.validate(classes, schema_check.load_schema("classes")), [])
        school, row = schools["records"][0], classes["records"][0]
        self.assertEqual(school["school_id"], "piaseczno-liceum-ogolnoksztalcace-testowe")
        self.assertEqual((school["geocode_status"], school["geocode_precision"]), ("matched", "source"))
        self.assertEqual(row["source_kind"], "official_public")
        self.assertEqual(report["classes_from_source"], 1)

    def test_merging_keeps_warsaw_and_replaces_only_its_own_classes(self):
        warsaw_schools, warsaw_classes, _ = pubfx.fx.build()
        schools, classes, _ = sa.merge_offer(offer(), warsaw_schools, warsaw_classes)
        again_schools, again_classes, _ = sa.merge_offer(offer(), schools, classes)
        self.assertEqual(len(again_classes["records"]), len(warsaw_classes["records"]) + 1)
        self.assertEqual(len(again_schools["records"]), len(warsaw_schools["records"]) + 1)
        self.assertEqual(len(again_classes["sources"]), len(warsaw_classes["sources"]) + 1)
        self.assertNotIn("possible_rename", schools["records"][-1]["flags"] + again_schools["records"][-1]["flags"])
        self.assertEqual(sorted(s["school_id"] for s in again_schools["records"]),
                         sorted(s["school_id"] for s in schools["records"]))

    def test_unknown_source_kind_is_refused(self):
        document = offer()
        document["metadata"]["source_kind"] = "unofficial"
        with self.assertRaises(ValueError):
            sa.build(document)


class PublishOffersTest(unittest.TestCase):
    def test_run_local_merges_warsaw_and_offers_and_labels_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, root = os.path.join(tmp, "in"), os.path.join(tmp, "data")
            os.makedirs(os.path.join(source, "offers"))
            os.makedirs(root)
            pubfx.write_inputs(source)
            with open(os.path.join(source, "offers", "omikron.json"), "w", encoding="utf-8") as f:
                json.dump(offer(), f, ensure_ascii=False)
            pub.run_local(source, root)
            current = os.path.join(root, "school-data", "current")
            with open(os.path.join(current, "manifest.json"), encoding="utf-8") as f:
                manifest = json.load(f)
            labels = [s["label"] for s in manifest["source_details"]]
            self.assertTrue(any(label.startswith("informatora o ofercie (Omikron") and label.endswith("2026/27")
                                for label in labels), labels)
            self.assertEqual(len(labels), 3)
            self.assertTrue(all(s["distribution"] is None for s in manifest["source_details"]))
            self.assertTrue(all(s["terms_status"] == "unconfirmed" for s in manifest["source_details"]))

    def test_offers_alone_never_seed_from_published_demo_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            current, work = os.path.join(tmp, "current"), os.path.join(tmp, "work")
            os.makedirs(current)
            os.makedirs(work)
            schools, classes, _ = pubfx.fx.build()
            wa.write_json(os.path.join(current, "schools.json"), schools)
            wa.write_json(os.path.join(current, "classes.json"), classes)
            wa.write_json(os.path.join(current, "manifest.json"), {"demo": True})
            self.assertEqual(pub.seed_documents(work, current), (None, None))
            wa.write_json(os.path.join(current, "manifest.json"), {"demo": False})
            self.assertIsNotNone(pub.seed_documents(work, current)[0])

    def test_offers_alone_publish_without_warsaw_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, root = os.path.join(tmp, "in"), os.path.join(tmp, "data")
            os.makedirs(os.path.join(source, "offers"))
            os.makedirs(root)
            with open(os.path.join(source, "offers", "omikron.json"), "w", encoding="utf-8") as f:
                json.dump(offer(), f, ensure_ascii=False)
            pub.run_local(source, root)
            self.assertTrue(os.path.exists(os.path.join(root, "school-data", "current", "schools.json")))


if __name__ == "__main__":
    unittest.main()
