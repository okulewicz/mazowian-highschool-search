import os
import unittest

import fetch_vulcan_files as fetch
import vulcan_nabor as vn

FIXTURE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "vulcan_otwocki_synthetic.html")
AREA = "otwocki"


def read_fixture():
    with open(FIXTURE, encoding="utf-8") as f:
        return f.read()


class OtwockiAreaTest(unittest.TestCase):
    def test_config_entry(self):
        area = vn.get_area(AREA)
        self.assertEqual(area["issue"], 63)
        self.assertEqual(area["base_url"], "https://otwock.edu.com.pl/")
        self.assertTrue(fetch.is_allowed_url("https://otwock.edu.com.pl/oferta", area["base_url"]))
        self.assertFalse(fetch.is_allowed_url("https://edu.com.pl/", area["base_url"]))

    def test_connector_needs_terms_flag(self):
        with self.assertRaises(SystemExit):
            fetch.parse_args(["f", AREA, "out.html"])
        self.assertEqual(fetch.parse_args(["f", "--terms-confirmed", AREA, "o.html"]), (AREA, "o.html"))

    def test_fixture_parsing(self):
        records, unparsed, meta = vn.parse_offer_html(read_fixture(), AREA)
        self.assertEqual(meta["admission_cycle"], "2026/2027")
        self.assertEqual(meta["area"], AREA)
        self.assertEqual([r["class_label_raw"] for r in records],
                         ["1A matematyczno-fizyczna", "1B humanistyczna", "1T technik informatyk"])
        self.assertEqual(records[0]["seats"], 32)
        self.assertEqual(records[0]["extended_subjects"], ["matematyka", "fizyka", "jezyk angielski"])
        self.assertEqual(records[1]["extended_subjects"], ["jezyk polski", "historia"])

    def test_missing_values_are_null_never_zero(self):
        records, _, _ = vn.parse_offer_html(read_fixture(), AREA)
        self.assertIsNone(records[1]["seats"])
        self.assertIsNone(records[2]["seats"])
        self.assertEqual(records[2]["seats_raw"], "0")
        self.assertIsNone(records[2]["extended_subjects"])
        for r in records:
            self.assertNotIn("threshold", r)
            self.assertIsNone(r["school_id"])
            self.assertEqual(r["source_kind"], "official_public")

    def test_nonconforming_rows_are_unparsed_with_reason(self):
        _, unparsed, _ = vn.parse_offer_html(read_fixture(), AREA)
        self.assertEqual([(u["row"], u["reason"]) for u in unparsed],
                         [(4, "invalid number of seats"), (5, "unexpected number of cells")])


if __name__ == "__main__":
    unittest.main()
