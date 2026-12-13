import json
import os
import tempfile
import unittest

import enabor_offer as en
import fetch_enabor_offer as fetch

HEADER = ("Szkoła", "Oddział", "Przedmioty punktowane", "Liczba miejsc")


def page(*rows, header=HEADER, title="Rekrutacja 2026/2027"):
    head = "<tr>" + "".join("<th>%s</th>" % c for c in header) + "</tr>"
    body = "".join("<tr>" + "".join("<td>%s</td>" % c for c in r) + "</tr>" for r in rows)
    return "<html><body><h2>%s</h2><style>td{}</style><table>%s%s</table></body></html>" % (title, head, body)


class ParseTest(unittest.TestCase):
    def test_plain_row(self):
        records, unparsed, meta = en.parse_html(page(
            ("  Testowe   Liceum Ogólnokształcące ", "1A mat-fiz", "język polski, matematyka, fizyka", "28"),
        ), "radomski")
        self.assertEqual(unparsed, [])
        r = records[0]
        self.assertEqual(r["name"], "Testowe Liceum Ogólnokształcące")
        self.assertEqual(r["school_type"], "LO")
        self.assertEqual(r["class_label_raw"], "1A mat-fiz")
        self.assertEqual(r["scored_subjects"], ["język polski", "matematyka", "fizyka"])
        self.assertEqual(r["scored_subjects_raw"], "język polski, matematyka, fizyka")
        self.assertEqual(r["seats"], 28)
        self.assertEqual(r["school_year"], "2026/2027")
        self.assertEqual(r["parse_status"], "parsed")
        self.assertEqual(r["powiat"], "radomski (ziemski)")
        self.assertEqual(r["source_kind"], "official_public")
        self.assertEqual(meta["source_kind"], "official_public")
        self.assertNotIn("school_id", r)

    def test_unknown_values_are_null_not_zero(self):
        records, unparsed, _ = en.parse_html(page(
            ("Zespół Szkół w Testowie", "1B", "", ""),
            ("Technikum Testowe i Liceum", "1C", "-", "-"),
        ), "radomski")
        self.assertEqual(unparsed, [])
        for r in records:
            self.assertIsNone(r["school_type"])
            self.assertIsNone(r["scored_subjects"])
            self.assertIsNone(r["seats"])
            self.assertEqual(r["parse_status"], "partial")

    def test_type_inferred_only_when_unambiguous(self):
        records, _, _ = en.parse_html(page(
            ("Technikum nr 2", "1A", "mat", "10"),
            ("Branżowa Szkoła I Stopnia nr 3", "1A", "mat", "10"),
        ), "radomski")
        self.assertEqual([r["school_type"] for r in records], ["technikum", "branzowa I stopnia"])

    def test_damaged_rows_go_to_unparsed_with_reason(self):
        records, unparsed, _ = en.parse_html(page(
            ("Liceum", "1A", "mat", "dużo"),
            ("Liceum", "1A", "mat", "0"),
            ("Liceum", "1A"),
            ("", "1A", "mat", "10"),
            ("Liceum", "", "mat", "10"),
        ), "radomski")
        self.assertEqual(records, [])
        self.assertEqual([u["reason"] for u in unparsed], [
            "invalid number of seats", "invalid number of seats", "unexpected number of cells",
            "missing school name", "missing class label",
        ])

    def test_changed_layout_raises(self):
        with self.assertRaises(ValueError):
            en.parse_html(page(header=HEADER[:3]), "radomski")
        with self.assertRaises(ValueError):
            en.parse_html("<html><body>no table</body></html>", "radomski")
        with self.assertRaises(ValueError):
            en.parse_html(page(), "elsewhere")
        with self.assertRaises(ValueError):
            en.parse_html("<table><tr><td><table></table></td></tr></table>", "radomski")

    def test_non_official_area_is_refused(self):
        en.AREAS["tmp"] = {"powiat": "x", "url": "https://example.com/", "source_kind": "commercial_aggregator"}
        try:
            with self.assertRaises(ValueError):
                en.parse_html(page(), "tmp")
        finally:
            del en.AREAS["tmp"]

    def test_area_config_is_official_https(self):
        self.assertEqual(set(en.AREAS), {"radomski"})
        self.assertEqual(en.AREAS["radomski"]["url"], "https://powiatradomski.e-nabor.pl")
        self.assertEqual(en.AREAS["radomski"]["source_kind"], "official_public")

    def test_non_ascii_digits_in_seats_do_not_abort(self):
        records, unparsed, _ = en.parse_html(page(("Liceum", "1A", "mat", "²")), "radomski")
        self.assertEqual(records, [])
        self.assertEqual(unparsed[0]["reason"], "invalid number of seats")

    def test_sidecar_url_must_be_on_area_host(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "o.html")
            with open(path + ".meta.json", "w", encoding="utf-8") as f:
                json.dump({"source_url": "https://commercial.example/x", "retrieved_at": "2026-12-13T10:00:00Z"}, f)
            self.assertEqual(en.read_sidecar(path, "radomski"), (None, "2026-12-13T10:00:00Z"))

    def test_output_has_schema_version_and_per_record_provenance(self):
        records, unparsed, meta = en.parse_html(page(("Liceum", "1A", "mat", "10")), "radomski")
        out = en.build_output(records, unparsed, meta, "https://powiatradomski.e-nabor.pl", "2026-12-13T10:00:00Z")
        self.assertEqual(out["schema_version"], 1)
        self.assertEqual(out["records"][0]["source_url"], "https://powiatradomski.e-nabor.pl")
        self.assertEqual(out["records"][0]["retrieved_at"], "2026-12-13T10:00:00Z")
        self.assertEqual(out["metadata"]["source_url"], "https://powiatradomski.e-nabor.pl")

    def test_delimiter_only_subjects_are_unknown_and_partial(self):
        records, _, _ = en.parse_html(page(("Liceum", "1A", ",;/", "10")), "radomski")
        self.assertIsNone(records[0]["scored_subjects"])
        self.assertEqual(records[0]["parse_status"], "partial")

    def test_sidecar(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "o.html")
            with open(path + ".meta.json", "w", encoding="utf-8") as f:
                json.dump({"source_url": "https://powiatradomski.e-nabor.pl", "retrieved_at": "2026-12-13T10:00:00Z"}, f)
            self.assertEqual(en.read_sidecar(path, "radomski"), ("https://powiatradomski.e-nabor.pl", "2026-12-13T10:00:00Z"))
            with open(path + ".meta.json", "w", encoding="utf-8") as f:
                json.dump({"source_url": "http://x", "retrieved_at": "yesterday"}, f)
            self.assertEqual(en.read_sidecar(path, "radomski"), (None, None))
            self.assertEqual(en.read_sidecar(os.path.join(d, "none.html"), "radomski"), (None, None))


class FetchGuardTest(unittest.TestCase):
    def test_only_https_on_area_host(self):
        url = "https://powiatradomski.e-nabor.pl"
        self.assertTrue(fetch.is_allowed_url("https://powiatradomski.e-nabor.pl/oferta", url))
        self.assertFalse(fetch.is_allowed_url("http://powiatradomski.e-nabor.pl", url))
        self.assertFalse(fetch.is_allowed_url("https://other.e-nabor.pl", url))
        self.assertFalse(fetch.is_allowed_url(None, url))

    def test_refuses_without_terms_flag(self):
        with self.assertRaises(SystemExit):
            fetch.parse_args(["f", "radomski", "out.html"])

    def test_unknown_area_refused(self):
        with self.assertRaises(SystemExit):
            fetch.parse_args(["f", "--terms-confirmed", "nope", "out.html"])

    def test_output_inside_repository_refused(self):
        with self.assertRaises(SystemExit):
            fetch.parse_args(["f", "--terms-confirmed", "radomski", os.path.join(fetch.REPO_ROOT, "out.html")])

    def test_accepts_flag_area_and_outside_path(self):
        out = os.path.join(tempfile.gettempdir(), "o.html")
        self.assertEqual(fetch.parse_args(["f", "--terms-confirmed", "radomski", out]), ("radomski", out))


if __name__ == "__main__":
    unittest.main()
