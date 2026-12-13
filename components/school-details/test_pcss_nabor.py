import json
import os
import tempfile
import unittest

import fetch_pcss_offer as fetch
import pcss_nabor as pcss

HEADER = ("Szkoła", "Oddział", "Typ szkoły", "Przedmioty rozszerzone", "Języki", "Liczba miejsc")


def page(*rows, header=HEADER, title="Oferta na rok szkolny 2026/2027"):
    head = "<tr>" + "".join("<th>%s</th>" % c for c in header) + "</tr>"
    body = "".join("<tr>" + "".join("<td>%s</td>" % c for c in r) + "</tr>" for r in rows)
    return "<html><body><h1>%s</h1><script>var x='<td>';</script><table>%s%s</table></body></html>" % (title, head, body)


class ParseTest(unittest.TestCase):
    def test_plain_row_with_cleaned_cells(self):
        records, unparsed, meta = pcss.parse_html(page(
            ("  Testowe   Liceum nr 1 ", "1A", "Liceum Ogólnokształcące", "mat, fiz, ang", "ang - niem", "30"),
        ), "plonsk")
        self.assertEqual(unparsed, [])
        r = records[0]
        self.assertEqual(r["name"], "Testowe Liceum nr 1")
        self.assertEqual(r["school_type"], "LO")
        self.assertEqual(r["class_label_raw"], "1A")
        self.assertEqual(r["extended_subjects"], ["mat", "fiz", "ang"])
        self.assertEqual(r["language_track_raw"], "ang - niem")
        self.assertEqual(r["seats"], 30)
        self.assertEqual(r["school_year"], "2026/2027")
        self.assertEqual(r["parse_status"], "parsed")
        self.assertEqual(r["powiat"], "płoński")
        self.assertEqual(r["source_kind"], "official_public")
        self.assertEqual(meta["source_kind"], "official_public")
        self.assertNotIn("school_id", r)

    def test_empty_cells_are_null_not_zero(self):
        records, unparsed, _ = pcss.parse_html(page(
            ("Testowe Technikum", "2B", "Technikum", "", "-", ""),
        ), "zyrardow")
        r = records[0]
        self.assertEqual(unparsed, [])
        self.assertIsNone(r["extended_subjects"])
        self.assertIsNone(r["language_track_raw"])
        self.assertIsNone(r["seats"])
        self.assertEqual(r["school_type"], "technikum")
        self.assertEqual(r["parse_status"], "partial")

    def test_damaged_rows_go_to_unparsed_with_reason(self):
        records, unparsed, _ = pcss.parse_html(page(
            ("Szkola", "1A", "Przedszkole", "", "", "10"),
            ("Szkola", "1A", "Technikum", "", "", "dużo"),
            ("Szkola", "1A", "Technikum", "", "", "0"),
            ("Szkola", "1A", "Technikum", "a, b, c, d", "", "10"),
            ("Szkola", "1A"),
            ("", "1A", "Technikum", "", "", "10"),
        ), "plonsk")
        self.assertEqual(records, [])
        self.assertEqual([u["reason"] for u in unparsed], [
            "unknown school type", "invalid number of seats", "invalid number of seats",
            "more than three extended subjects", "unexpected number of cells", "missing school name",
        ])
        self.assertEqual(unparsed[0]["cells"][2], "Przedszkole")

    def test_changed_layout_raises(self):
        with self.assertRaises(ValueError):
            pcss.parse_html(page(header=HEADER[:5]), "plonsk")
        with self.assertRaises(ValueError):
            pcss.parse_html("<html><body>app shell, no table</body></html>", "plonsk")
        with self.assertRaises(ValueError):
            pcss.parse_html(page(), "unknown-area")

    def test_nested_table_raises(self):
        with self.assertRaises(ValueError):
            pcss.parse_html("<table><tr><td><table><tr><td>x</td></tr></table></td></tr></table>", "plonsk")

    def test_ambiguous_year_is_null(self):
        records, _, meta = pcss.parse_html(page(
            ("Szkola", "1A", "LO", "mat", "", "10"), title="2025/2026 i 2026/2027"), "plonsk")
        self.assertIsNone(records[0]["school_year"])
        self.assertIsNone(meta["school_year"])

    def test_both_areas_share_one_adapter_and_are_official(self):
        self.assertEqual(set(pcss.AREAS), {"plonsk", "zyrardow"})
        for config in pcss.AREAS.values():
            self.assertEqual(config["source_kind"], "official_public")
            self.assertTrue(config["url"].startswith("https://nabor.pcss.pl/"))

    def test_non_official_area_is_refused(self):
        pcss.AREAS["tmp"] = {"powiat": "x", "url": "https://example.com/", "source_kind": "commercial_aggregator"}
        try:
            with self.assertRaises(ValueError):
                pcss.parse_html(page(), "tmp")
        finally:
            del pcss.AREAS["tmp"]

    def test_non_ascii_digits_in_seats_do_not_abort(self):
        records, unparsed, _ = pcss.parse_html(page(("Szkola", "1A", "LO", "mat", "", "²")), "plonsk")
        self.assertEqual(records, [])
        self.assertEqual(unparsed[0]["reason"], "invalid number of seats")

    def test_sidecar_url_must_be_on_area_host(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "o.html")
            with open(path + ".meta.json", "w", encoding="utf-8") as f:
                json.dump({"source_url": "https://commercial.example/x", "retrieved_at": "2026-12-13T10:00:00Z"}, f)
            self.assertEqual(pcss.read_sidecar(path, "plonsk"), (None, "2026-12-13T10:00:00Z"))

    def test_output_has_schema_version_and_per_record_provenance(self):
        records, unparsed, meta = pcss.parse_html(page(("Szkola", "1A", "LO", "mat", "", "10")), "plonsk")
        out = pcss.build_output(records, unparsed, meta, "https://nabor.pcss.pl/plonsk", "2026-12-13T10:00:00Z")
        self.assertEqual(out["schema_version"], 1)
        self.assertEqual(out["records"][0]["source_url"], "https://nabor.pcss.pl/plonsk")
        self.assertEqual(out["records"][0]["retrieved_at"], "2026-12-13T10:00:00Z")
        self.assertEqual(out["metadata"]["source_url"], "https://nabor.pcss.pl/plonsk")

    def test_delimiter_only_subjects_are_unknown(self):
        records, _, _ = pcss.parse_html(page(("Szkola", "1A", "LO", ",;/", "", "10")), "plonsk")
        self.assertIsNone(records[0]["extended_subjects"])

    def test_sidecar(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "o.html")
            with open(path + ".meta.json", "w", encoding="utf-8") as f:
                json.dump({"source_url": "https://nabor.pcss.pl/plonsk", "retrieved_at": "2026-12-13T10:00:00Z"}, f)
            self.assertEqual(pcss.read_sidecar(path, "plonsk"), ("https://nabor.pcss.pl/plonsk", "2026-12-13T10:00:00Z"))
            with open(path + ".meta.json", "w", encoding="utf-8") as f:
                json.dump({"source_url": "http://x", "retrieved_at": "yesterday"}, f)
            self.assertEqual(pcss.read_sidecar(path, "plonsk"), (None, None))
            self.assertEqual(pcss.read_sidecar(os.path.join(d, "none.html"), "plonsk"), (None, None))


class FetchGuardTest(unittest.TestCase):
    def test_only_https_on_area_host(self):
        url = "https://nabor.pcss.pl/plonsk"
        self.assertTrue(fetch.is_allowed_url("https://nabor.pcss.pl/plonsk/x", url))
        self.assertFalse(fetch.is_allowed_url("http://nabor.pcss.pl/plonsk", url))
        self.assertFalse(fetch.is_allowed_url("https://evil.example/plonsk", url))
        self.assertFalse(fetch.is_allowed_url(None, url))

    def test_refuses_without_terms_flag(self):
        with self.assertRaises(SystemExit):
            fetch.parse_args(["f", "plonsk", "out.html"])

    def test_unknown_area_refused(self):
        with self.assertRaises(SystemExit):
            fetch.parse_args(["f", "--terms-confirmed", "nope", "out.html"])

    def test_output_inside_repository_refused(self):
        inside = os.path.join(fetch.REPO_ROOT, "components", "out.html")
        with self.assertRaises(SystemExit):
            fetch.parse_args(["f", "--terms-confirmed", "plonsk", inside])

    def test_accepts_flag_area_and_outside_path(self):
        out = os.path.join(tempfile.gettempdir(), "o.html")
        self.assertEqual(fetch.parse_args(["f", "--terms-confirmed", "zyrardow", out]), ("zyrardow", out))


if __name__ == "__main__":
    unittest.main()
