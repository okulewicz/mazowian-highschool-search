import json
import os
import tempfile
import unittest

import boundaries


def feature(code, name, rings):
    members = "".join(
        f'<gml:{"exterior" if i == 0 else "interior"}><gml:LinearRing><gml:posList srsDimension="2">'
        + " ".join(f"{lat} {lon}" for lon, lat in ring) + "</gml:posList></gml:LinearRing>"
        f'</gml:{"exterior" if i == 0 else "interior"}>' for i, ring in enumerate(rings))
    return (f"<wfs:member><ms:A02_Granice_powiatow><ms:msGeometry><gml:Polygon>{members}</gml:Polygon></ms:msGeometry>"
            f"<ms:JPT_KOD_JE>{code}</ms:JPT_KOD_JE><ms:JPT_NAZWA_>{name}</ms:JPT_NAZWA_>"
            "</ms:A02_Granice_powiatow></wfs:member>")


def collection(*features):
    return ('<wfs:FeatureCollection xmlns:ms="http://mapserver.gis.umn.edu/mapserver" '
            'xmlns:gml="http://www.opengis.net/gml/3.2" xmlns:wfs="http://www.opengis.net/wfs/2.0">'
            + "".join(features) + "</wfs:FeatureCollection>").encode("utf-8")


def square(x, y):
    return [(x, y), (x + 1, y), (x + 1, y + 1), (x, y + 1), (x, y)]


GML = collection(feature("1401", "powiat Alfa", [square(21, 52)]), feature("1402", "powiat Beta", [square(22, 52)]),
                 feature("1403", "powiat Warszawa", [square(30, 52)]), feature("1404", "powiat Gamma", [square(23, 52)]))


class OutlineTest(unittest.TestCase):
    def test_adjacent_powiaty_merge_into_one_loop(self):
        powiaty = boundaries.parse_powiaty(GML)
        lines = boundaries.outline(powiaty["alfa"][2] + powiaty["beta"][2])
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0][0], lines[0][-1])
        self.assertEqual(len(lines[0]), 7)
        self.assertEqual({tuple(p) for p in lines[0]}, {(21, 52), (22, 52), (23, 52), (23, 53), (22, 53), (21, 53)})

    def test_separate_powiaty_stay_separate_loops(self):
        powiaty = boundaries.parse_powiaty(GML)
        lines = boundaries.outline(powiaty["alfa"][2] + powiaty["warszawa"][2])
        self.assertEqual(len(lines), 2)

    def test_entities_are_rejected(self):
        with self.assertRaises(ValueError):
            boundaries.parse_powiaty(b'<!DOCTYPE x [<!ENTITY a "b">]><x/>')

    def test_non_finite_coordinates_are_rejected(self):
        bad = GML.replace(b"52 21 52 22", b"nan 21 52 22", 1)
        self.assertNotEqual(bad, GML)
        with self.assertRaisesRegex(ValueError, "Non-finite"):
            boundaries.parse_powiaty(bad)

    def test_out_of_range_coordinates_are_rejected(self):
        bad = GML.replace(b"52 21 52 22", b"152 21 52 22", 1)
        self.assertNotEqual(bad, GML)
        with self.assertRaisesRegex(ValueError, "out of range"):
            boundaries.parse_powiaty(bad)

    def test_ziemski_suffix_is_normalized(self):
        self.assertEqual(boundaries.normalize_powiat("radomski (ziemski)"), "radomski")
        self.assertEqual(boundaries.normalize_powiat("powiat radomski"), "radomski")

    def test_redirect_outside_https_host_is_rejected(self):
        import urllib.request
        handler = boundaries._SameHostHttps()
        request = urllib.request.Request("https://example.test/wfs")
        for target in ("http://example.test/wfs", "https://other.test/wfs"):
            with self.subTest(target=target), self.assertRaises(ValueError):
                handler.redirect_request(request, None, 302, "Found", {}, target)

    def test_covered_powiaty_normalizes_and_handles_warsaw(self):
        names, unknown = boundaries.covered_powiaty({"records": [
            {"powiat": "Powiat Alfa"}, {"powiat": "alfa"}, {"powiat": None, "city": "Warszawa"},
            {"powiat": None, "city": "Inne"}]})
        self.assertEqual(names, {"alfa", "warszawa"})
        self.assertEqual(unknown, 1)


class PublishTest(unittest.TestCase):
    def write_schools(self, root, powiaty):
        os.makedirs(os.path.join(root, "school-data", "current"), exist_ok=True)
        with open(os.path.join(root, "school-data", "current", "schools.json"), "w", encoding="utf-8") as target:
            json.dump({"schema_version": 1, "records": [{"powiat": p} for p in powiaty]}, target)

    def read(self, root):
        with open(os.path.join(root, "boundaries", "current", "coverage.geojson"), encoding="utf-8") as source:
            return json.load(source)

    def test_publish_refreshes_only_when_covered_set_changes(self):
        calls = []

        def fetch():
            calls.append(1)
            return GML

        with tempfile.TemporaryDirectory() as root:
            self.write_schools(root, ["powiat Alfa", "powiat Beta", "powiat Nieznany"])
            boundaries.publish(root, fetch)
            coverage = self.read(root)
            self.assertEqual([p["teryt"] for p in coverage["powiaty"]], ["1401", "1402"])
            self.assertEqual(coverage["unmatched_powiaty"], ["nieznany"])
            self.assertEqual(coverage["source"]["layer"], "ms:A02_Granice_powiatow")
            self.assertEqual(boundaries.publish(root, fetch), "unchanged")
            self.assertEqual(len(calls), 1)
            self.write_schools(root, ["powiat Alfa", "powiat Beta", "powiat Gamma"])
            boundaries.publish(root, fetch)
            self.assertEqual(len(calls), 2)
            self.assertEqual([p["teryt"] for p in self.read(root)["powiaty"]], ["1401", "1402", "1404"])

    def test_failure_keeps_current_outline(self):
        with tempfile.TemporaryDirectory() as root:
            self.write_schools(root, ["powiat Alfa"])
            boundaries.publish(root, lambda: GML)
            before = self.read(root)
            self.write_schools(root, ["powiat Alfa", "powiat Beta"])
            with self.assertRaises(ValueError):
                boundaries.publish(root, lambda: collection())
            self.assertEqual(self.read(root), before)

    def test_empty_or_unmatched_set_publishes_empty_outline(self):
        calls = []
        with tempfile.TemporaryDirectory() as root:
            self.write_schools(root, ["powiat Alfa"])
            boundaries.publish(root, lambda: GML)
            self.write_schools(root, [])
            boundaries.publish(root, lambda: calls.append(1))
            self.assertEqual(calls, [])
            self.assertEqual(self.read(root)["features"][0]["geometry"]["coordinates"], [])
            self.write_schools(root, ["powiat Nieznany"])
            boundaries.publish(root, lambda: GML)
            coverage = self.read(root)
            self.assertEqual(coverage["powiaty"], [])
            self.assertEqual(coverage["unmatched_powiaty"], ["nieznany"])


if __name__ == "__main__":
    unittest.main()
