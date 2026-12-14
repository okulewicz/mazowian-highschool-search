import json
import os
import tempfile
import unittest
import urllib.parse

import geocode_schools as gs


def feature(name, lon, lat, street=None, osm_id=1, osm_key="amenity", osm_value="school", city="Warszawa",
            housenumber=None, district=None, postcode=None):
    props = {"name": name, "osm_key": osm_key, "osm_value": osm_value, "osm_type": "N", "osm_id": osm_id, "city": city}
    for key, value in (("street", street), ("housenumber", housenumber), ("district", district), ("postcode", postcode)):
        if value:
            props[key] = value
    return {"type": "Feature", "geometry": {"type": "Point", "coordinates": [lon, lat]}, "properties": props}


def fake(features):
    """Photon stub: a list answers every query; a dict answers by query (missing queries get nothing)."""
    seen = []

    def fetch(query):
        seen.append(query)
        found = features.get(query, []) if isinstance(features, dict) else features
        return {"type": "FeatureCollection", "features": found}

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
            feature("Liceum Testowe nr 1", 20.95, 52.23, street="Przykładowa", housenumber="5", osm_id=1),
            feature("Liceum Testowe nr 1", 21.10, 52.20, street="Inna", housenumber="9", osm_id=2)]))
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


class FallbackTest(unittest.TestCase):
    LELEWEL = dict(SCHOOL, name="XLI Liceum Ogólnokształcące im. Joachima Lelewela", street="Kiwerska", district="Bielany")

    def test_roman_number_is_retried_in_arabic_form(self):
        fetch = fake({"41 Liceum Ogólnokształcące Warszawa": [
            feature("41 Liceum Ogólnokształcące im. J. Lelewela", 20.97, 52.28, district="Bielany")]})
        result = gs.geocode_school(self.LELEWEL, fetch)
        self.assertEqual((result["geocode_status"], result["geocode_precision"], result["lat"]), ("matched", "poi", 52.28))
        self.assertIn("XLI Liceum Ogólnokształcące Warszawa", fetch.seen)

    def test_conflicting_number_or_district_is_rejected(self):
        for bad in (feature("Liceum Ogólnokształcące nr 42 im. Joachima Lelewela", 20.97, 52.28),
                    feature("41 Liceum Ogólnokształcące", 20.97, 52.28, district="Mokotów")):
            self.assertEqual(gs.geocode_school(self.LELEWEL, fake([bad]))["geocode_status"], "unknown")

    def test_glued_roman_number_and_divisions_are_ignored(self):
        school = dict(SCHOOL, name="XLIVLiceum Ogólnokształcące z Oddziałami Dwujęzycznymi im. Stefana Banacha")
        result = gs.geocode_school(school, fake([feature("XLIV Liceum Ogólnokształcące im. Stefana Banacha", 21.03, 52.20)]))
        self.assertEqual(result["geocode_precision"], "poi")

    def test_matching_name_in_another_photon_district_is_accepted(self):
        school = dict(SCHOOL, name="CLVI Liceum Ogólnokształcące Integracyjne", district="Mokotów")
        result = gs.geocode_school(school, fake([
            feature("CLVI Liceum Ogólnokształcące Integracyjne w Warszawie", 21.04, 52.21, district="Śródmieście")]))
        self.assertEqual(result["geocode_precision"], "poi")

    def test_complex_on_the_stated_street_is_a_labelled_street_poi(self):
        school = dict(SCHOOL, name="Technikum nr 29", street="Ogrodowa")
        result = gs.geocode_school(school, fake({"szkoła Ogrodowa Warszawa": [
            feature("Szkoła Podstawowa nr 5", 20.98, 52.24, street="Ogrodowa", osm_id=1),
            feature("Technikum nr 3", 20.97, 52.25, street="Ogrodowa", osm_id=2),
            feature("Zespół Szkół nr 9", 20.99, 52.24, street="Ogrodowa", housenumber="1", osm_id=3)]}))
        self.assertEqual((result["geocode_precision"], result["geocode_osm_id"]), ("poi_street", "N3"))
        self.assertNotIn("number", result, "another school's building gives no address")

    def test_unknown_address_poi_does_not_compete_with_an_on_street_one(self):
        result = gs.geocode_school(SCHOOL, fake([
            feature("Liceum Testowe nr 1", 20.95, 52.23, street="Przykładowa", housenumber="5", osm_id=1),
            feature("Liceum Testowe nr 1", 21.10, 52.20, osm_id=2)]))
        self.assertEqual((result["geocode_status"], result["geocode_osm_id"]), ("matched", "N1"))
        result = gs.geocode_school(SCHOOL, fake([
            feature("Liceum Testowe nr 1", 21.10, 52.20, osm_id=2),
            feature("Liceum Testowe nr 1", 20.95, 52.23, street="Inna", housenumber="9", osm_id=1)]))
        self.assertEqual((result["geocode_status"], result["geocode_osm_id"]), ("matched", "N2"))

    def test_variants_are_tried_when_the_first_match_is_on_another_street(self):
        fetch = fake({
            "XLI Liceum Ogólnokształcące im. Joachima Lelewela Warszawa": [
                feature("XLI Liceum Ogólnokształcące", 21.10, 52.20, street="Inna", housenumber="9", osm_id=1)],
            "41 Liceum Ogólnokształcące Warszawa": [
                feature("41 Liceum Ogólnokształcące", 20.97, 52.28, street="Kiwerska", housenumber="3", osm_id=2)]})
        result = gs.geocode_school(FallbackTest.LELEWEL, fetch)
        self.assertEqual((result["geocode_status"], result["geocode_osm_id"]), ("matched", "N2"))

    def test_poi_without_its_own_address_is_not_a_street_poi(self):
        school = dict(SCHOOL, name="Technikum nr 29", street="Ogrodowa")
        result = gs.geocode_school(school, fake({"szkoła Ogrodowa Warszawa": [
            feature("Zespół Szkół nr 9", 20.99, 52.24, street="Ogrodowa", osm_id=3)]}))
        self.assertEqual(result["geocode_status"], "unknown")

    def test_streets_differing_only_in_number_are_different(self):
        self.assertFalse(gs.streets_compatible("ul. 1 Maja", "3 Maja"))
        self.assertTrue(gs.streets_compatible("al. 3 Maja", "3 Maja"))
        self.assertTrue(gs.streets_compatible("gen. J. Zajączka", "Józefa Zajączka"))
        school = dict(SCHOOL, street="1 Maja")
        poi = feature("Liceum Testowe nr 1", 20.95, 52.23, street="3 Maja", housenumber="5")
        self.assertNotIn("number", gs.geocode_school(school, fake([poi])))

    def test_complex_named_after_the_patron_is_a_street_poi(self):
        school = dict(SCHOOL, name="Technikum nr 11 im. Piotra Wysockiego", street="Odrowąża", district="Targówek")
        result = gs.geocode_school(school, fake({"Zespół Szkół Wysockiego Warszawa": [
            feature("Zespół Szkół im. Piotra Wysockiego", 21.03, 52.28, osm_key="building", district="Targówek")]}))
        self.assertEqual((result["geocode_precision"], result["lat"]), ("poi_street", 52.28))

    def test_short_street_gives_approximate_centroid_long_street_unknown(self):
        school = dict(SCHOOL, name="Branżowa Szkoła I stopnia nr 39", street="Ożarowska")
        road = lambda lon, i: feature("Ożarowska", lon, 52.24, osm_key="highway", osm_value="residential", osm_id=i)
        result = gs.geocode_school(school, fake({"Ożarowska Warszawa": [road(20.950, 1), road(20.954, 2)]}))
        self.assertEqual((result["geocode_status"], result["geocode_precision"]), ("matched", "street"))
        self.assertAlmostEqual(result["lon"], 20.952)
        result = gs.geocode_school(school, fake({"Ożarowska Warszawa": [road(20.95, 1), road(20.97, 2)]}))
        self.assertEqual(result["geocode_status"], "unknown")

    def test_osm_address_fills_only_an_empty_source_address(self):
        poi = feature("Liceum Testowe nr 1", 20.95, 52.23, street="Przykładowa", housenumber="5", postcode="01-001")
        result = gs.geocode_school(SCHOOL, fake([poi]))
        self.assertEqual((result["number"], result["postcode"], result["address_source"]), ("5", "01-001", "geocoder"))
        result = gs.geocode_school(dict(SCHOOL, number="7"), fake([poi]))
        self.assertNotIn("number", result)


class GeocodeAllTest(unittest.TestCase):
    def test_upgrade_keeps_an_approximate_match_unless_a_finer_one_is_found(self):
        approx = dict(SCHOOL, lat=52.1, lon=21.0, geocode_status="matched", geocode_precision="street")
        gs.geocode_all([approx], fake([]), upgrade=True)
        self.assertEqual((approx["lat"], approx["geocode_precision"]), (52.1, "street"))
        gs.geocode_all([approx], fake([feature("Liceum Testowe nr 1", 20.95, 52.23)]), upgrade=True)
        self.assertEqual((approx["lat"], approx["geocode_precision"]), (52.23, "poi"))

    def test_source_coordinates_are_never_replaced(self):
        given = dict(SCHOOL, lat=52.1, lon=21.0, geocode_status="matched", geocode_precision="source")
        gs.geocode_all([given], fake([feature("Liceum Testowe nr 1", 20.95, 52.23)]), force=True)
        self.assertEqual(given["lat"], 52.1)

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
