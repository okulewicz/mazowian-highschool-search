import json
import os
import tempfile
import unittest

import fetch_vulcan_files as fetch
import vulcan_nabor as vn

PAGE = """<html><head><title>Nabor</title></head><body>
<h1>Oferta edukacyjna na rok szkolny 2026/2027</h1>
<table>
<tr><th>Szkola</th><th>Oddzial</th><th>Przedmioty rozszerzone</th><th>Liczba miejsc</th></tr>
{rows}
</table></body></html>"""


def page(*rows):
    cells = "".join("<tr>%s</tr>" % "".join("<td>%s</td>" % c for c in row) for row in rows)
    return PAGE.format(rows=cells)


class ParseOfferTest(unittest.TestCase):
    def test_plain_row_and_cycle(self):
        records, unparsed, meta = vn.parse_offer_html(page(
            ("Testowe  Liceum nr 1", "1A", "mat, fiz, ang", "30"),
        ), "warszawski-zachodni")
        self.assertEqual(unparsed, [])
        r = records[0]
        self.assertEqual(r["school_name"], "Testowe Liceum nr 1")
        self.assertEqual(r["class_label_raw"], "1A")
        self.assertEqual(r["extended_subjects"], ["mat", "fiz", "ang"])
        self.assertEqual(r["seats"], 30)
        self.assertEqual(r["school_year"], "2026/2027")
        self.assertEqual(r["area"], "warszawski-zachodni")
        self.assertEqual(r["source_kind"], "school_site")
        self.assertIsNone(r["school_id"])
        self.assertEqual(r["parse_status"], "parsed")
        self.assertEqual(meta["admission_cycle"], "2026/2027")

    def test_unknown_is_null_never_zero(self):
        records, unparsed, _ = vn.parse_offer_html(page(
            ("Szkola A", "1A", "", ""),
            ("Szkola A", "1B", "-", "0"),
        ), "warszawski-zachodni")
        self.assertEqual(unparsed, [])
        for r in records:
            self.assertIsNone(r["seats"])
            self.assertIsNone(r["extended_subjects"])
        self.assertEqual(records[1]["seats_raw"], "0")

    def test_bad_rows_go_to_unparsed_with_reason(self):
        records, unparsed, _ = vn.parse_offer_html(page(
            ("Szkola A", "1A", "mat", "abc"),
            ("Szkola A", "1B", "mat, fiz, ang, geo", "20"),
            ("", "1C", "mat", "20"),
            ("Szkola A", "1D", "mat"),
            ("Szkola A", "1E", "mat", "25"),
        ), "warszawski-zachodni")
        self.assertEqual([r["class_label_raw"] for r in records], ["1E"])
        self.assertEqual([u["row"] for u in unparsed], [1, 2, 3, 4])
        self.assertTrue(all(u["reason"] for u in unparsed))

    def test_cycle_missing_is_null(self):
        html = page(("Szkola A", "1A", "mat", "20")).replace("2026/2027", "")
        records, _, meta = vn.parse_offer_html(html, "warszawski-zachodni")
        self.assertIsNone(records[0]["school_year"])
        self.assertIsNone(meta["admission_cycle"])

    def test_header_mismatch_raises(self):
        html = page(("Szkola A", "1A", "mat", "20")).replace("Liczba miejsc", "Cena")
        with self.assertRaises(ValueError):
            vn.parse_offer_html(html, "warszawski-zachodni")
        with self.assertRaises(ValueError):
            vn.parse_offer_html("<p>brak tabeli</p>", "warszawski-zachodni")

    def test_unknown_area_raises(self):
        with self.assertRaises(ValueError):
            vn.parse_offer_html(page(), "nie-ma-takiego")


class AreaConfigTest(unittest.TestCase):
    def test_every_area_is_official_https(self):
        self.assertIn("warszawski-zachodni", vn.AREAS)
        for key, area in vn.AREAS.items():
            vn.validate_area(key, area)

    def test_secondary_or_commercial_source_rejected(self):
        good = {"area_name": "x", "base_url": "https://x.example.pl/", "source_kind": "school_site", "issue": 1}
        vn.validate_area("x", good)
        for kind in ("commercial", "aggregator", "ranking", None):
            with self.assertRaises(ValueError):
                vn.validate_area("x", dict(good, source_kind=kind))
        with self.assertRaises(ValueError):
            vn.validate_area("x", dict(good, base_url="http://x.example.pl/"))


class SidecarTest(unittest.TestCase):
    def test_sidecar_requires_https_and_area_host(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "o.html")
            meta = {"source_url": "https://x.example.pl/oferta", "retrieved_at": "2026-12-13T10:00:00Z"}
            with open(path + ".meta.json", "w", encoding="utf-8") as f:
                json.dump(meta, f)
            self.assertEqual(vn.read_sidecar(path, "x.example.pl"), (meta["source_url"], meta["retrieved_at"]))
            self.assertEqual(vn.read_sidecar(path, "other.pl"), (None, meta["retrieved_at"]))
            self.assertEqual(vn.read_sidecar(os.path.join(d, "none.html"), "x.example.pl"), (None, None))


class NowodworskiTest(unittest.TestCase):
    PAGE = """<html><body><h2>Nabór do szkół ponadpodstawowych 2026/2027</h2>
<table>
<tr><th>Szkoła</th><th>Oddział</th><th>Przedmioty rozszerzone</th><th>Liczba miejsc</th></tr>
<tr><td>Testowe Liceum Ogólnokształcące w Nowym Dworze</td><td>1A [LO]</td><td>mat; fiz; ang</td><td>32</td></tr>
<tr><td>Testowy Technikum</td><td>1T programista</td><td></td><td>brak danych</td></tr>
</table></body></html>"""

    def test_config_is_official_https_portal(self):
        area = vn.get_area("nowodworski")
        self.assertEqual(area["issue"], 60)
        self.assertEqual(area["source_kind"], "organ_portal")
        self.assertEqual(vn.urlsplit(area["base_url"]).hostname, "mazowsze.edu.com.pl")

    def test_polish_header_and_unknown_seats_null(self):
        records, unparsed, meta = vn.parse_offer_html(self.PAGE, "nowodworski")
        self.assertEqual(unparsed, [])
        self.assertEqual([r["seats"] for r in records], [32, None])
        self.assertIsNone(records[1]["extended_subjects"])
        self.assertEqual(records[0]["area"], "nowodworski")
        self.assertEqual(records[0]["source_kind"], "organ_portal")
        self.assertEqual(meta["admission_cycle"], "2026/2027")
        self.assertTrue(all("threshold" not in k for k in records[0]))

    def test_connector_accepts_area_with_flag(self):
        self.assertEqual(
            fetch.parse_args(["f", "--terms-confirmed", "nowodworski", "o.html"]),
            ("nowodworski", "o.html"),
        )
        with self.assertRaises(SystemExit):
            fetch.parse_args(["f", "nowodworski", "o.html"])


class FetchTest(unittest.TestCase):
    def test_allowed_url_is_https_same_host_only(self):
        base = "https://x.example.pl/kandydat"
        self.assertTrue(fetch.is_allowed_url("https://x.example.pl/oferta", base))
        self.assertFalse(fetch.is_allowed_url("http://x.example.pl/oferta", base))
        self.assertFalse(fetch.is_allowed_url("https://evil.example.com/oferta", base))
        self.assertFalse(fetch.is_allowed_url("https://x.example.pl.evil.com/", base))
        self.assertFalse(fetch.is_allowed_url(None, base))

    def test_refuses_without_terms_flag(self):
        with self.assertRaises(SystemExit):
            fetch.parse_args(["f", "warszawski-zachodni", "out.html"])
        with self.assertRaises(SystemExit):
            fetch.parse_args(["f", "--terms-confirmed", "nie-ma", "out.html"])
        self.assertEqual(
            fetch.parse_args(["f", "--terms-confirmed", "warszawski-zachodni", "o.html"]),
            ("warszawski-zachodni", "o.html"),
        )

    def test_output_inside_repo_rejected(self):
        here = os.path.dirname(os.path.abspath(__file__))
        with self.assertRaises(SystemExit):
            fetch.check_output_outside_repo(os.path.join(here, "o.html"))

    def test_http_403_is_not_bypassed(self):
        with self.assertRaises(SystemExit):
            fetch.check_status(403)
        with self.assertRaises(SystemExit):
            fetch.check_status(429)
        fetch.check_status(200)


if __name__ == "__main__":
    unittest.main()
