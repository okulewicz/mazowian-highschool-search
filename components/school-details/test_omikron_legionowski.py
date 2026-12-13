import unittest

import fetch_omikron_files as fetch
import omikron_offer as om

AREA = om.AREAS["powiat-legionowski"]

# Synthetic fixture: a partial offer (not every school published its classes yet).
PAGE = """<html><head><title>Rekrutacja 2026/2027 - powiat legionowski</title></head><body>
<script>var t = '<table><tr><th>x</th></tr></table>';</script>
<table>
<tr><th>Szkoła</th><th>Oddział</th><th>Zawód / profil</th><th>Liczba miejsc</th></tr>
<tr><td>Testowe Liceum Ogólnokształcące nr 1</td><td>1A mat-fiz-ang</td><td></td><td>32</td></tr>
<tr><td>Testowe Liceum Ogólnokształcące nr 1</td><td>1B biol-chem</td><td></td><td></td></tr>
<tr><td>Testowe Technikum</td><td>1T</td><td>technik programista</td><td>28</td></tr>
<tr><td>Testowe Technikum</td><td>1U</td><td>technik logistyk</td><td>do ustalenia</td></tr>
</table></body></html>"""


class LegionowskiAreaTest(unittest.TestCase):
    def test_area_config(self):
        self.assertEqual(AREA.page_url, "https://rekrutacje-powiatlegionowski.pzo.edu.pl")
        self.assertEqual(AREA.source_kind, "official_public")
        self.assertTrue(om.is_allowed_url(AREA, "https://rekrutacje-powiatlegionowski.pzo.edu.pl/oferta"))
        self.assertFalse(om.is_allowed_url(AREA, "https://powiatpiaseczynski.e-omikron.pl/"))
        self.assertFalse(om.is_allowed_url(AREA, "http://rekrutacje-powiatlegionowski.pzo.edu.pl/"))

    def test_partial_offer_keeps_null_seats_and_reports_bad_rows(self):
        records, unparsed, meta = om.parse_html(AREA, PAGE)
        self.assertEqual([r["seats"] for r in records], [32, None, 28])
        self.assertEqual(records[0]["school_year"], "2026/2027")
        self.assertEqual([(u["row"], u["reason"]) for u in unparsed], [(5, "invalid number of seats")])
        self.assertEqual(meta["area"], "powiat-legionowski")
        self.assertEqual(meta["source_kind"], "official_public")

    def test_connector_requires_terms_flag(self):
        with self.assertRaises(SystemExit):
            fetch.parse_args(["f", "powiat-legionowski", "out.html"])
        area, _ = fetch.parse_args(["f", "--terms-confirmed", "powiat-legionowski", "out.html"])
        self.assertIs(area, AREA)


if __name__ == "__main__":
    unittest.main()
