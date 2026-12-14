import json
import os
import tempfile
import unittest

import fetch_omikron_files as fetch
import omikron_offer as om

AREA = om.AREAS["powiat-piaseczynski"]
HEADER = ("Szkoła", "Oddział", "Zawód / profil", "Liczba miejsc")


def html_page(*rows, title="Oferta edukacyjna 2026/2027", header=HEADER):
    def tr(cells, tag):
        return "<tr>" + "".join("<%s>%s</%s>" % (tag, c if c is not None else "", tag) for c in cells) + "</tr>"

    body = tr(header, "th") + "".join(tr(r, "td") for r in rows)
    return "<html><head><title>%s</title></head><body><script>var x = '<td>9</td>';</script>" \
           "<table>%s</table></body></html>" % (title, body)


class ParseRowsTest(unittest.TestCase):
    def test_record_keeps_raw_text_and_numbers(self):
        records, unparsed, meta = om.parse_rows(AREA, [
            HEADER,
            ("  Testowe  Liceum nr 1 ", "1A mat-fiz-ang", None, "30"),
            ("Technikum Testowe", "2T", "technik  programista", 28),
        ], school_year="2026/2027")
        self.assertEqual(unparsed, [])
        self.assertEqual(records[0]["school_name"], "Testowe Liceum nr 1")
        self.assertEqual(records[0]["class_label_raw"], "1A mat-fiz-ang")
        self.assertIsNone(records[0]["profession_or_profile_raw"])
        self.assertEqual(records[0]["seats"], 30)
        self.assertEqual(records[0]["source_row"], 2)
        self.assertEqual(records[0]["school_year"], "2026/2027")
        self.assertEqual(records[1]["profession_or_profile_raw"], "technik programista")
        self.assertEqual(meta["area"], "powiat-piaseczynski")

    def test_missing_seats_are_null_not_zero(self):
        records, unparsed, _ = om.parse_rows(AREA, [HEADER, ("Szkola", "1A", None, "")])
        self.assertEqual(unparsed, [])
        self.assertIsNone(records[0]["seats"])

    def test_bad_rows_go_to_unparsed_with_reason(self):
        records, unparsed, _ = om.parse_rows(AREA, [
            HEADER,
            ("Szkola", "1A", None, "0"),
            ("Szkola", "1B", None, "wiele"),
            (None, "1C", None, "10"),
            ("Szkola", None, None, "10"),
            ("Szkola", "1D", None),
            ("Szkola", "1E", None, "10", "extra"),
            (None, None, None, None),
        ])
        self.assertEqual(records, [])
        self.assertEqual([u["row"] for u in unparsed], [2, 3, 4, 5, 6, 7])
        self.assertEqual(unparsed[0]["reason"], "invalid number of seats")
        self.assertEqual(unparsed[2]["reason"], "missing school name or class label")
        self.assertEqual(unparsed[4]["reason"], "cell count differs from header")

    def test_changed_layout_raises(self):
        for header in (("Szkoła", "Oddział", "Zawód / profil", "Cena"),
                       ("Szkoła", "Oddział", "Zawód / profil"),
                       ("Szkoła", "Szkoła", "Zawód / profil", "Liczba miejsc")):
            with self.assertRaises(ValueError):
                om.parse_rows(AREA, [header, ("a", "b", None, "1")])
        with self.assertRaises(ValueError):
            om.parse_rows(AREA, [])


class ParseHtmlTest(unittest.TestCase):
    def test_parses_table_and_cycle_ignoring_scripts(self):
        records, unparsed, meta = om.parse_html(AREA, html_page(("Szkola", "1A", "x", "30")))
        self.assertEqual(len(records), 1)
        self.assertEqual(unparsed, [])
        self.assertEqual(records[0]["school_year"], "2026/2027")
        self.assertEqual(meta["admission_cycle"], "2026/2027")

    def test_cycle_unknown_when_ambiguous(self):
        _, _, meta = om.parse_html(AREA, html_page(("S", "1A", None, "1"), title="Nabor 2025/2026 i 2026/2027"))
        self.assertIsNone(meta["admission_cycle"])

    def test_requires_exactly_one_matching_table(self):
        with self.assertRaises(ValueError):
            om.parse_html(AREA, "<html><body><p>Wymagany JavaScript</p></body></html>")
        page = html_page(("S", "1A", None, "1"))
        with self.assertRaises(ValueError):
            om.parse_html(AREA, page + page)


class AreaConfigTest(unittest.TestCase):
    def test_area_is_https_and_host_matches(self):
        self.assertEqual(AREA.page_url, "https://powiatpiaseczynski.e-omikron.pl")
        self.assertTrue(om.is_allowed_url(AREA, "https://powiatpiaseczynski.e-omikron.pl/oferta"))
        for url in ("http://powiatpiaseczynski.e-omikron.pl/", "https://evil.example/",
                    "https://powiatpiaseczynski.e-omikron.pl:8443/", "https://user@powiatpiaseczynski.e-omikron.pl/",
                    "https://powiatpiaseczynski.e-omikron.pl:bad/",
                    "https://powiatpiaseczynski.e-omikron.pl.evil.example/", "", None):
            self.assertFalse(om.is_allowed_url(AREA, url))

    def test_only_official_public_sources_are_allowed(self):
        self.assertEqual(AREA.source_kind, "official_public")
        _, _, meta = om.parse_rows(AREA, [HEADER, ("S", "1A", None, "1")])
        self.assertEqual(meta["source_kind"], "official_public")
        with self.assertRaises(ValueError):
            om.OmikronArea("x", "x", "https://x.example", "secondary_commercial")

    def test_issue_50_area_is_configured(self):
        self.assertIn("powiat-piaseczynski", om.AREAS)
    def test_issue_68_area_is_configured(self):
        self.assertIn("powiat-pruszkowski", om.AREAS)


PRUSZKOW = om.AREAS["powiat-pruszkowski"]
PRUSZKOW_HEADER = HEADER + ("Wolne miejsca",)


class PruszkowskiAreaTest(unittest.TestCase):
    def test_config_is_official_https_host(self):
        self.assertEqual(PRUSZKOW.page_url, "https://powiatpruszkowski.e-omikron.pl")
        self.assertEqual(PRUSZKOW.source_kind, "official_public")
        self.assertTrue(om.is_allowed_url(PRUSZKOW, "https://powiatpruszkowski.e-omikron.pl/oferta"))
        self.assertFalse(om.is_allowed_url(PRUSZKOW, "https://powiatpiaseczynski.e-omikron.pl/"))

    def test_free_seats_zero_is_real_and_empty_is_null(self):
        records, unparsed, meta = om.parse_rows(PRUSZKOW, [
            PRUSZKOW_HEADER,
            ("Liceum Testowe", "1A", None, "30", "0"),
            ("Liceum Testowe", "1B", None, "30", "4"),
            ("Liceum Testowe", "1C", None, "30", ""),
            ("Liceum Testowe", "1D", None, None, "2"),
        ])
        self.assertEqual(unparsed, [])
        self.assertEqual([r["free_seats"] for r in records], [0, 4, None, 2])
        self.assertIsNone(records[3]["seats"])
        self.assertEqual(meta["area"], "powiat-pruszkowski")

    def test_invalid_free_seats_go_to_unparsed(self):
        records, unparsed, _ = om.parse_rows(PRUSZKOW, [
            PRUSZKOW_HEADER, ("S", "1A", None, "30", "brak"), ("S", "1B", None, "30", "-1")])
        self.assertEqual(records, [])
        self.assertEqual([u["reason"] for u in unparsed], ["invalid free seats"] * 2)

    def test_free_seats_column_is_optional_for_the_area(self):
        records, _, _ = om.parse_rows(PRUSZKOW, [HEADER, ("S", "1A", None, "30")])
        self.assertIsNone(records[0]["free_seats"])

    def test_other_areas_reject_free_seats_column(self):
        with self.assertRaises(ValueError):
            om.parse_rows(AREA, [PRUSZKOW_HEADER, ("S", "1A", None, "30", "1")])
        records, _, _ = om.parse_rows(AREA, [HEADER, ("S", "1A", None, "30")])
        self.assertNotIn("free_seats", records[0])

    def test_parse_html_with_area_header_and_connector_args(self):
        page = html_page(("Liceum Testowe", "1A", "x", "30", "3"), header=PRUSZKOW_HEADER,
                         title="Nabor uzupelniajacy 2026/2027")
        records, unparsed, meta = om.parse_html(PRUSZKOW, page)
        self.assertEqual((len(records), unparsed, records[0]["free_seats"]), (1, [], 3))
        self.assertEqual(meta["admission_cycle"], "2026/2027")
        area, _ = fetch.parse_args(["f", "--terms-confirmed", "powiat-pruszkowski", "o.html"])
        self.assertIs(area, PRUSZKOW)
        with self.assertRaises(SystemExit):
            fetch.parse_args(["f", "powiat-pruszkowski", "o.html"])


class SidecarAndMainTest(unittest.TestCase):
    def test_main_writes_output_with_sidecar_metadata(self):
        with tempfile.TemporaryDirectory() as d:
            src, out = os.path.join(d, "oferta.html"), os.path.join(d, "out.json")
            with open(src, "w", encoding="utf-8") as f:
                f.write(html_page(("Szkola", "1A", None, "30")))
            with open(src + ".meta.json", "w", encoding="utf-8") as f:
                json.dump({"source_url": "https://powiatpiaseczynski.e-omikron.pl",
                           "retrieved_at": "2026-12-13T10:00:00Z"}, f)
            om.main(["omikron_offer.py", "powiat-piaseczynski", src, out])
            with open(out, encoding="utf-8") as f:
                data = json.load(f)
        self.assertEqual(data["metadata"]["retrieved_at"], "2026-12-13T10:00:00Z")
        self.assertEqual(data["metadata"]["schema_version"], 1)
        self.assertEqual(data["metadata"]["source_url"], "https://powiatpiaseczynski.e-omikron.pl")
        self.assertEqual(data["records"][0]["seats"], 30)

    def test_main_fails_without_valid_provenance(self):
        with tempfile.TemporaryDirectory() as d:
            src, out = os.path.join(d, "oferta.html"), os.path.join(d, "out.json")
            with open(src, "w", encoding="utf-8") as f:
                f.write(html_page(("Szkola", "1A", None, "30")))
            with self.assertRaises(SystemExit):
                om.main(["omikron_offer.py", "powiat-piaseczynski", src, out])
            with open(src + ".meta.json", "w", encoding="utf-8") as f:
                json.dump({"source_url": "https://evil.example/", "retrieved_at": "2026-12-13T10:00:00Z"}, f)
            with self.assertRaises(SystemExit):
                om.main(["omikron_offer.py", "powiat-piaseczynski", src, out])
            self.assertFalse(os.path.exists(out))

    def test_main_rejects_unknown_area(self):
        with self.assertRaises(SystemExit):
            om.main(["omikron_offer.py", "nieznany", "a.html", "b.json"])


class ConnectorTest(unittest.TestCase):
    def test_refuses_without_terms_flag(self):
        with self.assertRaises(SystemExit):
            fetch.parse_args(["f", "powiat-piaseczynski", "out.html"])

    def test_accepts_flag_and_returns_area_and_output(self):
        area, output = fetch.parse_args(["f", "--terms-confirmed", "powiat-piaseczynski", "out.html"])
        self.assertIs(area, AREA)
        self.assertEqual(output, "out.html")

    def test_rejects_unknown_area_and_extra_args(self):
        for argv in (["f", "--terms-confirmed", "nieznany", "o.html"],
                     ["f", "--terms-confirmed", "powiat-piaseczynski"],
                     ["f", "--terms-confirmed", "powiat-piaseczynski", "o.html", "x"]):
            with self.assertRaises(SystemExit):
                fetch.parse_args(argv)

    def test_offer_api_mode_needs_terms_flag_and_known_area(self):
        with self.assertRaises(SystemExit):
            fetch.parse_offer_api_args(["f", "--offer-api", "powiat-piaseczynski", "out"])
        with self.assertRaises(SystemExit):
            fetch.parse_offer_api_args(["f", "--terms-confirmed", "--offer-api", "nieznany", "out"])
        area, output = fetch.parse_offer_api_args(["f", "--terms-confirmed", "--offer-api", "powiat-piaseczynski", "out"])
        self.assertIs(area, AREA)
        self.assertEqual(output, "out")

    def test_output_must_be_outside_repository(self):
        inside = os.path.join(fetch.REPO_ROOT, "components", "x.html")
        self.assertFalse(fetch.is_outside_repo(inside))
        self.assertTrue(fetch.is_outside_repo(os.path.join(tempfile.gettempdir(), "x.html")))

    def test_blocked_or_failed_status_stops_without_retry(self):
        for status in (401, 403, 429, 500, None):
            with self.assertRaises(SystemExit):
                fetch.check_status(status)
        fetch.check_status(200)


if __name__ == "__main__":
    unittest.main()
