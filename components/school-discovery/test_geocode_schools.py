import json
import os
import tempfile
import unittest
import urllib.parse

import geocode_schools as gs


def feature(name, lon, lat, street=None, osm_id=1, osm_key="amenity", osm_value="school", city="Warszawa"):
    props = {"name": name, "osm_key": osm_key, "osm_value": osm_value, "osm_type": "N", "osm_id": osm_id, "city": city}
    if street:
        props["street"] = street
    return {"type": "Feature", "geometry": {"type": "Point", "coordinates": [lon, lat]}, "properties": props}


def fake(features):
    seen = []

    def fetch(query):
        seen.append(query)
        return {"type": "FeatureCollection", "features": features}

    fetch.seen = seen
    return fetch


SCHOOL = {"school_id": "wola-liceum-testowe", "name": "Liceum Testowe nr 1", "street": "ul. Przykładowa",
          "district": "Wola", "city": "Warszawa", "lat": None, "lon": None, "geocode_status": "unknown"}


class GeocodeSchoolTest(unittest.TestCase):
    def test_single_matching_school_is_matched_with_osm_provenance(self):
        fetch = fake([feature("Liceum Testowe nr 1", 20.95, 52.23, street="Przykładowa", osm_id=7)])
        result = gs.geocode_school(SCHOOL, fetch)
        self.assertEqual((result["geocode_status"], result["lat"], result["lon"]), ("matched", 52.23, 20.95))
        self.assertEqual(result["geocode_precision"], "poi")
        self.assertEqual(result["geocode_osm_id"], "N7")
        self.assertIn("OpenStreetMap", result["geocode_source"])
        self.assertEqual(fetch.seen, ["Liceum Testowe nr 1 Warszawa"])

    def test_no_match_is_unknown_and_never_invented(self):
        result = gs.geocode_school(SCHOOL, fake([feature("Zupelnie Inna Szkola", 20.95, 52.23)]))
        self.assertEqual((result["geocode_status"], result["lat"], result["lon"]), ("unknown", None, None))

    def test_empty_response_is_unknown(self):
        self.assertEqual(gs.geocode_school(SCHOOL, fake([]))["geocode_status"], "unknown")

    def test_two_far_apart_candidates_are_ambiguous_without_coordinates(self):
        result = gs.geocode_school(SCHOOL, fake([
            feature("Liceum Testowe nr 1", 20.95, 52.23, osm_id=1), feature("Liceum Testowe nr 1", 21.10, 52.20, osm_id=2)]))
        self.assertEqual((result["geocode_status"], result["lat"], result["lon"]), ("ambiguous", None, None))

    def test_street_narrows_candidates(self):
        result = gs.geocode_school(SCHOOL, fake([
            feature("Liceum Testowe nr 1", 20.95, 52.23, street="Przykładowa", osm_id=1),
            feature("Liceum Testowe nr 1", 21.10, 52.20, street="Inna", osm_id=2)]))
        self.assertEqual((result["geocode_status"], result["lon"]), ("matched", 20.95))

    def test_nearby_duplicates_of_one_complex_are_one_match(self):
        result = gs.geocode_school(SCHOOL, fake([
            feature("Liceum Testowe nr 1", 20.9500, 52.2300, osm_id=1), feature("Liceum Testowe nr 1", 20.9505, 52.2301, osm_id=2)]))
        self.assertEqual(result["geocode_status"], "matched")

    def test_wrong_city_type_or_outside_warsaw_is_rejected(self):
        for bad in (feature("Liceum Testowe nr 1", 20.95, 52.23, city="Radom"),
                    feature("Liceum Testowe nr 1", 20.95, 52.23, osm_key="shop", osm_value="books"),
                    feature("Liceum Testowe nr 1", 19.0, 50.0)):
            self.assertEqual(gs.geocode_school(SCHOOL, fake([bad]))["geocode_status"], "unknown")

    def test_name_containment_with_diacritics_and_case(self):
        school = dict(SCHOOL, name="Liceum Ogólnokształcące im. Żółwia")
        result = gs.geocode_school(school, fake([feature("liceum ogolnoksztalcace im. zolwia w Warszawie", 20.95, 52.23)]))
        self.assertEqual(result["geocode_status"], "matched")


class GeocodeAllTest(unittest.TestCase):
    def test_numbered_school_does_not_match_a_longer_number(self):
        school = dict(SCHOOL, name="Liceum nr 1")
        result = gs.geocode_school(school, fake([feature("Liceum nr 10", 20.95, 52.23)]))
        self.assertEqual(result["geocode_status"], "unknown")

    def test_lost_match_clears_stale_provenance(self):
        old = dict(SCHOOL, lat=52.1, lon=21.0, geocode_status="matched", geocode_precision="poi",
                   geocode_source=gs.SOURCE, geocode_osm_id="N1")
        gs.geocode_all([old], fake([]), force=True)
        self.assertEqual((old["geocode_status"], old["lat"], old["geocode_precision"], old["geocode_source"], old["geocode_osm_id"]),
                         ("unknown", None, None, None, None))

    def test_matched_with_only_one_coordinate_is_retried(self):
        half = dict(SCHOOL, lat=52.1, lon=None, geocode_status="matched")
        counts = gs.geocode_all([half], fake([feature("Liceum Testowe nr 1", 20.95, 52.23)]))
        self.assertEqual((counts["matched"], half["lon"]), (1, 20.95))
    def test_matched_schools_are_skipped_unless_forced(self):
        done = dict(SCHOOL, school_id="done", lat=52.1, lon=21.0, geocode_status="matched")
        fetch = fake([feature("Liceum Testowe nr 1", 20.95, 52.23)])
        schools = [done, dict(SCHOOL)]
        self.assertEqual(gs.geocode_all(schools, fetch), {"matched": 1, "ambiguous": 0, "unknown": 0, "skipped": 1})
        self.assertEqual((schools[0]["lat"], schools[1]["lat"]), (52.1, 52.23))
        self.assertEqual(len(fetch.seen), 1)
        gs.geocode_all(schools, fetch, force=True)
        self.assertEqual(len(fetch.seen), 3)

    def test_update_file_in_place_keeps_other_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "schools.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"schema_version": 1, "sources": ["x"], "records": [dict(SCHOOL)]}, f)
            counts = gs.geocode_file(path, fake([feature("Liceum Testowe nr 1", 20.95, 52.23)]))
            with open(path, encoding="utf-8") as f:
                doc = json.load(f)
        self.assertEqual(counts["matched"], 1)
        self.assertEqual((doc["sources"], doc["records"][0]["lat"], doc["records"][0]["name"]), (["x"], 52.23, SCHOOL["name"]))


class PhotonFetchTest(unittest.TestCase):
    def test_url_is_built_from_the_configured_base_only(self):
        self.assertEqual(
            gs.photon_url("http://geocoder:2322/", "Liceum Żółw Warszawa"),
            "http://geocoder:2322/api?" + urllib.parse.urlencode({"q": "Liceum Żółw Warszawa", "limit": 10, "lang": "pl"}))

    def test_non_http_base_is_rejected(self):
        with self.assertRaises(ValueError):
            gs.photon_url("file:///etc/passwd", "x")


if __name__ == "__main__":
    unittest.main()
